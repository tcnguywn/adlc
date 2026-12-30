"""DirectLLMHarnessAdapter — runs AI-DLC agents in-process via `aidlc.adapters.runtime.ModelRuntimeDriver`.

Works out-of-the-box with Google Gemini (`GEMINI_API_KEY`), Qwen4, DeepSeek, or any
OpenAI-compatible endpoint without spawning external Node.js `dsh` subprocesses.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from aidlc.adapters.deepseek_adapter import (
    _collect_staged_artifacts,
    _detect_write_violations,
    _is_path_allowed,
    _snapshot_tree_hashes,
)
from aidlc.adapters.ndjson_parser import extract_execution_summary, parse_summary_status
from aidlc.adapters.process_guard import sanitize_text
from aidlc.adapters.prompt_assembler import PromptAssembler
from aidlc.adapters.protocol import HarnessCapabilities, HeartbeatCallback, HeartbeatProgress
from aidlc.adapters.runtime import (
    AdapterExecutionConfig,
    CanonicalMessage,
    CanonicalRole,
    CanonicalToolCall,
    CanonicalToolDefinition,
    CanonicalTurnRequest,
    DoneEvent,
    EndpointConfig,
    ErrorEvent,
    ExecutionPhase,
    ModelRuntimeDriver,
    RuntimeReasoningEffort,
    TelemetrySink,
    ToolErrorEvent,
)
from aidlc.adapters.skill_loader import SkillCatalog
from aidlc.contracts import (
    AgentExecutionRequest,
    AgentExecutionResult,
    CollaborationRequest,
    CollaborationResponse,
    ConflictRecord,
    ExecutionStatus,
    HarnessMetadata,
    PhaseId,
    ReasonCode,
    ReasoningEffort,
    ThinkingType,
    UsageMetrics,
    WorkspaceAccessMode,
    WorkspaceChanges,
)
from aidlc.core.config import PlatformSettings

_PHASE_MAP: dict[PhaseId, ExecutionPhase] = {
    PhaseId.DISCOVERY: ExecutionPhase.PLANNING,
    PhaseId.ARCHITECTURE: ExecutionPhase.PLANNING,
    PhaseId.CONSTRUCTION: ExecutionPhase.CODING,
    PhaseId.DELIVERY: ExecutionPhase.TESTING,
}

_EFFORT_MAP: dict[ReasoningEffort, RuntimeReasoningEffort] = {
    ReasoningEffort.NONE: RuntimeReasoningEffort.NONE,
    ReasoningEffort.LOW: RuntimeReasoningEffort.LOW,
    ReasoningEffort.HIGH: RuntimeReasoningEffort.HIGH,
    ReasoningEffort.MAX: RuntimeReasoningEffort.XHIGH,
}


def _safe_resolve_under(base: Path, rel_path: str) -> Path:
    cleaned = rel_path.strip().replace("\\", "/").lstrip("/")
    if not cleaned:
        raise ValueError("Path must be non-empty.")
    candidate = (base / cleaned).resolve()
    base_resolved = base.resolve()
    if candidate != base_resolved and base_resolved not in candidate.parents:
        raise ValueError(f"Path traversal rejected: {rel_path!r}")
    return candidate


def _build_sandbox_tools(
    access_mode: WorkspaceAccessMode,
    *,
    enable_skills: bool = False,
) -> tuple[CanonicalToolDefinition, ...]:
    tools: list[CanonicalToolDefinition] = [
        CanonicalToolDefinition(
            name="write_artifact",
            description="Write a required output artifact file into the staging directory.",
            parameters={
                "type": "object",
                "required": ["path", "content"],
                "additionalProperties": False,
                "properties": {
                    "path": {"type": "string", "minLength": 1, "description": "Relative artifact path in staging_path"},
                    "content": {"type": "string", "description": "Full UTF-8 file content"},
                },
            },
        ),
        CanonicalToolDefinition(
            name="read_file",
            description="Read a UTF-8 file from the workspace or staging directory.",
            parameters={
                "type": "object",
                "required": ["path"],
                "additionalProperties": False,
                "properties": {
                    "scope": {"type": "string", "enum": ["workspace", "staging"], "default": "workspace"},
                    "path": {"type": "string", "minLength": 1, "description": "Relative file path"},
                },
            },
        ),
        CanonicalToolDefinition(
            name="list_files",
            description="List relative file paths under the workspace or staging directory.",
            parameters={
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "scope": {"type": "string", "enum": ["workspace", "staging"], "default": "workspace"},
                    "subdir": {"type": "string", "default": ""},
                },
            },
        ),
    ]
    if access_mode == WorkspaceAccessMode.READ_WRITE:
        tools.append(
            CanonicalToolDefinition(
                name="write_workspace_file",
                description="Write a file into the repository workspace (restricted to allowed_write_paths).",
                parameters={
                    "type": "object",
                    "required": ["path", "content"],
                    "additionalProperties": False,
                    "properties": {
                        "path": {"type": "string", "minLength": 1, "description": "Relative path inside workspace"},
                        "content": {"type": "string", "description": "Full UTF-8 file content"},
                    },
                },
            )
        )
    if enable_skills:
        tools.extend(
            [
                CanonicalToolDefinition(
                    name="list_skills",
                    description="List available specialist skills and their domain reference files.",
                    parameters={
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {},
                    },
                ),
                CanonicalToolDefinition(
                    name="read_skill",
                    description=(
                        "Read a specialist skill's SKILL.md instructions or one of its reference markdown files "
                        "(e.g. reference_path='references/saas.md')."
                    ),
                    parameters={
                        "type": "object",
                        "required": ["skill_name"],
                        "additionalProperties": False,
                        "properties": {
                            "skill_name": {"type": "string", "minLength": 1, "description": "Skill name from catalog"},
                            "reference_path": {
                                "type": "string",
                                "description": "Optional relative path in skill dir (e.g. references/saas.md)",
                            },
                        },
                    },
                ),
            ]
        )
    return tuple(tools)


class DirectLLMHarnessAdapter:
    """In-process HarnessAdapter backed directly by `aidlc.adapters.runtime.ModelRuntimeDriver`."""

    def __init__(
        self,
        settings: PlatformSettings | None = None,
        *,
        driver: ModelRuntimeDriver | None = None,
        prompt_assembler: PromptAssembler | None = None,
        telemetry_sink: TelemetrySink | None = None,
    ) -> None:
        self._settings = settings or PlatformSettings()
        self._driver_override = driver
        self._assembler = prompt_assembler or PromptAssembler()
        self._telemetry_sink = telemetry_sink

    def _build_driver(self, request: AgentExecutionRequest | None = None) -> tuple[ModelRuntimeDriver, bool]:
        if self._driver_override is not None:
            return self._driver_override, False

        raw_endpoints = self._settings.build_runtime_endpoints()
        endpoints = [ep for ep in raw_endpoints if isinstance(ep, EndpointConfig)]
        if not endpoints:
            raise ValueError("No LLM API key configured (set GEMINI_API_KEY or LLM_API_KEY in .env).")

        if request is not None:
            primary = endpoints[0]
            endpoints[0] = primary.model_copy(
                update={
                    "provider": request.llm_profile.provider or primary.provider,
                    "base_url": request.llm_profile.base_url or primary.base_url,
                    "model": request.llm_profile.model or primary.model,
                }
            )
        return ModelRuntimeDriver(endpoints, telemetry_sink=self._telemetry_sink), True

    async def health_check(self) -> HarnessCapabilities:
        has_key = self._driver_override is not None or self._settings.get_llm_api_key() is not None
        return HarnessCapabilities(
            harness_name="aidlc-direct-llm",
            healthy=has_key,
            supports_headless=True,
            supports_tool_allowlist=True,
            supports_usage_reporting=True,
            supports_turn_limit=True,
            details={
                "provider": self._settings.llm_provider,
                "model": self._settings.get_llm_model(),
                "base_url": self._settings.get_llm_base_url(),
                "api_key_configured": str(has_key),
            },
        )

    def _execute_tool(
        self,
        tool_call: CanonicalToolCall,
        *,
        workspace_root: Path,
        staging_dir: Path,
        access_mode: WorkspaceAccessMode,
        allowed_write_paths: list[str],
        skill_catalog: SkillCatalog | None = None,
    ) -> CanonicalMessage:
        args = tool_call.arguments
        try:
            if tool_call.name == "list_skills":
                skills_data = skill_catalog.list_skills() if skill_catalog is not None else []
                return CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    content=json.dumps({"skills": skills_data}, ensure_ascii=False),
                )

            if tool_call.name == "read_skill":
                if skill_catalog is None:
                    raise PermissionError("Skill loading is disabled.")
                skill_name = str(args["skill_name"])
                ref_path = str(args["reference_path"]) if args.get("reference_path") else None
                content = skill_catalog.read_skill(skill_name, ref_path)
                return CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    content=content,
                )

            if tool_call.name == "write_artifact":
                target = _safe_resolve_under(staging_dir, str(args["path"]))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(str(args["content"]), encoding="utf-8")
                return CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    content=json.dumps({"ok": True, "written": target.relative_to(staging_dir).as_posix()}),
                )

            if tool_call.name == "write_workspace_file":
                if access_mode != WorkspaceAccessMode.READ_WRITE:
                    raise PermissionError("Workspace is not writable in current access_mode.")
                rel = str(args["path"]).strip().replace("\\", "/").lstrip("./")
                if not _is_path_allowed(rel, allowed_write_paths):
                    raise PermissionError(f"Path '{rel}' is outside allowed_write_paths.")
                target = _safe_resolve_under(workspace_root, rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(str(args["content"]), encoding="utf-8")
                return CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    content=json.dumps({"ok": True, "written": rel}),
                )

            if tool_call.name == "read_file":
                scope = str(args.get("scope", "workspace"))
                if scope == "workspace" and access_mode == WorkspaceAccessMode.NONE:
                    raise PermissionError("Workspace read access is disabled in access_mode=none.")
                base = staging_dir if scope == "staging" else workspace_root
                target = _safe_resolve_under(base, str(args["path"]))
                text = target.read_text(encoding="utf-8", errors="replace")
                return CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    content=text,
                )

            if tool_call.name == "list_files":
                scope = str(args.get("scope", "workspace"))
                if scope == "workspace" and access_mode == WorkspaceAccessMode.NONE:
                    raise PermissionError("Workspace read access is disabled in access_mode=none.")
                base = staging_dir if scope == "staging" else workspace_root
                subdir = str(args.get("subdir", "")).strip()
                root = _safe_resolve_under(base, subdir) if subdir else base.resolve()
                files = [
                    p.relative_to(base.resolve()).as_posix()
                    for p in sorted(root.rglob("*"))
                    if p.is_file() and ".git" not in p.parts
                ][:200]
                return CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    content=json.dumps({"files": files}),
                )

            raise ValueError(f"Unsupported tool '{tool_call.name}'.")
        except Exception as exc:
            return CanonicalMessage(
                role=CanonicalRole.TOOL,
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                is_error=True,
                content=json.dumps({"ok": False, "error": str(exc)}),
            )

    async def execute(
        self,
        request: AgentExecutionRequest,
        on_heartbeat: HeartbeatCallback,
        cancel_event: asyncio.Event,
    ) -> AgentExecutionResult:
        started = time.monotonic()
        api_key = self._settings.get_llm_api_key()
        secrets = [api_key] if api_key else []
        metadata = HarnessMetadata(harness_name="aidlc-direct-llm")

        try:
            driver, owns_driver = self._build_driver(request)
        except ValueError as exc:
            return AgentExecutionResult(
                execution_id=request.execution_id,
                agent_id=request.agent_id,
                status=ExecutionStatus.FAILED,
                reason_code=ReasonCode.HARNESS_EXECUTION_FAILED,
                error_message=str(exc),
                harness_metadata=metadata,
            )

        assembled = self._assembler.assemble(request)
        skill_catalog = SkillCatalog.load_for_agent(self._settings, request.agent_id)
        skill_section = skill_catalog.render_catalog_prompt()
        effective_system_prompt = (
            f"{assembled.system_prefix}\n\n---\n\n{skill_section}" if skill_section else assembled.system_prefix
        )
        staging_dir = Path(request.workspace.staging_path).resolve()
        staging_dir.mkdir(parents=True, exist_ok=True)
        workspace_root = Path(request.workspace.root_path).resolve()
        workspace_root.mkdir(parents=True, exist_ok=True)
        before_snapshot = _snapshot_tree_hashes(workspace_root)

        tools = _build_sandbox_tools(request.workspace.access_mode, enable_skills=len(skill_catalog) > 0)
        history: list[CanonicalMessage] = [
            CanonicalMessage(role=CanonicalRole.USER, content=assembled.task_message)
        ]

        phase = _PHASE_MAP.get(request.phase, ExecutionPhase.CODING)
        effort = _EFFORT_MAP.get(request.llm_profile.reasoning_effort, RuntimeReasoningEffort.HIGH)
        enable_thinking = request.llm_profile.thinking.type == ThinkingType.ENABLED

        total_prompt = 0
        total_cached = 0
        total_completion = 0
        total_tool_calls = 0
        final_text = ""
        deadline = started + request.budget.timeout_seconds

        try:
            turn_index = 0
            while True:
                if cancel_event.is_set():
                    return AgentExecutionResult(
                        execution_id=request.execution_id,
                        agent_id=request.agent_id,
                        status=ExecutionStatus.FAILED,
                        reason_code=ReasonCode.CANCELLED,
                        error_message="Execution cancelled by caller.",
                        usage=UsageMetrics(
                            prompt_tokens=total_prompt,
                            cached_prompt_tokens=total_cached,
                            completion_tokens=total_completion,
                            tool_calls=total_tool_calls,
                            duration_ms=int((time.monotonic() - started) * 1000),
                        ),
                        harness_metadata=metadata,
                    )

                if time.monotonic() >= deadline:
                    return AgentExecutionResult(
                        execution_id=request.execution_id,
                        agent_id=request.agent_id,
                        status=ExecutionStatus.FAILED,
                        reason_code=ReasonCode.DEEPSEEK_TIMEOUT,
                        error_message=f"Direct LLM execution exceeded timeout ({request.budget.timeout_seconds}s).",
                        usage=UsageMetrics(
                            prompt_tokens=total_prompt,
                            cached_prompt_tokens=total_cached,
                            completion_tokens=total_completion,
                            tool_calls=total_tool_calls,
                            duration_ms=int((time.monotonic() - started) * 1000),
                        ),
                        harness_metadata=metadata,
                    )

                turn_index += 1
                await on_heartbeat(
                    HeartbeatProgress(
                        execution_id=request.execution_id,
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                        tool_calls_observed=total_tool_calls,
                        stage=f"llm_turn_{turn_index}",
                    )
                )

                turn_req = CanonicalTurnRequest(
                    system_prompt=effective_system_prompt,
                    messages=tuple(history),
                    tools=tools,
                    config=AdapterExecutionConfig(
                        trace_id=f"{request.execution_id}:turn-{turn_index}",
                        phase=phase,
                        reasoning_effort_override=effort,
                        enable_thinking_override=enable_thinking,
                        max_tokens=request.llm_profile.max_output_tokens,
                    ),
                )

                done_event: DoneEvent | None = None
                error_event: ErrorEvent | None = None
                tool_error_msgs: list[CanonicalMessage] = []

                async for ev in driver.stream_turn(turn_req, cancel_event=cancel_event):
                    if isinstance(ev, ToolErrorEvent):
                        tool_error_msgs.append(ev.tool_message)
                    elif isinstance(ev, DoneEvent):
                        done_event = ev
                    elif isinstance(ev, ErrorEvent):
                        error_event = ev

                if error_event is not None:
                    reason = (
                        ReasonCode.DEEPSEEK_RATE_LIMITED
                        if error_event.error.code == "RATE_LIMITED"
                        else (
                            ReasonCode.DEEPSEEK_TIMEOUT
                            if error_event.error.code == "TIMEOUT"
                            else (
                                ReasonCode.CANCELLED
                                if error_event.error.code == "ABORTED"
                                else ReasonCode.HARNESS_EXECUTION_FAILED
                            )
                        )
                    )
                    return AgentExecutionResult(
                        execution_id=request.execution_id,
                        agent_id=request.agent_id,
                        status=ExecutionStatus.FAILED,
                        reason_code=reason,
                        error_message=sanitize_text(error_event.error.message, secrets),
                        usage=UsageMetrics(
                            prompt_tokens=total_prompt,
                            cached_prompt_tokens=total_cached,
                            completion_tokens=total_completion,
                            tool_calls=total_tool_calls,
                            duration_ms=int((time.monotonic() - started) * 1000),
                        ),
                        harness_metadata=metadata,
                    )

                if done_event is None:
                    return AgentExecutionResult(
                        execution_id=request.execution_id,
                        agent_id=request.agent_id,
                        status=ExecutionStatus.FAILED,
                        reason_code=ReasonCode.HARNESS_EXECUTION_FAILED,
                        error_message="LLM stream ended without DoneEvent.",
                        harness_metadata=metadata,
                    )

                total_prompt += done_event.telemetry.prompt_tokens
                total_cached += done_event.telemetry.cached_tokens
                total_completion += done_event.telemetry.completion_tokens

                assistant_msg = done_event.assistant_message
                history.append(assistant_msg)
                if assistant_msg.content:
                    final_text = assistant_msg.content

                if not assistant_msg.tool_calls and not tool_error_msgs:
                    history = driver.commit_turn_history(history)
                    break

                total_tool_calls += len(assistant_msg.tool_calls) + len(tool_error_msgs)
                if total_tool_calls > request.budget.max_tool_calls:
                    return AgentExecutionResult(
                        execution_id=request.execution_id,
                        agent_id=request.agent_id,
                        status=ExecutionStatus.FAILED,
                        reason_code=ReasonCode.RETRY_BUDGET_EXHAUSTED,
                        error_message=f"Exceeded max_tool_calls budget ({request.budget.max_tool_calls}).",
                        usage=UsageMetrics(
                            prompt_tokens=total_prompt,
                            cached_prompt_tokens=total_cached,
                            completion_tokens=total_completion,
                            tool_calls=total_tool_calls,
                            duration_ms=int((time.monotonic() - started) * 1000),
                        ),
                        harness_metadata=metadata,
                    )

                history.extend(tool_error_msgs)
                for tc in assistant_msg.tool_calls:
                    tool_result = self._execute_tool(
                        tc,
                        workspace_root=workspace_root,
                        staging_dir=staging_dir,
                        access_mode=request.workspace.access_mode,
                        allowed_write_paths=request.workspace.allowed_write_paths,
                        skill_catalog=skill_catalog,
                    )
                    history.append(tool_result)
        finally:
            if owns_driver:
                await driver.aclose()

        duration_ms = int((time.monotonic() - started) * 1000)
        usage = UsageMetrics(
            prompt_tokens=total_prompt,
            cached_prompt_tokens=total_cached,
            completion_tokens=total_completion,
            tool_calls=total_tool_calls,
            duration_ms=duration_ms,
        )

        after_snapshot = _snapshot_tree_hashes(workspace_root)
        modified_files, unauthorized_files = _detect_write_violations(
            before_snapshot,
            after_snapshot,
            request.workspace.access_mode,
            request.workspace.allowed_write_paths,
        )
        if unauthorized_files:
            return AgentExecutionResult(
                execution_id=request.execution_id,
                agent_id=request.agent_id,
                status=ExecutionStatus.BLOCKED,
                reason_code=ReasonCode.WORKSPACE_CONFLICT,
                error_message=f"Unauthorized workspace writes detected: {', '.join(unauthorized_files)}",
                usage=usage,
                harness_metadata=metadata,
            )

        sanitized_text = sanitize_text(final_text, secrets)
        produced = _collect_staged_artifacts(staging_dir, request)
        return _build_result_from_summary(
            request=request,
            final_text=sanitized_text,
            produced=produced,
            modified_files=modified_files,
            usage=usage,
            metadata=metadata,
        )


def _build_result_from_summary(
    *,
    request: AgentExecutionRequest,
    final_text: str,
    produced: list[Any],
    modified_files: list[str],
    usage: UsageMetrics,
    metadata: HarnessMetadata,
) -> AgentExecutionResult:
    summary = extract_execution_summary(final_text)
    if summary is None:
        return AgentExecutionResult(
            execution_id=request.execution_id,
            agent_id=request.agent_id,
            status=ExecutionStatus.SUCCEEDED,
            produced_artifacts=produced,
            workspace_changes=WorkspaceChanges(modified_files=modified_files),
            usage=usage,
            harness_metadata=metadata,
            raw_output=final_text or None,
            notes="Completed without explicit ExecutionSummary JSON envelope.",
        )

    status = parse_summary_status(summary.get("status")) or ExecutionStatus.SUCCEEDED
    reason_code: ReasonCode | None = None
    if summary.get("reason_code"):
        try:
            reason_code = ReasonCode(str(summary["reason_code"]))
        except ValueError:
            reason_code = ReasonCode.INVALID_AGENT_OUTPUT

    collab_requests = [
        CollaborationRequest.model_validate(item) for item in summary.get("collaboration_requests", []) or []
    ]
    collab_response = (
        CollaborationResponse.model_validate(summary["collaboration_response"])
        if summary.get("collaboration_response")
        else None
    )
    conflicts = [ConflictRecord.model_validate(item) for item in summary.get("conflicts_detected", []) or []]
    notes = str(summary["notes"]) if summary.get("notes") is not None else None
    error_message = (
        str(summary["error_message"])
        if summary.get("error_message")
        else (notes if status in {ExecutionStatus.BLOCKED, ExecutionStatus.FAILED} else None)
    )
    if status in {ExecutionStatus.BLOCKED, ExecutionStatus.FAILED}:
        reason_code = reason_code or ReasonCode.HARNESS_EXECUTION_FAILED
        error_message = error_message or f"Agent returned {status.value} without error_message"

    return AgentExecutionResult(
        execution_id=request.execution_id,
        agent_id=request.agent_id,
        status=status,
        reason_code=reason_code if status != ExecutionStatus.SUCCEEDED else None,
        error_message=error_message,
        produced_artifacts=produced,
        collaboration_requests=collab_requests,
        collaboration_response=collab_response,
        conflicts_detected=conflicts,
        workspace_changes=WorkspaceChanges(modified_files=modified_files),
        usage=usage,
        harness_metadata=metadata,
        raw_output=final_text or None,
        notes=notes,
    )
