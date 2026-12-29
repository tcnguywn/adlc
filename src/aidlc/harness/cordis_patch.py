"""Cordis `--patch` YAML generator aligned with upstream `dsh-base` / `dsh-headless` row IDs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from aidlc.contracts import (
    AgentExecutionRequest,
    ReasoningEffort,
    ThinkingType,
    WorkspaceAccessMode,
)
from aidlc.harness.prompt_assembler import AssembledPrompt

# Verified row IDs from `packages/bundle/base/cordis.patch.yml` (commit a27af8b)
ALWAYS_DISABLED_ROWS: tuple[str, ...] = (
    "session-log-deepseek",
    "plugin-package-inventory-deepseek",
    "session-telemetry-otel",
    "session-title-llm",
    "agent-instructions",
    "plan-mode",
    "tool-subagent",
    "tool-subagent-fork",
    "tool-subagent-control",
    "tool-agent-team",
    "tool-goal",
    "tool-todo",
    "tool-skill",
    "tool-web",
)

SHELL_TOOL_ROWS: tuple[str, ...] = (
    "tool-bash",
    "tool-pwsh",
    "tool-jobs",
)

FS_TOOL_ROWS: tuple[str, ...] = (
    "tool-fs",
    "tool-fs-search",
)

SHELL_CAPABILITIES: frozenset[str] = frozenset(
    {"sandbox.build", "sandbox.unit_test", "sandbox.qa_test"}
)

FS_CAPABILITIES: frozenset[str] = frozenset(
    {"artifact.read", "artifact.write", "workspace.read", "workspace.write", "qa_tests.write"}
)


def _escape_template_braces(text: str) -> str:
    """Prevent strict `{{variable}}` template errors in `@deepseek-ai/dsh-system-prompt`."""
    return text.replace("{{", "{ {").replace("}}", "} }")


def resolve_dsh_permission_mode(access_mode: WorkspaceAccessMode) -> str:
    if access_mode == WorkspaceAccessMode.READ_WRITE:
        return "workspace-write"
    return "read-only"


def build_cordis_patch_entries(
    request: AgentExecutionRequest,
    assembled: AssembledPrompt,
) -> list[dict[str, Any]]:
    """Build deterministic Cordis patch list for one `dsh --profile headless --patch` run."""
    caps = set(request.capabilities)
    allow_shell = bool(caps & SHELL_CAPABILITIES)
    allow_fs = bool(caps & FS_CAPABILITIES)

    reasoning_effort = (
        ReasoningEffort.NONE.value
        if request.llm_profile.thinking.type == ThinkingType.DISABLED
        else request.llm_profile.reasoning_effort.value
    )

    entries: list[dict[str, Any]] = [
        {
            "id": "system-prompt",
            "config": {
                "includeHarnessIdentity": False,
                "includeRuntimeContext": True,
                "personaPrefix": _escape_template_braces(assembled.system_prefix),
                "personaSuffix": "",
            },
        },
        {
            "id": "agent-default-model",
            "config": {
                "provider": "deepseek-official",
                "model": request.llm_profile.model,
                "reasoningEffort": reasoning_effort,
            },
        },
        {
            "id": "llm-deepseek",
            "config": {
                "baseURL": request.llm_profile.base_url,
                "apiKeyEnv": "DEEPSEEK_API_KEY",
            },
        },
    ]

    # Disable telemetry, subagents, web, plan-mode, and repo instruction auto-loading
    for row_id in ALWAYS_DISABLED_ROWS:
        entries.append({"id": row_id, "disabled": True})

    if not allow_shell:
        for row_id in SHELL_TOOL_ROWS:
            entries.append({"id": row_id, "disabled": True})

    if not allow_fs:
        for row_id in FS_TOOL_ROWS:
            entries.append({"id": row_id, "disabled": True})

    return entries


def write_cordis_patch(
    path: Path,
    request: AgentExecutionRequest,
    assembled: AssembledPrompt,
) -> Path:
    """Serialize the per-execution Cordis overlay YAML file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = build_cordis_patch_entries(request, assembled)
    rendered = yaml.safe_dump(entries, sort_keys=False, allow_unicode=True)
    path.write_text(rendered, encoding="utf-8")
    return path
