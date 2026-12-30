"""5-Layer Prompt Assembler backed by the extracted standalone prompt files."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from aidlc.contracts import AgentExecutionRequest, AgentId

DEFAULT_PROMPTS_DIR = Path(__file__).resolve().parent.parent / "definitions" / "data" / "prompts"

AGENT_PROMPT_FILES: dict[AgentId, str] = {
    AgentId.PRODUCT: "product.md",
    AgentId.ARCHITECTURE: "architecture.md",
    AgentId.DEV: "dev.md",
    AgentId.QA: "qa.md",
}


@dataclass(frozen=True)
class AssembledPrompt:
    """Split into stable system prefix (for DeepSeek KV caching) and dynamic user task payload."""

    system_prefix: str
    task_message: str
    prompt_bundle_revision: str


class PromptAssembler:
    """Loads Layer 1 (global.md) + Layer 2 ({agent}.md) and renders Layers 3-5 deterministically."""

    def __init__(self, prompts_dir: Path | None = None) -> None:
        self._prompts_dir = prompts_dir or DEFAULT_PROMPTS_DIR

    def load_stable_prefix(self, agent_id: AgentId) -> tuple[str, str]:
        global_text = (self._prompts_dir / "global.md").read_text(encoding="utf-8").strip()
        role_file = AGENT_PROMPT_FILES[agent_id]
        role_text = (self._prompts_dir / role_file).read_text(encoding="utf-8").strip()
        prefix = f"{global_text}\n\n---\n\n{role_text}"
        revision = hashlib.sha256(prefix.encode("utf-8")).hexdigest()
        return prefix, revision

    def assemble(self, request: AgentExecutionRequest) -> AssembledPrompt:
        system_prefix, revision = self.load_stable_prefix(request.agent_id)

        layer3 = {
            "execution_id": request.execution_id,
            "phase": request.phase.value,
            "task_type": request.task_type,
            "attempt": request.attempt,
            "agent_id": request.agent_id.value,
            "project_language": request.project_language,
            "capabilities": request.capabilities,
            "workspace_access_mode": request.workspace.access_mode.value,
            "allowed_write_paths": request.workspace.allowed_write_paths,
            "staging_path": request.workspace.staging_path,
            "expected_outputs": [o.model_dump() for o in request.expected_outputs],
        }

        context_lines: list[str] = []
        for ref in request.context_refs:
            entry = (
                f"- artifact_id={ref.artifact_id} type={ref.artifact_type} "
                f"v{ref.version} sha256={ref.sha256[:12]} policy={ref.loading_policy.value}"
            )
            if ref.local_path:
                entry += f" path={ref.local_path}"
            if ref.section_hint:
                entry += f" section={ref.section_hint}"
            context_lines.append(entry)

        context_block = "\n".join(context_lines) if context_lines else "(none)"

        collab_block = ""
        if request.collaboration_context.incoming_request is not None:
            collab_json = request.collaboration_context.incoming_request.model_dump_json(indent=2)
            collab_block = f"\n\n## Incoming Collaboration Request (hop_depth=1)\n```json\n{collab_json}\n```"
        elif request.collaboration_context.prior_responses:
            prior_json = json.dumps(
                [r.model_dump(mode="json") for r in request.collaboration_context.prior_responses],
                indent=2,
            )
            collab_block = f"\n\n## Resolved Prior Collaborations\n```json\n{prior_json}\n```"

        directive_section = request.task_directive.strip() or f"Execute {request.task_type} for {request.phase.value}."

        task_message = (
            "## Layer 3 — Task Execution Directive\n"
            f"```json\n{json.dumps(layer3, indent=2)}\n```\n\n"
            f"<task_directive>\n{directive_section}\n</task_directive>\n\n"
            "## Layer 4 — Scoped Context References\n"
            f"<artifact_references>\n{context_block}\n</artifact_references>"
            f"{collab_block}\n\n"
            "## Layer 5 — Required Final Output Envelope\n"
            "Write all required artifact files into `staging_path`, then conclude your final message "
            "with a single fenced ```json``` block matching `ExecutionSummary` (`status`, `reason_code`, "
            "`produced_artifacts`, `collaboration_requests`, `collaboration_response`, `conflicts_detected`, `notes`)."
        )

        return AssembledPrompt(
            system_prefix=system_prefix,
            task_message=task_message,
            prompt_bundle_revision=revision,
        )
