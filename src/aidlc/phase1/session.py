"""Interactive Phase 1 Product Agent (BA + HITL) session service with BA skill loading and artifact validation."""

from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from aidlc.adapters.prompt_assembler import PromptAssembler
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
    ToolErrorEvent,
)
from aidlc.adapters.skill_loader import SkillCatalog
from aidlc.contracts.enums import AgentId, ReasoningEffort, ThinkingType
from aidlc.core.config import PlatformSettings
from aidlc.definitions import DefinitionRegistry
from aidlc.validation.cross_refs import ArtifactIdSummary, validate_cross_references
from aidlc.validation.markdown_profile import validate_markdown_artifact

PHASE1_ARTIFACT_KEYS: tuple[str, ...] = (
    "product-brief.md",
    "requirements.md",
    "user-stories.md",
    "acceptance-criteria.md",
    "business-rules.md",
)

_EFFORT_MAP: dict[ReasoningEffort, RuntimeReasoningEffort] = {
    ReasoningEffort.NONE: RuntimeReasoningEffort.NONE,
    ReasoningEffort.LOW: RuntimeReasoningEffort.LOW,
    ReasoningEffort.HIGH: RuntimeReasoningEffort.HIGH,
    ReasoningEffort.MAX: RuntimeReasoningEffort.XHIGH,
}


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class ChatMessage(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    role: Literal["user", "assistant"]
    content: str
    created_at: str = Field(default_factory=_now_iso)
    skills_used: list[str] = Field(default_factory=list)
    mode: Literal["discovery", "generation"] = "discovery"


class ArtifactRecord(BaseModel):
    filename: str
    content: str
    version: int = 1
    valid: bool = True
    errors: list[str] = Field(default_factory=list)
    updated_at: str = Field(default_factory=_now_iso)


class ValidationSummary(BaseModel):
    all_valid: bool = False
    missing_artifacts: list[str] = Field(default_factory=list)
    cross_ref_errors: list[str] = Field(default_factory=list)
    artifact_errors: dict[str, list[str]] = Field(default_factory=dict)


class Phase1Session(BaseModel):
    session_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    title: str = "New BA Session"
    language: Literal["vi", "en"] = "vi"
    status: Literal["discovering", "generated"] = "discovering"
    artifact_version: int = 0
    created_at: str = Field(default_factory=_now_iso)
    updated_at: str = Field(default_factory=_now_iso)
    messages: list[ChatMessage] = Field(default_factory=list)
    skills_used: list[str] = Field(default_factory=list)
    artifacts: dict[str, ArtifactRecord] = Field(default_factory=dict)
    validation: ValidationSummary = Field(default_factory=ValidationSummary)


def _safe_artifact_filename(raw_path: str) -> str:
    cleaned = raw_path.strip().replace("\\", "/").lstrip("/")
    name = Path(cleaned).name
    if not name or "/" in name or "\\" in name or name in {".", ".."}:
        raise ValueError(f"Invalid artifact filename: {raw_path!r}")
    if not name.endswith(".md"):
        raise ValueError(f"Phase 1 BA artifacts must be Markdown (.md), got: {name!r}")
    return name


def _build_discovery_tools() -> tuple[CanonicalToolDefinition, ...]:
    return (
        CanonicalToolDefinition(
            name="list_skills",
            description="List all available BA/Product skills and their domain reference files.",
            parameters={"type": "object", "additionalProperties": False, "properties": {}},
        ),
        CanonicalToolDefinition(
            name="read_skill",
            description=(
                "Read a specialist skill's SKILL.md or one of its domain reference files "
                "(e.g. skill_name='business-analyst-agent', reference_path='references/saas.md')."
            ),
            parameters={
                "type": "object",
                "required": ["skill_name"],
                "additionalProperties": False,
                "properties": {
                    "skill_name": {"type": "string", "minLength": 1},
                    "reference_path": {"type": "string"},
                },
            },
        ),
    )


def _build_generation_tools() -> tuple[CanonicalToolDefinition, ...]:
    return (
        *_build_discovery_tools(),
        CanonicalToolDefinition(
            name="write_artifact",
            description=(
                "Write one of the 5 Phase 1 BA Markdown artifacts "
                "(product-brief.md, requirements.md, user-stories.md, acceptance-criteria.md, business-rules.md)."
            ),
            parameters={
                "type": "object",
                "required": ["path", "content"],
                "additionalProperties": False,
                "properties": {
                    "path": {"type": "string", "minLength": 1},
                    "content": {"type": "string"},
                },
            },
        ),
        CanonicalToolDefinition(
            name="read_artifact",
            description="Read an existing BA artifact file in the current session to inspect or revise it.",
            parameters={
                "type": "object",
                "required": ["path"],
                "additionalProperties": False,
                "properties": {
                    "path": {"type": "string", "minLength": 1},
                },
            },
        ),
        CanonicalToolDefinition(
            name="list_artifacts",
            description="List all BA artifact files currently saved in this session.",
            parameters={"type": "object", "additionalProperties": False, "properties": {}},
        ),
    )


class Phase1SessionService:
    """Manages interactive Phase 1 BA HITL sessions, skill access, and validated BA artifact generation."""

    def __init__(
        self,
        settings: PlatformSettings | None = None,
        *,
        sessions_root: Path | None = None,
        driver: ModelRuntimeDriver | None = None,
    ) -> None:
        self._settings = settings or PlatformSettings()
        self._sessions_root = (
            sessions_root or (self._settings.workspaces_root.parent / "phase1-sessions")
        ).resolve()
        self._sessions_root.mkdir(parents=True, exist_ok=True)
        self._driver_override = driver
        self._assembler = PromptAssembler()
        self._registry = DefinitionRegistry.load()

    def reload_settings(self) -> PlatformSettings:
        """Reload `.env` settings so API key updates take effect without restarting if needed."""
        if self._driver_override is None:
            self._settings = PlatformSettings()
        return self._settings

    def get_skill_catalog(self) -> SkillCatalog:
        return SkillCatalog.load_for_agent(self._settings, AgentId.PRODUCT)

    def get_status_info(self) -> dict[str, Any]:
        cfg = self.reload_settings()
        catalog = self.get_skill_catalog()
        has_key = self._driver_override is not None or cfg.get_llm_api_key() is not None
        return {
            "provider": cfg.llm_provider,
            "model": cfg.get_llm_model(),
            "base_url": cfg.get_llm_base_url(),
            "api_key_configured": has_key,
            "skills_enabled": cfg.skills_enabled,
            "skills": catalog.list_skills(),
            "expected_artifacts": list(PHASE1_ARTIFACT_KEYS),
        }

    def _session_dir(self, session_id: str) -> Path:
        cleaned = session_id.strip()
        if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned:
            raise ValueError(f"Invalid session_id: {session_id!r}")
        return (self._sessions_root / cleaned).resolve()

    def _session_file(self, session_id: str) -> Path:
        return self._session_dir(session_id) / "session.json"

    def _artifacts_dir(self, session_id: str) -> Path:
        return self._session_dir(session_id) / "artifacts"

    def _save_session(self, session: Phase1Session) -> Phase1Session:
        session.updated_at = _now_iso()
        sdir = self._session_dir(session.session_id)
        sdir.mkdir(parents=True, exist_ok=True)
        self._session_file(session.session_id).write_text(
            session.model_dump_json(indent=2),
            encoding="utf-8",
        )
        return session

    def create_session(self, *, title: str | None = None, language: Literal["vi", "en"] = "vi") -> Phase1Session:
        session = Phase1Session(
            title=(title or "Phiên phân tích BA mới").strip()[:100],
            language=language,
        )
        return self._save_session(session)

    def get_session(self, session_id: str) -> Phase1Session:
        path = self._session_file(session_id)
        if not path.is_file():
            raise FileNotFoundError(f"Session '{session_id}' not found.")
        return Phase1Session.model_validate_json(path.read_text(encoding="utf-8"))

    def list_sessions(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        if not self._sessions_root.is_dir():
            return rows
        for entry in self._sessions_root.iterdir():
            meta_file = entry / "session.json"
            if not meta_file.is_file():
                continue
            try:
                sess = Phase1Session.model_validate_json(meta_file.read_text(encoding="utf-8"))
                rows.append(
                    {
                        "session_id": sess.session_id,
                        "title": sess.title,
                        "language": sess.language,
                        "status": sess.status,
                        "message_count": len(sess.messages),
                        "artifact_count": len(sess.artifacts),
                        "artifact_version": sess.artifact_version,
                        "updated_at": sess.updated_at,
                    }
                )
            except Exception:
                continue
        rows.sort(key=lambda r: str(r["updated_at"]), reverse=True)
        return rows

    def delete_session(self, session_id: str) -> None:
        import shutil

        sdir = self._session_dir(session_id)
        if sdir.is_dir():
            shutil.rmtree(sdir)

    def _build_driver(self) -> tuple[ModelRuntimeDriver, bool]:
        if self._driver_override is not None:
            return self._driver_override, False
        cfg = self.reload_settings()
        raw_endpoints = cfg.build_runtime_endpoints()
        endpoints = [ep for ep in raw_endpoints if isinstance(ep, EndpointConfig)]
        if not endpoints:
            raise ValueError(
                "Chưa cấu hình API Key trong file .env (hãy điền GEMINI_API_KEY và LLM_PROVIDER=gemini)."
            )
        return ModelRuntimeDriver(endpoints), True

    def _build_system_prompt(
        self,
        *,
        language: Literal["vi", "en"],
        mode: Literal["discovery", "generation"],
        catalog: SkillCatalog,
    ) -> str:
        base_prefix, _ = self._assembler.load_stable_prefix(AgentId.PRODUCT)
        skill_section = catalog.render_catalog_prompt()
        lang_label = "Vietnamese (Tiếng Việt)" if language == "vi" else "English"

        if mode == "discovery":
            mode_instructions = f"""
## Interactive Phase 01 Mode — Requirement Discovery & HITL Clarification
You are conversing directly with the stakeholder/user in an iterative **Human-in-the-Loop (HITL)** BA session.
Output language: **{lang_label}**.

### Mandatory Operating Workflow
1. **Consult your BA skills first**: On the first turn (or whenever a new industry/domain appears), call
   `read_skill` on `business-analyst-agent` and `requirements-discovery`, plus any matching domain reference
   (e.g. `references/saas.md`, `references/ecommerce.md`, `references/fintech.md`, `references/erp-crm.md`,
   `references/agile.md`, etc.) so your analysis applies senior BA methodology and domain best practices.
2. **Analyze rigorously**:
   - Summarize what is already clear (Business Problem, Goals, Target Users, Core Scope, Key Rules).
   - Identify gaps, ambiguities, contradictions, edge cases, NFRs, and hidden assumptions.
3. **Ask focused, numbered clarification questions**:
   - Group questions logically and number them (`1.`, `2.`, `3.`...) so the user can answer quickly.
   - Offer concrete recommended defaults/options where helpful.
4. **Iterate until confirmed**:
   - On every follow-up turn, incorporate the user's answers/edits, update the **Confirmed Requirements Summary**,
     and ask only about remaining critical gaps.
   - When the requirements are clear enough for MVP BA documentation, present a clean **Final Confirmation Summary**
     and explicitly tell the user they can click **"Chốt yêu cầu & Sinh 5 tài liệu BA"** (or keep refining).
5. **Do NOT dump all 5 full artifacts in chat** during discovery — keep responses structured and collaborative.
6. Do NOT emit `ExecutionSummary` JSON blocks during interactive chat.
""".strip()
        else:
            artifact_specs: list[str] = []
            for key in PHASE1_ARTIFACT_KEYS:
                art_def = self._registry.artifacts.get(key)
                if art_def is not None:
                    sections = ", ".join(f"`## {s}`" for s in art_def.required_sections)
                    prefixes = ", ".join(f"`{p}-NNN`" for p in art_def.id_prefixes)
                    deps = ", ".join(art_def.dependencies) if art_def.dependencies else "none"
                    artifact_specs.append(
                        f"- `{key}` (schema: `{art_def.schema_id}@{art_def.schema_version}`, "
                        f"dependencies: [{deps}], IDs: {prefixes})\n"
                        f"  - Exact required H2 order: {sections}"
                    )
            specs_block = "\n".join(artifact_specs)
            mode_instructions = f"""
## Phase 01 Finalization Mode — Generate All 5 Standard BA Artifacts
The user has confirmed the requirements. Generate all **5 official AI-DLC Phase 01 BA artifacts**
using the `write_artifact` tool. Write narrative prose in **{lang_label}**, while keeping YAML
front-matter keys, exact H2 section titles, and ID prefixes (`GOAL-NNN`, `FR-NNN`, `NFR-NNN`,
`US-NNN`, `AC-NNN`, `BR-NNN`) strictly compliant with the schema below.

### Mandatory Rules
1. Call `read_skill(skill_name='aidlc-artifact-conventions')` (and `business-analyst-agent` / relevant
   `references/*.md` if helpful) before writing artifacts so every file passes strict validation.
2. Every Markdown file MUST begin with valid YAML front-matter:
```yaml
---
artifact_key: <exact-filename.md>
schema: <schema_id>@1.0.0
version: <integer>
created_by: product-agent
dependencies: [<upstream-artifact-keys>]
---
```
3. Produce ALL 5 files via `write_artifact`:
{specs_block}
4. Ensure 100% traceability:
   - Every `FR-NNN` references at least one `GOAL-NNN`.
   - Every `US-NNN` references at least one `FR-NNN` and has priority `P0`/`P1`/`P2`.
   - Every `US-NNN` is covered by at least one Given/When/Then `AC-NNN` in `acceptance-criteria.md`.
   - Every `BR-NNN` references its related `FR-NNN`.
   - Never reference an ID that is not defined in its owning artifact.
5. After writing all 5 files, reply with a concise summary in **{lang_label}** listing what was
   generated, key decisions captured, and any remaining `[ASSUMPTION]` items for review.
""".strip()

        parts = [base_prefix]
        if skill_section:
            parts.append(skill_section)
        parts.append(mode_instructions)
        return "\n\n---\n\n".join(parts)

    def _execute_tool(
        self,
        tool_call: CanonicalToolCall,
        *,
        catalog: SkillCatalog,
        artifacts_dir: Path,
        skills_used_turn: list[str],
        written_files: dict[str, str],
    ) -> CanonicalMessage:
        args = tool_call.arguments
        try:
            if tool_call.name == "list_skills":
                return CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    content=json.dumps({"skills": catalog.list_skills()}, ensure_ascii=False),
                )

            if tool_call.name == "read_skill":
                skill_name = str(args["skill_name"]).strip()
                ref_path = str(args["reference_path"]).strip() if args.get("reference_path") else None
                content = catalog.read_skill(skill_name, ref_path)
                label = f"{skill_name}/{ref_path}" if ref_path else skill_name
                if label not in skills_used_turn:
                    skills_used_turn.append(label)
                return CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    content=content,
                )

            if tool_call.name == "write_artifact":
                filename = _safe_artifact_filename(str(args["path"]))
                content = str(args["content"])
                artifacts_dir.mkdir(parents=True, exist_ok=True)
                (artifacts_dir / filename).write_text(content, encoding="utf-8")
                written_files[filename] = content
                return CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    content=json.dumps({"ok": True, "written": filename, "chars": len(content)}),
                )

            if tool_call.name == "read_artifact":
                filename = _safe_artifact_filename(str(args["path"]))
                target = artifacts_dir / filename
                if not target.is_file():
                    raise FileNotFoundError(f"Artifact '{filename}' does not exist yet.")
                return CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    content=target.read_text(encoding="utf-8"),
                )

            if tool_call.name == "list_artifacts":
                files = (
                    sorted(p.name for p in artifacts_dir.glob("*.md") if p.is_file())
                    if artifacts_dir.is_dir()
                    else []
                )
                return CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=tool_call.id,
                    tool_name=tool_call.name,
                    content=json.dumps({"files": files}),
                )

            raise ValueError(f"Unsupported tool: {tool_call.name}")
        except Exception as exc:
            return CanonicalMessage(
                role=CanonicalRole.TOOL,
                tool_call_id=tool_call.id,
                tool_name=tool_call.name,
                is_error=True,
                content=json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
            )

    async def _run_agent_loop(
        self,
        *,
        session: Phase1Session,
        history: list[CanonicalMessage],
        mode: Literal["discovery", "generation"],
        max_tool_calls: int,
    ) -> tuple[str, list[str], dict[str, str]]:
        driver, owns_driver = self._build_driver()
        catalog = self.get_skill_catalog()
        system_prompt = self._build_system_prompt(
            language=session.language,
            mode=mode,
            catalog=catalog,
        )
        tools = _build_discovery_tools() if mode == "discovery" else _build_generation_tools()
        artifacts_dir = self._artifacts_dir(session.session_id)

        skills_used_turn: list[str] = []
        written_files: dict[str, str] = {}
        final_text = ""
        total_tool_calls = 0

        effort = _EFFORT_MAP.get(self._settings.llm_reasoning_effort, RuntimeReasoningEffort.HIGH)
        enable_thinking = self._settings.llm_thinking_type == ThinkingType.ENABLED

        try:
            turn_index = 0
            while True:
                turn_index += 1
                turn_req = CanonicalTurnRequest(
                    system_prompt=system_prompt,
                    messages=tuple(history),
                    tools=tools,
                    config=AdapterExecutionConfig(
                        trace_id=f"phase1:{session.session_id}:{mode}:turn-{turn_index}",
                        phase=ExecutionPhase.PLANNING,
                        reasoning_effort_override=effort,
                        enable_thinking_override=enable_thinking,
                        max_tokens=self._settings.llm_max_output_tokens,
                    ),
                )

                done_event: DoneEvent | None = None
                error_event: ErrorEvent | None = None
                tool_error_msgs: list[CanonicalMessage] = []

                async for ev in driver.stream_turn(turn_req):
                    if isinstance(ev, ToolErrorEvent):
                        tool_error_msgs.append(ev.tool_message)
                    elif isinstance(ev, DoneEvent):
                        done_event = ev
                    elif isinstance(ev, ErrorEvent):
                        error_event = ev

                if error_event is not None:
                    raise RuntimeError(f"LLM Error ({error_event.error.code}): {error_event.error.message}")
                if done_event is None:
                    raise RuntimeError("LLM stream ended without completion.")

                assistant_msg = done_event.assistant_message
                history.append(assistant_msg)
                if assistant_msg.content and assistant_msg.content.strip():
                    final_text = assistant_msg.content.strip()

                if not assistant_msg.tool_calls and not tool_error_msgs:
                    break

                total_tool_calls += len(assistant_msg.tool_calls) + len(tool_error_msgs)
                if total_tool_calls > max_tool_calls:
                    break

                valid_call_ids = {tc.id for tc in assistant_msg.tool_calls}
                for err_msg in tool_error_msgs:
                    if err_msg.tool_call_id and err_msg.tool_call_id in valid_call_ids:
                        history.append(err_msg)
                    else:
                        history.append(
                            CanonicalMessage(
                                role=CanonicalRole.USER,
                                content=f"Previous tool call failed validation: {err_msg.content}. Please retry.",
                            )
                        )
                for tc in assistant_msg.tool_calls:
                    tool_result = self._execute_tool(
                        tc,
                        catalog=catalog,
                        artifacts_dir=artifacts_dir,
                        skills_used_turn=skills_used_turn,
                        written_files=written_files,
                    )
                    history.append(tool_result)
        finally:
            if owns_driver:
                await driver.aclose()

        return final_text, skills_used_turn, written_files

    async def send_message(self, session_id: str, user_message: str) -> Phase1Session:
        text = user_message.strip()
        if not text:
            raise ValueError("Nội dung tin nhắn không được để trống.")

        session = self.get_session(session_id)
        if not session.messages and session.title in {"New BA Session", "Phiên phân tích BA mới"}:
            first_line = text.splitlines()[0].strip()
            session.title = (first_line[:60] + "...") if len(first_line) > 60 else first_line

        session.messages.append(ChatMessage(role="user", content=text, mode="discovery"))
        self._save_session(session)

        history = [
            CanonicalMessage(
                role=CanonicalRole.USER if m.role == "user" else CanonicalRole.ASSISTANT,
                content=m.content,
            )
            for m in session.messages
        ]

        reply_text, skills_used_turn, _ = await self._run_agent_loop(
            session=session,
            history=history,
            mode="discovery",
            max_tool_calls=12,
        )

        for label in skills_used_turn:
            if label not in session.skills_used:
                session.skills_used.append(label)

        session.messages.append(
            ChatMessage(
                role="assistant",
                content=reply_text or "(Không có nội dung phản hồi từ Product Agent.)",
                skills_used=skills_used_turn,
                mode="discovery",
            )
        )
        return self._save_session(session)

    def _validate_session_artifacts(self, session: Phase1Session) -> ValidationSummary:
        missing = [key for key in PHASE1_ARTIFACT_KEYS if key not in session.artifacts]
        artifact_errors: dict[str, list[str]] = {}
        id_summaries: dict[str, ArtifactIdSummary] = {}

        for key, record in session.artifacts.items():
            art_def = self._registry.artifacts.get(key)
            if art_def is None:
                record.valid = True
                record.errors = []
                continue
            res = validate_markdown_artifact(record.content, art_def)
            record.valid = res.valid
            record.errors = list(res.errors)
            if res.errors:
                artifact_errors[key] = list(res.errors)
            id_summaries[key] = ArtifactIdSummary(
                artifact_key=key,
                defined_ids=res.defined_ids,
                referenced_ids=res.referenced_ids,
                raw_text=record.content,
            )

        cross_ref_errors = validate_cross_references(id_summaries)
        all_valid = not missing and not artifact_errors and not cross_ref_errors
        return ValidationSummary(
            all_valid=all_valid,
            missing_artifacts=missing,
            cross_ref_errors=cross_ref_errors,
            artifact_errors=artifact_errors,
        )

    async def generate_artifacts(
        self,
        session_id: str,
        *,
        extra_instructions: str = "",
    ) -> Phase1Session:
        session = self.get_session(session_id)
        if not session.messages:
            raise ValueError("Hãy nhập yêu cầu và trao đổi với Product Agent trước khi sinh tài liệu BA.")

        next_version = session.artifact_version + 1
        directive = (
            f"Tôi đã chốt yêu cầu sau quá trình trao đổi trên. "
            f"Hãy dùng tool `write_artifact` để sinh đầy đủ 5 tài liệu chuẩn BA "
            f"(version: {next_version}): "
            f"`product-brief.md`, `requirements.md`, `user-stories.md`, `acceptance-criteria.md`, `business-rules.md`."
        )
        if extra_instructions.strip():
            directive += f"\n\nGhi chú/yêu cầu bổ sung từ người dùng:\n{extra_instructions.strip()}"

        history = [
            CanonicalMessage(
                role=CanonicalRole.USER if m.role == "user" else CanonicalRole.ASSISTANT,
                content=m.content,
            )
            for m in session.messages
        ]
        history.append(CanonicalMessage(role=CanonicalRole.USER, content=directive))

        reply_text, skills_used_turn, written_files = await self._run_agent_loop(
            session=session,
            history=history,
            mode="generation",
            max_tool_calls=24,
        )

        for label in skills_used_turn:
            if label not in session.skills_used:
                session.skills_used.append(label)

        now = _now_iso()
        for filename, content in written_files.items():
            session.artifacts[filename] = ArtifactRecord(
                filename=filename,
                content=content,
                version=next_version,
                updated_at=now,
            )

        if written_files:
            session.artifact_version = next_version
            session.status = "generated"

        session.validation = self._validate_session_artifacts(session)
        session.messages.append(
            ChatMessage(
                role="assistant",
                content=reply_text or f"Đã sinh {len(written_files)} tài liệu BA (v{next_version}).",
                skills_used=skills_used_turn,
                mode="generation",
            )
        )
        return self._save_session(session)

    def build_artifacts_zip(self, session_id: str) -> bytes:
        session = self.get_session(session_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for filename in sorted(session.artifacts):
                zf.writestr(filename, session.artifacts[filename].content)
        return buf.getvalue()
