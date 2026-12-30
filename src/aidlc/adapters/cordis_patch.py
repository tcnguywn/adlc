"""Cordis `--patch` YAML generator aligned with upstream `dsh-base` / `dsh-headless` row IDs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from aidlc.adapters.prompt_assembler import AssembledPrompt
from aidlc.contracts import (
    AgentExecutionRequest,
    ReasoningEffort,
    ThinkingType,
    WorkspaceAccessMode,
)
from aidlc.core.config import PlatformSettings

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


def _build_llm_route_entry(
    request: AgentExecutionRequest,
    cfg: PlatformSettings,
) -> dict[str, Any]:
    """Emit either `llm-pi-ai` (multi-provider/OpenAI-compatible) or direct `llm-deepseek` config."""
    if cfg.deepseek_cordis_llm_row_id == "llm-pi-ai":
        provider_profile: dict[str, Any] = {
            "displayName": cfg.deepseek_cordis_provider,
            "apiKeyEnv": cfg.deepseek_api_key_env,
            "api": cfg.llm_wire_api,
            "baseURL": request.llm_profile.base_url,
            "models": [
                {
                    "id": request.llm_profile.model,
                    "name": request.llm_profile.model,
                    "contextWindow": cfg.llm_context_window,
                    "maxTokens": request.llm_profile.max_output_tokens,
                    "reasoningEfforts": {
                        "off": None,
                        "low": "low",
                        "medium": "medium",
                        "high": "high",
                    },
                }
            ],
        }
        if cfg.llm_thinking_format.strip() and not cfg.is_gemini_provider():
            provider_profile["compat"] = {"thinkingFormat": cfg.llm_thinking_format.strip()}
        return {
            "id": "llm-pi-ai",
            "config": {
                "providers": {
                    cfg.deepseek_cordis_provider: provider_profile,
                }
            },
        }

    return {
        "id": cfg.deepseek_cordis_llm_row_id,
        "config": {
            "baseURL": request.llm_profile.base_url,
            "apiKeyEnv": cfg.deepseek_api_key_env,
        },
    }


def _build_skill_entries(
    request: AgentExecutionRequest,
    cfg: PlatformSettings,
) -> list[dict[str, Any]]:
    """Configure `skill-filesystem` + `tool-skill` to combine harness and custom AI-DLC skills."""
    if not cfg.skills_enabled:
        return [{"id": "tool-skill", "disabled": True}]

    custom_dirs = [str(path) for path in cfg.resolve_skill_dirs(request.agent_id)]
    entries: list[dict[str, Any]] = [
        {
            "id": "skill-filesystem",
            "config": {
                "includeDefaultRoots": cfg.skills_include_harness_defaults,
                "customSkillDirs": custom_dirs,
                "watch": False,
            },
        }
    ]
    excluded = cfg.get_excluded_skills()
    if excluded:
        entries.append(
            {
                "id": "tool-skill",
                "config": {
                    "excludedSkills": excluded,
                },
            }
        )
    return entries


def build_cordis_patch_entries(
    request: AgentExecutionRequest,
    assembled: AssembledPrompt,
    *,
    settings: PlatformSettings | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic Cordis patch list for one `dsh --profile headless --patch` run."""
    cfg = settings or PlatformSettings()
    caps = set(request.capabilities)
    allow_shell = bool(caps & SHELL_CAPABILITIES)
    allow_fs = bool(caps & FS_CAPABILITIES)

    disabled_effort = "off" if cfg.deepseek_cordis_llm_row_id == "llm-pi-ai" else ReasoningEffort.NONE.value
    reasoning_effort = (
        disabled_effort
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
                "provider": cfg.deepseek_cordis_provider,
                "model": request.llm_profile.model,
                "reasoningEffort": reasoning_effort,
            },
        },
        _build_llm_route_entry(request, cfg),
    ]

    entries.extend(_build_skill_entries(request, cfg))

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
    *,
    settings: PlatformSettings | None = None,
) -> Path:
    """Serialize the per-execution Cordis overlay YAML file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = build_cordis_patch_entries(request, assembled, settings=settings)
    rendered = yaml.safe_dump(entries, sort_keys=False, allow_unicode=True)
    path.write_text(rendered, encoding="utf-8")
    return path
