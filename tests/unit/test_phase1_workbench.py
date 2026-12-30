"""Unit & API tests for BA SkillCatalog and Phase 1 Interactive BA Workbench."""

from __future__ import annotations

import io
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from aidlc.adapters.runtime import (
    CanonicalMessage,
    CanonicalRole,
    CanonicalToolCall,
    CanonicalTurnRequest,
    DoneEvent,
    ExecutionPhase,
    FinishReason,
    RuntimeReasoningEffort,
    TurnTelemetry,
)
from aidlc.adapters.skill_loader import SkillCatalog
from aidlc.contracts.enums import AgentId
from aidlc.core.config import PlatformSettings
from aidlc.phase1.app import create_phase1_app
from aidlc.phase1.session import PHASE1_ARTIFACT_KEYS, Phase1SessionService


def _valid_ba_artifacts() -> dict[str, str]:
    return {
        "product-brief.md": (
            "---\n"
            "artifact_key: product-brief.md\n"
            "schema: aidlc.product-brief@1.0.0\n"
            "version: 1\n"
            "created_by: product-agent\n"
            "dependencies: []\n"
            "---\n\n"
            "## Problem Statement\nSmall teams lose track of tasks.\n\n"
            "## Business Objectives\n- GOAL-001: Reduce missed deadlines by 40%.\n\n"
            "## Target Users\n- Team Admin and Team Member.\n\n"
            "## MVP Scope (In Scope)\n- Kanban task board.\n\n"
            "## Out of Scope\n- Mobile native app.\n\n"
            "## Feature Priorities\n- P0: Task creation and Kanban.\n\n"
            "## Open Assumptions & Risks\n- [ASSUMPTION] Email notifications via SMTP.\n"
        ),
        "requirements.md": (
            "---\n"
            "artifact_key: requirements.md\n"
            "schema: aidlc.requirements@1.0.0\n"
            "version: 1\n"
            "created_by: product-agent\n"
            "dependencies: [product-brief.md]\n"
            "---\n\n"
            "## Functional Requirements\n- FR-001 (GOAL-001): Users can create and move tasks across columns.\n\n"
            "## Non-Functional Requirements\n- NFR-001: API p95 latency under 300ms.\n\n"
            "## Constraints & Dependencies\n- Web browser support for Chrome/Edge.\n"
        ),
        "user-stories.md": (
            "---\n"
            "artifact_key: user-stories.md\n"
            "schema: aidlc.user-stories@1.0.0\n"
            "version: 1\n"
            "created_by: product-agent\n"
            "dependencies: [requirements.md]\n"
            "---\n\n"
            "## User Roles\n- Team Member\n\n"
            "## User Stories\n"
            "- US-001 [P0] (FR-001): As a Team Member, I want to create tasks so that work is tracked.\n"
        ),
        "acceptance-criteria.md": (
            "---\n"
            "artifact_key: acceptance-criteria.md\n"
            "schema: aidlc.acceptance-criteria@1.0.0\n"
            "version: 1\n"
            "created_by: product-agent\n"
            "dependencies: [user-stories.md, business-rules.md]\n"
            "---\n\n"
            "## Acceptance Criteria\n"
            "- AC-001 (US-001, FR-001, BR-001): Given a logged-in member, when creating a task with a title, "
            "then it appears in To Do.\n\n"
            "## UI & Interaction Expectations\n- Task modal requires non-empty title.\n"
        ),
        "business-rules.md": (
            "---\n"
            "artifact_key: business-rules.md\n"
            "schema: aidlc.business-rules@1.0.0\n"
            "version: 1\n"
            "created_by: product-agent\n"
            "dependencies: [requirements.md]\n"
            "---\n\n"
            "## Domain Rules\n- BR-001 (FR-001): Task title must be 3-120 characters.\n\n"
            "## Validation & Authorization Rules\n- Only project members can create tasks.\n\n"
            "## State Transitions & Edge Cases\n- To Do -> In Progress -> Done.\n"
        ),
    }


