"""Hardened Docker Sandbox Runner for isolated Build, Unit Test, and QA Test execution."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from aidlc.adapters.process_guard import (
    SENSITIVE_ENV_VARS,
    sanitize_text,
    spawn_kwargs_for_process_group,
    terminate_process_tree,
)

SandboxRole = Literal["dev", "qa"]


@dataclass(frozen=True)
class SandboxRunSpec:
    image: str
    command: list[str]
    repo_dir: Path
    role: SandboxRole
    allow_network: bool = False
    timeout_seconds: int = 300
    memory_limit: str = "2g"
    cpus: str = "2"
    pids_limit: int = 256
    env: dict[str, str] | None = None


@dataclass(frozen=True)
class SandboxRunResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool = False


class DockerSandboxRunner:
    """Executes build/unit/QA commands inside hardened, network-isolated Docker containers."""

    def __init__(self, docker_bin: str = "docker") -> None:
        self._docker_bin = docker_bin

    def build_docker_args(self, spec: SandboxRunSpec) -> list[str]:
        """Construct hardened `docker run` arguments enforcing agent workspace boundaries."""
        repo = spec.repo_dir.resolve()
        args: list[str] = [
            self._docker_bin,
            "run",
            "--rm",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            f"--pids-limit={spec.pids_limit}",
            f"--memory={spec.memory_limit}",
            f"--cpus={spec.cpus}",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=256m",
            "-w",
            "/workspace",
        ]

        if not spec.allow_network:
            args.append("--network=none")

        if spec.role == "qa":
            # QA gets production source read-only, and ONLY tests/qa writable
            args.extend(["-v", f"{repo}:/workspace:ro"])
            qa_dir = repo / "tests" / "qa"
            if qa_dir.exists():
                args.extend(["-v", f"{qa_dir}:/workspace/tests/qa:rw"])
        else:
            # Dev gets workspace writable, but tests/qa masked read-only if present
            args.extend(["-v", f"{repo}:/workspace:rw"])
            qa_dir = repo / "tests" / "qa"
            if qa_dir.exists():
                args.extend(["-v", f"{qa_dir}:/workspace/tests/qa:ro"])

        for key, value in (spec.env or {}).items():
            if key.upper() in SENSITIVE_ENV_VARS:
                continue
            args.extend(["-e", f"{key}={value}"])

        args.append(spec.image)
        args.extend(spec.command)
        return args

    async def run(self, spec: SandboxRunSpec) -> SandboxRunResult:
        started = time.monotonic()
        args = self.build_docker_args(spec)
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **spawn_kwargs_for_process_group(),  # type: ignore[arg-type]
        )
        timed_out = False
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=spec.timeout_seconds)
        except TimeoutError:
            timed_out = True
            await terminate_process_tree(proc)
            stdout_b, stderr_b = b"", b"Docker sandbox execution timed out."

        duration_ms = int((time.monotonic() - started) * 1000)
        return SandboxRunResult(
            exit_code=proc.returncode if proc.returncode is not None else 124,
            stdout=sanitize_text(stdout_b.decode("utf-8", errors="replace")),
            stderr=sanitize_text(stderr_b.decode("utf-8", errors="replace")),
            duration_ms=duration_ms,
            timed_out=timed_out,
        )
