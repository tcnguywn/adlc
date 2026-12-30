"""Cross-platform (Windows & POSIX) subprocess tree guard and secret sanitizer."""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import signal
import subprocess
import sys
from collections.abc import Iterable

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"(?i)(DEEPSEEK_API_KEY|API_KEY|SECRET_KEY|TOKEN)\s*[=:]\s*['\"]?[^\s'\"`]+"),
)

# Environment variables explicitly stripped from child tool/sandbox environments
SENSITIVE_ENV_VARS: frozenset[str] = frozenset(
    {
        "DEEPSEEK_API_KEY",
        "JWT_SECRET_KEY",
        "DATABASE_URL",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
    }
)


def sanitize_text(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Redact API keys and known secrets from logs/stderr before persisting."""
    cleaned = text
    for secret in extra_secrets:
        if secret and len(secret) >= 8:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


def build_isolated_harness_env(
    *,
    deepseek_api_key: str | None,
    dsh_home: str,
    base_url: str = "https://api.deepseek.com",
    api_key_env: str = "DEEPSEEK_API_KEY",
    extra_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Build a minimal, deterministic env dict for spawning `dsh`."""
    allowlisted_host_vars = (
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "COMSPEC",
        "WINDIR",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "HOME",
        "APPDATA",
        "LOCALAPPDATA",
        "LANG",
        "LC_ALL",
        "NODE_OPTIONS",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
    )
    env: dict[str, str] = {k: v for k in allowlisted_host_vars if (v := os.environ.get(k)) is not None}
    env["DSH_HOME"] = dsh_home
    env["DEEPSEEK_BASE_URL"] = base_url
    env["NO_COLOR"] = "1"
    env["CI"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if deepseek_api_key:
        env[api_key_env] = deepseek_api_key
    if extra_env:
        env.update(extra_env)
    return env


def spawn_kwargs_for_process_group() -> dict[str, object]:
    """Return platform-specific kwargs so child process groups can be terminated cleanly."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


async def terminate_process_tree(proc: asyncio.subprocess.Process, grace_seconds: float = 5.0) -> None:
    """Gracefully terminate a subprocess and all its descendants on Windows and POSIX."""
    if proc.returncode is not None:
        return

    try:
        if sys.platform == "win32":
            # Send CTRL_BREAK_EVENT to the new process group first if possible, then taskkill /T
            try:
                proc.send_signal(signal.CTRL_BREAK_EVENT)
            except (ProcessLookupError, OSError, ValueError):
                proc.terminate()
        else:
            os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, OSError):
        return

    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(proc.wait(), timeout=grace_seconds)
        return

    # Hard kill full tree after grace period
    if proc.returncode is not None:
        return

    if sys.platform == "win32":
        killer = await asyncio.create_subprocess_exec(
            "taskkill",
            "/F",
            "/T",
            "/PID",
            str(proc.pid),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await killer.wait()
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, OSError):
            proc.kill()

    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(proc.wait(), timeout=3.0)