class _FakeDriver:
    """Deterministic fake ModelRuntimeDriver that exercises BA skill lookup and artifact writing."""

    def __init__(self) -> None:
        self.calls: list[CanonicalTurnRequest] = []

    async def stream_turn(self, request: CanonicalTurnRequest, cancel_event: Any = None) -> AsyncIterator[Any]:
        self.calls.append(request)
        tool_names = {t.name for t in request.tools}
        has_tool_result = any(m.role == CanonicalRole.TOOL for m in request.messages)
        telemetry = TurnTelemetry(
            trace_id=request.config.trace_id,
            provider="gemini",
            model="gemini-2.5-flash",
            phase=ExecutionPhase.PLANNING,
            reasoning_effort=RuntimeReasoningEffort.HIGH,
            thinking_enabled=True,
            ttft_ms=10.0,
            total_latency_ms=50.0,
            tokens_per_sec=100.0,
            prompt_tokens=100,
            cached_tokens=0,
            cache_hit_ratio=0.0,
            reasoning_tokens=0,
            completion_tokens=50,
            tool_parse_repaired=0,
        )

        # Generation mode: write all 5 artifacts first, then return summary
        if "write_artifact" in tool_names:
            already_written = any(
                m.role == CanonicalRole.TOOL and m.tool_name == "write_artifact" for m in request.messages
            )
            if not already_written:
                tcs = tuple(
                    CanonicalToolCall(
                        id=f"tc-art-{idx}",
                        name="write_artifact",
                        arguments={"path": fname, "content": content},
                    )
                    for idx, (fname, content) in enumerate(_valid_ba_artifacts().items(), start=1)
                )
                yield DoneEvent(
                    assistant_message=CanonicalMessage(role=CanonicalRole.ASSISTANT, content="", tool_calls=tcs),
                    finish_reason=FinishReason.TOOL_CALLS,
                    telemetry=telemetry,
                )
                return

            yield DoneEvent(
                assistant_message=CanonicalMessage(
                    role=CanonicalRole.ASSISTANT,
                    content="Đã sinh đầy đủ 5 tài liệu chuẩn BA.",
                ),
                finish_reason=FinishReason.STOP,
                telemetry=telemetry,
            )
            return

        # Discovery mode: first read BA skill + saas reference, then ask clarification questions
        if not has_tool_result:
            yield DoneEvent(
                assistant_message=CanonicalMessage(
                    role=CanonicalRole.ASSISTANT,
                    content="",
                    tool_calls=(
                        CanonicalToolCall(
                            id="tc-skill-1",
                            name="read_skill",
                            arguments={"skill_name": "business-analyst-agent", "reference_path": "references/saas.md"},
                        ),
                    ),
                ),
                finish_reason=FinishReason.TOOL_CALLS,
                telemetry=telemetry,
            )
            return

        yield DoneEvent(
            assistant_message=CanonicalMessage(
                role=CanonicalRole.ASSISTANT,
                content=(
                    "Tôi đã đọc skill BA SaaS. Xin làm rõ 2 câu hỏi:\n"
                    "1. Có cần phân quyền Guest không?\n"
                    "2. SLA mục tiêu là gì?"
                ),
            ),
            finish_reason=FinishReason.STOP,
            telemetry=telemetry,
        )

    async def aclose(self) -> None:
        return None


def test_skill_catalog_discovers_ba_skills_and_references() -> None:
    settings = PlatformSettings()
    catalog = SkillCatalog.load_for_agent(settings, AgentId.PRODUCT)
    names = {s.name for s in catalog.skills}
    assert "business-analyst-agent" in names
    assert "requirements-discovery" in names
    assert "aidlc-artifact-conventions" in names

    ba = catalog.get("business-analyst-agent")
    assert ba is not None
    assert "references/saas.md" in ba.references

    skill_text = catalog.read_skill("business-analyst-agent")
    assert "Business Analyst Agent" in skill_text

    ref_text = catalog.read_skill("business-analyst-agent", "references/saas.md")
    assert len(ref_text) > 50

    with pytest.raises(ValueError, match="Path traversal"):
        catalog.read_skill("business-analyst-agent", "../../secret.txt")


def test_phase1_workbench_api_end_to_end(tmp_path: Path) -> None:
    fake_driver = _FakeDriver()
    service = Phase1SessionService(
        settings=PlatformSettings(),
        sessions_root=tmp_path / "phase1-sessions",
        driver=fake_driver,  # type: ignore[arg-type]
    )
    app = create_phase1_app(service=service)
    client = TestClient(app)

    # 1. UI HTML & status
    home = client.get("/")
    assert home.status_code == 200
    assert "AI-DLC · Phase 1 BA" in home.text

    status = client.get("/api/phase1/status").json()
    assert status["api_key_configured"] is True
    assert any(s["name"] == "business-analyst-agent" for s in status["skills"])

    # 2. Create session & chat HITL turn
    created = client.post("/api/phase1/sessions", json={"language": "vi"}).json()
    sid = created["session_id"]

    chat1_resp = client.post(
        f"/api/phase1/sessions/{sid}/chat",
        json={"message": "Tôi muốn làm SaaS quản lý công việc cho nhóm nhỏ."},
    )
    assert chat1_resp.status_code == 200, chat1_resp.text
    chat1 = chat1_resp.json()
    assert len(chat1["messages"]) == 2
    assert "business-analyst-agent/references/saas.md" in chat1["skills_used"]
    assert "câu hỏi" in chat1["messages"][-1]["content"]

    # 3. Confirm & generate all 5 BA artifacts
    gen_resp = client.post(f"/api/phase1/sessions/{sid}/generate", json={"extra_instructions": ""})
    assert gen_resp.status_code == 200, gen_resp.text
    gen = gen_resp.json()
    assert gen["status"] == "generated"
    assert gen["artifact_version"] == 1
    assert set(gen["artifacts"].keys()) == set(PHASE1_ARTIFACT_KEYS)
    assert gen["validation"]["all_valid"] is True

    # 4. Download individual file & zip bundle
    dl_one = client.get(f"/api/phase1/sessions/{sid}/artifacts/product-brief.md")
    assert dl_one.status_code == 200
    assert "GOAL-001" in dl_one.text

    dl_zip = client.get(f"/api/phase1/sessions/{sid}/download.zip")
    assert dl_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(dl_zip.content)) as zf:
        assert set(zf.namelist()) == set(PHASE1_ARTIFACT_KEYS)


def test_stream_multiplexer_handles_gemini_parallel_tool_calls_without_index() -> None:
    from aidlc.adapters.runtime.translator import StreamMultiplexer
    from aidlc.phase1.session import _build_discovery_tools

    mux = StreamMultiplexer(_build_discovery_tools())
    # Simulate Gemini OpenAI-compatible SSE chunks where `index` is omitted/0 but each call has its own `id`
    mux.ingest_chunk(
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "id": "call_111",
                                "type": "function",
                                "function": {
                                    "name": "read_skill",
                                    "arguments": (
                                        '{"skill_name":"business-analyst-agent",'
                                        '"reference_path":"references/saas.md"}'
                                    ),
                                },
                            }
                        ]
                    },
                }
            ]
        }
    )
    mux.ingest_chunk(
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "id": "call_222",
                                "type": "function",
                                "function": {
                                    "name": "read_skill",
                                    "arguments": '{"skill_name":"requirements-discovery"}',
                                },
                            }
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        }
    )
    final = mux.finalize()
    assert not final.tool_errors
    assert len(final.tool_calls) == 2
    assert final.tool_calls[0].id == "call_111"
    assert final.tool_calls[0].name == "read_skill"
    assert final.tool_calls[0].arguments == {
        "skill_name": "business-analyst-agent",
        "reference_path": "references/saas.md",
    }
    assert final.tool_calls[1].id == "call_222"
    assert final.tool_calls[1].name == "read_skill"
    assert final.tool_calls[1].arguments == {"skill_name": "requirements-discovery"}
