"""Unified evaluation & unit test suite for `aidlc.adapters.runtime` and `DirectLLMHarnessAdapter`."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from aidlc.adapters import (
    DirectLLMHarnessAdapter,
    HeartbeatProgress,
    PromptAssembler,
    build_cordis_patch_entries,
)
from aidlc.adapters.runtime import (
    AdapterExecutionConfig,
    CanonicalMessage,
    CanonicalRole,
    CanonicalToolCall,
    CanonicalToolDefinition,
    CanonicalTurnRequest,
    ContextBudgetConfig,
    ContextBudgetManager,
    DoneEvent,
    EndpointConfig,
    ExecutionPhase,
    LoopGuardConfig,
    ModelRuntimeDriver,
    RetryPolicyConfig,
    RuntimeReasoningEffort,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolCallCompleteEvent,
    ToolLoopGuard,
    TurnTelemetry,
    apply_reasoning_retention_policy,
    commit_turn_history,
    extract_qwen_xml_tool_calls,
    parse_sse_bytes_stream,
    repair_and_validate_tool_call,
    resolve_phase_routing,
    translate_to_openai_request,
)
from aidlc.contracts import (
    AgentExecutionRequest,
    AgentId,
    ExecutionBudget,
    ExecutionStatus,
    ExpectedOutput,
    LLMProfile,
    PhaseId,
    WorkspaceAccessMode,
    WorkspaceSpec,
)
from aidlc.core.config import GEMINI_DEFAULT_MODEL, GEMINI_OPENAI_BASE_URL, PlatformSettings

EDIT_FILE_TOOL = CanonicalToolDefinition(
    name="edit_file",
    description="Apply a targeted edit to a source file.",
    parameters={
        "type": "object",
        "required": ["path", "line", "content"],
        "additionalProperties": False,
        "properties": {
            "path": {"type": "string", "minLength": 1, "description": "Relative file path"},
            "line": {"type": "integer", "minimum": 1, "description": "1-indexed line number"},
            "content": {"type": "string", "description": "Replacement text"},
            "dryRun": {"type": "boolean", "default": False, "description": "Preview without writing"},
            "tags": {"type": "array", "items": {"type": "string"}, "description": "Optional tags"},
        },
    },
)

READ_FILE_TOOL = CanonicalToolDefinition(
    name="read_file",
    description="Read a slice of a file from disk.",
    parameters={
        "type": "object",
        "required": ["path"],
        "properties": {
            "path": {"type": "string"},
            "startLine": {"type": "integer", "minimum": 1},
            "endLine": {"type": "integer", "minimum": 1},
        },
    },
)

RUN_TESTS_TOOL = CanonicalToolDefinition(
    name="run_tests",
    description="Execute project test suite.",
    parameters={
        "type": "object",
        "required": ["target"],
        "properties": {
            "target": {"type": "string"},
            "verbose": {"type": "boolean"},
            "retries": {"type": "integer"},
            "filterTags": {"type": "array", "items": {"type": "integer"}},
        },
    },
)

STATIC_SYSTEM_PROMPT = "You are an autonomous software engineering harness. Follow tool schemas strictly."


class _FragmentedBytesStream(httpx.AsyncByteStream):
    def __init__(self, payload: bytes, chunk_size: int = 5) -> None:
        self._payload = payload
        self._chunk_size = chunk_size

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for offset in range(0, len(self._payload), self._chunk_size):
            yield self._payload[offset : offset + self._chunk_size]


def _sse_bytes(chunks: list[dict[str, Any]]) -> bytes:
    lines = [":keep-alive\n\n"]
    for chunk in chunks:
        lines.append(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n")
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode("utf-8")


@pytest.mark.asyncio
async def test_sse_reassembly_under_fragmented_packets() -> None:
    sse_raw = _sse_bytes(
        [
            {"choices": [{"index": 0, "delta": {"reasoning_content": "Native step 1. "}}]},
            {"choices": [{"index": 0, "delta": {"content": "<thi"}}]},
            {"choices": [{"index": 0, "delta": {"content": "nk>Inline Tiếng Việt 🚀</th"}}]},
            {"choices": [{"index": 0, "delta": {"content": "ink>Xin chào Việt Nam! 🎯 "}}]},
            {
                "choices": [
                    {
                        "index": 0,
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_frag_01",
                                    "type": "function",
                                    "function": {"name": "read_file", "arguments": '{"pa'},
                                }
                            ]
                        },
                    }
                ]
            },
            {
                "choices": [
                    {
                        "index": 0,
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "function": {"arguments": 'th": "src/main.ts", "startLine": "12"}'}}
                            ]
                        },
                    }
                ]
            },
            {
                "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}],
                "usage": {
                    "prompt_tokens": 1000,
                    "completion_tokens": 120,
                    "total_tokens": 1120,
                    "prompt_tokens_details": {"cached_tokens": 800},
                    "completion_tokens_details": {"reasoning_tokens": 45},
                },
            },
        ]
    )

    transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            headers={"content-type": "text/event-stream; charset=utf-8"},
            stream=_FragmentedBytesStream(sse_raw, chunk_size=5),
        )
    )
    telemetry_log: list[TurnTelemetry] = []
    driver = ModelRuntimeDriver(
        [
            EndpointConfig(
                id="qwen-primary",
                provider="qwen",
                base_url="https://api.example.com/v1",
                api_key="test-key",
                model="qwen4-35b-a3b",
            )
        ],
        transport=transport,
        telemetry_sink=telemetry_log.append,
    )

    try:
        events = [
            ev
            async for ev in driver.stream_turn(
                CanonicalTurnRequest(
                    system_prompt=STATIC_SYSTEM_PROMPT,
                    tools=(READ_FILE_TOOL,),
                    messages=(CanonicalMessage(role=CanonicalRole.USER, content="Read src/main.ts"),),
                    config=AdapterExecutionConfig(trace_id="trace-frag-1", phase=ExecutionPhase.CODING),
                )
            )
        ]
    finally:
        await driver.aclose()

    thinking = "".join(e.delta for e in events if isinstance(e, ThinkingDeltaEvent))
    text = "".join(e.delta for e in events if isinstance(e, TextDeltaEvent))
    completed = [e.tool_call for e in events if isinstance(e, ToolCallCompleteEvent)]
    done = next(e for e in events if isinstance(e, DoneEvent))

    assert thinking == "Native step 1. Inline Tiếng Việt 🚀"
    assert text == "Xin chào Việt Nam! 🎯 "
    assert len(completed) == 1
    assert completed[0].arguments == {"path": "src/main.ts", "startLine": 12}
    assert completed[0].repaired is True
    assert done.assistant_message.reasoning_content == thinking
    assert len(telemetry_log) == 1
    assert telemetry_log[0].trace_id == "trace-frag-1"
    assert telemetry_log[0].cache_hit_ratio == 0.8
    assert telemetry_log[0].reasoning_tokens == 45
    assert telemetry_log[0].tool_parse_repaired is True


@pytest.mark.asyncio
async def test_parse_sse_one_byte_utf8_and_crlf() -> None:
    raw = 'event: message\r\ndata: {"hello":"thế giới 🌍"}\r\n\r\ndata: [DONE]\r\n\r\n'.encode()

    async def _one_byte() -> AsyncIterator[bytes]:
        for i in range(len(raw)):
            yield raw[i : i + 1]

    frames = [frame async for frame in parse_sse_bytes_stream(_one_byte())]
    assert len(frames) == 2
    assert frames[0].event == "message"
    assert json.loads(frames[0].data) == {"hello": "thế giới 🌍"}
    assert frames[1].data == "[DONE]"


@pytest.mark.parametrize(
    ("case_id", "tool_name", "raw_args", "expected_args"),
    [
        (
            "1_markdown_fences",
            "edit_file",
            '```json\n{"path": "src/a.ts", "line": 5, "content": "const x = 1;"}\n```',
            {"path": "src/a.ts", "line": 5, "content": "const x = 1;"},
        ),
        (
            "2_trailing_commas",
            "edit_file",
            '{"path": "src/b.ts", "line": 10, "content": "ok", "tags": ["fix", "core",],}',
            {"path": "src/b.ts", "line": 10, "content": "ok", "tags": ["fix", "core"]},
        ),
        (
            "3_unclosed_quote_and_braces",
            "edit_file",
            '{"path": "src/c.ts", "line": 3, "content": "hello", "tags": ["alpha", "beta',
            {"path": "src/c.ts", "line": 3, "content": "hello", "tags": ["alpha", "beta"]},
        ),
        (
            "4_single_quotes_and_apostrophe",
            "edit_file",
            "{'path': 'src/d.ts', 'line': 7, 'content': \"don't break apostrophes\"}",
            {"path": "src/d.ts", "line": 7, "content": "don't break apostrophes"},
        ),
        (
            "5_unquoted_keys",
            "read_file",
            '{path: "src/e.ts", startLine: 1, endLine: 40}',
            {"path": "src/e.ts", "startLine": 1, "endLine": 40},
        ),
        (
            "6_python_literals_and_comments",
            "run_tests",
            '{\n // comment\n "target": "tests/unit",\n /* block */\n "verbose": True,\n "retries": 2\n}',
            {"target": "tests/unit", "verbose": True, "retries": 2},
        ),
        (
            "7_raw_newlines_and_tabs_in_string",
            "edit_file",
            '{"path": "src/f.ts", "line": 2, "content": "def hi():\n\treturn 42"}',
            {"path": "src/f.ts", "line": 2, "content": "def hi():\n\treturn 42"},
        ),
        (
            "8_schema_type_coercion",
            "run_tests",
            '{"target": 12345, "verbose": "true", "retries": "3", "filterTags": "[10, 20]"}',
            {"target": "12345", "verbose": True, "retries": 3, "filterTags": [10, 20]},
        ),
    ],
)
def test_self_healing_json_edge_cases(
    case_id: str,
    tool_name: str,
    raw_args: str,
    expected_args: dict[str, Any],
) -> None:
    res = repair_and_validate_tool_call(
        call_id=case_id,
        name=tool_name,
        raw_arguments=raw_args,
        tool_definitions=(EDIT_FILE_TOOL, READ_FILE_TOOL, RUN_TESTS_TOOL),
    )
    assert res.ok is True
    assert res.tool_call is not None
    assert res.tool_call.repaired is True
    assert res.tool_call.arguments == expected_args


def test_self_healing_qwen_xml_cases_9_and_10() -> None:
    tools = (EDIT_FILE_TOOL, READ_FILE_TOOL, RUN_TESTS_TOOL)

    xml_case_9 = (
        'Checking file.\n<tool_call>\n```json\n'
        '{"name": "read_file", "arguments": {"path": "src/x.ts", "startLine": "8",}}\n'
        '```\n</tool_call>'
    )
    cleaned_9, calls_9 = extract_qwen_xml_tool_calls(xml_case_9)
    assert cleaned_9 == "Checking file."
    assert len(calls_9) == 1
    out_9 = repair_and_validate_tool_call(
        call_id="c9",
        name=calls_9[0].name,
        raw_arguments=calls_9[0].raw_arguments,
        tool_definitions=tools,
        initial_repair_steps=calls_9[0].repair_steps,
    )
    assert out_9.ok and out_9.tool_call is not None
    assert out_9.tool_call.arguments == {"path": "src/x.ts", "startLine": 8}

    _, calls_10 = extract_qwen_xml_tool_calls(
        "<tool_call>\n<function=edit_file>\n<parameter=path>src/xml.ts</parameter>\n"
        "<parameter=line>42</parameter>\n<parameter=dryRun>true</parameter>\n"
        "<parameter=content>\nexport const x = 42;\n</parameter>\n</function>\n</tool_call>"
    )
    assert len(calls_10) == 1
    out_10 = repair_and_validate_tool_call(
        call_id="c10",
        name=calls_10[0].name,
        raw_arguments=calls_10[0].raw_arguments,
        tool_definitions=tools,
        initial_repair_steps=calls_10[0].repair_steps,
    )
    assert out_10.ok and out_10.tool_call is not None
    assert out_10.tool_call.arguments == {
        "path": "src/xml.ts",
        "line": 42,
        "dryRun": True,
        "content": "export const x = 42;",
    }


def test_unrecoverable_tool_call_emits_structured_diagnostics() -> None:
    res = repair_and_validate_tool_call(
        call_id="bad_1",
        name="edit_file",
        raw_arguments='{"path": "", "line": "abc", "unknownField": true}',
        tool_definitions=(EDIT_FILE_TOOL,),
    )
    assert res.ok is False
    assert res.error is not None and res.tool_message is not None
    assert res.tool_message.role == CanonicalRole.TOOL
    assert res.tool_message.is_error is True
    codes = {d.code for d in res.error.diagnostics}
    assert {"REQUIRED_PROPERTY", "TYPE_MISMATCH", "LENGTH_ERROR", "ADDITIONAL_PROPERTY"}.issubset(codes)


def test_prefix_byte_for_byte_determinism_across_5_turns() -> None:
    endpoint = EndpointConfig(
        id="gemini-primary",
        provider="gemini",
        base_url=GEMINI_OPENAI_BASE_URL,
        api_key="test-key",
        model=GEMINI_DEFAULT_MODEL,
    )
    history: list[CanonicalMessage] = [CanonicalMessage(role=CanonicalRole.USER, content="Refactor parser.")]
    hashes: list[str] = []
    prefixes: list[str] = []

    for turn in range(1, 6):
        scrambled_edit = (
            CanonicalToolDefinition(
                name="edit_file",
                description=EDIT_FILE_TOOL.description,
                parameters={
                    "properties": {
                        "tags": {"items": {"type": "string"}, "type": "array", "description": "Optional tags"},
                        "dryRun": {"default": False, "description": "Preview without writing", "type": "boolean"},
                        "content": {"description": "Replacement text", "type": "string"},
                        "line": {"description": "1-indexed line number", "minimum": 1, "type": "integer"},
                        "path": {"description": "Relative file path", "minLength": 1, "type": "string"},
                    },
                    "additionalProperties": False,
                    "required": ["path", "line", "content"],
                    "type": "object",
                },
            )
            if turn % 2 == 0
            else EDIT_FILE_TOOL
        )
        tools = (
            (RUN_TESTS_TOOL, scrambled_edit, READ_FILE_TOOL)
            if turn % 2 == 0
            else (READ_FILE_TOOL, RUN_TESTS_TOOL, scrambled_edit)
        )
        trace_id = f"volatile-trace-{turn}"
        translated = translate_to_openai_request(
            CanonicalTurnRequest(
                system_prompt=STATIC_SYSTEM_PROMPT,
                tools=tools,
                messages=tuple(history),
                config=AdapterExecutionConfig(trace_id=trace_id, phase=ExecutionPhase.CODING),
            ),
            endpoint,
        )
        assert trace_id not in translated.serialized_prefix
        hashes.append(translated.prefix_hash)
        prefixes.append(translated.serialized_prefix)

        history.extend(
            [
                CanonicalMessage(
                    role=CanonicalRole.ASSISTANT,
                    tool_calls=(
                        CanonicalToolCall(
                            id=f"c_{turn}",
                            name="read_file",
                            arguments={"path": f"src/m{turn}.py", "startLine": turn},
                        ),
                    ),
                ),
                CanonicalMessage(
                    role=CanonicalRole.TOOL,
                    tool_call_id=f"c_{turn}",
                    tool_name="read_file",
                    content=f"# module {turn}",
                ),
            ]
        )

    assert len(set(hashes)) == 1
    assert len(set(prefixes)) == 1


def test_reasoning_content_retention_and_cleanup() -> None:
    endpoint = EndpointConfig(
        id="qwen-primary",
        provider="qwen",
        base_url="https://dashscope.example.com/v1",
        api_key="test-key",
        model="qwen4-35b-a3b",
    )
    active_turn_1 = [
        CanonicalMessage(role=CanonicalRole.USER, content="Fix auth bug"),
        CanonicalMessage(
            role=CanonicalRole.ASSISTANT,
            reasoning_content="Turn 1 Step 1 CoT",
            tool_calls=(CanonicalToolCall(id="c1", name="read_file", arguments={"path": "auth.py"}),),
        ),
        CanonicalMessage(role=CanonicalRole.TOOL, tool_call_id="c1", tool_name="read_file", content="ok=False"),
        CanonicalMessage(
            role=CanonicalRole.ASSISTANT,
            reasoning_content="Turn 1 Step 2 CoT",
            tool_calls=(
                CanonicalToolCall(
                    id="c2",
                    name="edit_file",
                    arguments={"path": "auth.py", "line": 1, "content": "ok=True"},
                ),
            ),
        ),
        CanonicalMessage(role=CanonicalRole.TOOL, tool_call_id="c2", tool_name="edit_file", content="updated"),
    ]

    active_payload = translate_to_openai_request(
        CanonicalTurnRequest(system_prompt=STATIC_SYSTEM_PROMPT, messages=tuple(active_turn_1)),
        endpoint,
    ).payload
    active_assistants = [m for m in active_payload["messages"] if m["role"] == "assistant"]
    assert [m.get("reasoning_content") for m in active_assistants] == ["Turn 1 Step 1 CoT", "Turn 1 Step 2 CoT"]

    committed = commit_turn_history(
        [*active_turn_1, CanonicalMessage(role=CanonicalRole.ASSISTANT, content="Done.", reasoning_content="Final CoT")]
    )
    assert all(m.reasoning_content is None for m in committed)

    raw_two_turns = [
        *active_turn_1,
        CanonicalMessage(role=CanonicalRole.ASSISTANT, content="Done.", reasoning_content="Turn 1 Final CoT"),
        CanonicalMessage(role=CanonicalRole.USER, content="Run tests"),
        CanonicalMessage(
            role=CanonicalRole.ASSISTANT,
            reasoning_content="Turn 2 Active CoT",
            tool_calls=(CanonicalToolCall(id="c3", name="run_tests", arguments={"target": "tests"}),),
        ),
        CanonicalMessage(role=CanonicalRole.TOOL, tool_call_id="c3", tool_name="run_tests", content="passed"),
    ]
    retained = apply_reasoning_retention_policy(raw_two_turns)
    t2_payload = translate_to_openai_request(
        CanonicalTurnRequest(system_prompt=STATIC_SYSTEM_PROMPT, messages=tuple(retained)),
        endpoint,
    ).payload
    t2_assistants = [m for m in t2_payload["messages"] if m["role"] == "assistant"]
    assert [m.get("reasoning_content") for m in t2_assistants] == [None, None, None, "Turn 2 Active CoT"]


def test_gemini_config_cordis_patch_and_clean_openai_payload(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    for var in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "GEMINI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    settings = PlatformSettings(
        _env_file=None,
        LLM_PROVIDER="gemini",
        GEMINI_API_KEY=SecretStr("AIza-fake-test-key"),
    )
    assert settings.get_llm_api_key() == "AIza-fake-test-key"
    assert settings.get_llm_base_url() == GEMINI_OPENAI_BASE_URL
    assert settings.get_llm_model() == GEMINI_DEFAULT_MODEL

    endpoints = settings.build_runtime_endpoints()
    assert len(endpoints) == 1
    ep = endpoints[0]
    assert isinstance(ep, EndpointConfig)
    assert ep.provider == "gemini"

    bundle = translate_to_openai_request(
        CanonicalTurnRequest(
            system_prompt=STATIC_SYSTEM_PROMPT,
            messages=(CanonicalMessage(role=CanonicalRole.USER, content="Plan architecture"),),
            config=AdapterExecutionConfig(
                phase=ExecutionPhase.PLANNING,
                reasoning_effort_override=RuntimeReasoningEffort.XHIGH,
            ),
        ),
        ep,
    )
    assert bundle.payload["reasoning_effort"] == "high"
    assert "chat_template_kwargs" not in bundle.payload
    assert "top_k" not in bundle.payload
    assert "repetition_penalty" not in bundle.payload

    # Cordis patch for vendor/deepseek-harness also omits Qwen-specific compat.thinkingFormat on Gemini
    req = AgentExecutionRequest(
        execution_id="wf-gem:1",
        idempotency_key="c" * 64,
        project_id="proj-g",
        workflow_id="wf-g",
        phase=PhaseId.DISCOVERY,
        task_type="DISCOVER_PRODUCT",
        agent_id=AgentId.PRODUCT,
        definition_revision="r1",
        prompt_bundle_revision="b1",
        llm_profile=settings.build_llm_profile(),
        workspace=WorkspaceSpec(workspace_id="w1", root_path=str(tmp_path / "r"), staging_path=str(tmp_path / "s")),
    )
    entries = build_cordis_patch_entries(req, PromptAssembler().assemble(req), settings=settings)
    pi_ai = next(e for e in entries if e["id"] == "llm-pi-ai")
    profile = pi_ai["config"]["providers"][settings.deepseek_cordis_provider]
    assert profile["baseURL"] == GEMINI_OPENAI_BASE_URL
    assert "compat" not in profile

    planning = resolve_phase_routing(AdapterExecutionConfig(phase=ExecutionPhase.PLANNING))
    file_read = resolve_phase_routing(AdapterExecutionConfig(phase=ExecutionPhase.FILE_READ))
    assert (
        planning.sampling.temperature,
        planning.sampling.top_p,
        planning.sampling.top_k,
        planning.sampling.repetition_penalty,
    ) == (1.0, 0.95, 20, 1.0)
    assert (
        file_read.thinking_enabled,
        file_read.sampling.temperature,
        file_read.sampling.top_p,
        file_read.sampling.top_k,
    ) == (False, 0.7, 0.80, 20)


def test_context_budget_compaction_and_tool_loop_guard() -> None:
    budget = ContextBudgetManager(
        ContextBudgetConfig(
            soft_token_threshold=1500,
            preserve_recent_turns=2,
            min_compactable_chars=400,
            compacted_head_chars=100,
            compacted_tail_chars=100,
        )
    )
    huge_log = "START_BANNER\n" + ("INFO test line\n" * 400) + "EXIT_CODE=1"
    recent_log = "RECENT_HEADER\n" + ("DEBUG recent\n" * 50) + "RECENT_END"
    msgs = (
        CanonicalMessage(role=CanonicalRole.USER, content="Turn 1"),
        CanonicalMessage(role=CanonicalRole.TOOL, tool_call_id="t1", tool_name="run_tests", content=huge_log),
        CanonicalMessage(role=CanonicalRole.ASSISTANT, content="Checking"),
        CanonicalMessage(role=CanonicalRole.USER, content="Turn 2"),
        CanonicalMessage(role=CanonicalRole.ASSISTANT, content="Retry"),
        CanonicalMessage(role=CanonicalRole.USER, content="Turn 3"),
        CanonicalMessage(role=CanonicalRole.TOOL, tool_call_id="t2", tool_name="run_tests", content=recent_log),
    )
    compacted = budget.apply_budget(STATIC_SYSTEM_PROMPT, (RUN_TESTS_TOOL,), msgs)
    assert compacted.threshold_exceeded is True
    assert compacted.compacted_count == 1
    assert compacted.messages[1].metadata is not None and compacted.messages[1].metadata.compacted is True
    assert "START_BANNER" in compacted.messages[1].content and "EXIT_CODE=1" in compacted.messages[1].content
    assert compacted.messages[6].content == recent_log

    guard = ToolLoopGuard(LoopGuardConfig(max_identical_consecutive=3))
    loop_msgs = (
        CanonicalMessage(role=CanonicalRole.USER, content="Fix bug"),
        CanonicalMessage(
            role=CanonicalRole.ASSISTANT,
            tool_calls=(CanonicalToolCall(id="1", name="read_file", arguments={"path": "a.py", "startLine": 1}),),
        ),
        CanonicalMessage(role=CanonicalRole.TOOL, tool_call_id="1", tool_name="read_file", content="x"),
        CanonicalMessage(
            role=CanonicalRole.ASSISTANT,
            tool_calls=(CanonicalToolCall(id="2", name="read_file", arguments={"startLine": 1, "path": "a.py"}),),
        ),
        CanonicalMessage(role=CanonicalRole.TOOL, tool_call_id="2", tool_name="read_file", content="x"),
        CanonicalMessage(
            role=CanonicalRole.ASSISTANT,
            tool_calls=(CanonicalToolCall(id="3", name="read_file", arguments={"path": "a.py", "startLine": 1}),),
        ),
        CanonicalMessage(role=CanonicalRole.TOOL, tool_call_id="3", tool_name="read_file", content="x"),
    )
    res = guard.evaluate(loop_msgs)
    assert res.triggered is True
    assert res.consecutive_count == 3
    assert res.messages[-1].role == CanonicalRole.SYSTEM
    assert "LOOP GUARD INTERVENTION" in res.messages[-1].content


@pytest.mark.asyncio
async def test_retry_backoff_and_secondary_failover() -> None:
    calls: list[str] = []
    delays: list[float] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        host = str(request.url.host)
        calls.append(host)
        if host == "primary.local":
            if len(calls) == 1:
                return httpx.Response(429, headers={"retry-after": "0"}, text="rate limited")
            return httpx.Response(503, text="overloaded")
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_FragmentedBytesStream(
                _sse_bytes(
                    [
                        {"choices": [{"index": 0, "delta": {"content": "Recovered on Gemini!"}}]},
                        {
                            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                            "usage": {"prompt_tokens": 100, "completion_tokens": 8, "total_tokens": 108},
                        },
                    ]
                ),
                chunk_size=16,
            ),
        )

    async def _fake_sleep(secs: float) -> None:
        delays.append(secs)

    driver = ModelRuntimeDriver(
        [
            EndpointConfig(
                id="qwen-primary",
                provider="qwen",
                base_url="https://primary.local/v1",
                api_key="k1",
                model="qwen4-35b-a3b",
            ),
            EndpointConfig(
                id="gemini-secondary",
                provider="gemini",
                base_url="https://secondary.local/v1",
                api_key="k2",
                model="gemini-2.5-flash",
            ),
        ],
        retry_policy=RetryPolicyConfig(max_retries=2, base_delay_ms=100, max_delay_ms=1000, jitter_ratio=0.25),
        transport=httpx.MockTransport(_handler),
        sleep_fn=_fake_sleep,
        random_fn=lambda: 0.5,
    )

    try:
        events = [
            ev
            async for ev in driver.stream_turn(
                CanonicalTurnRequest(
                    system_prompt=STATIC_SYSTEM_PROMPT,
                    messages=(CanonicalMessage(role=CanonicalRole.USER, content="Hello"),),
                    config=AdapterExecutionConfig(phase=ExecutionPhase.LINT),
                )
            )
        ]
    finally:
        await driver.aclose()

    done = next(e for e in events if isinstance(e, DoneEvent))
    assert calls == ["primary.local", "primary.local", "primary.local", "secondary.local"]
    assert delays == [0.1, 0.2]
    assert done.assistant_message.content == "Recovered on Gemini!"
    assert done.telemetry.provider == "gemini-secondary"
    assert done.telemetry.fallback_used is True
    assert done.telemetry.retry_count == 2


@pytest.mark.asyncio
async def test_direct_llm_harness_adapter_end_to_end(tmp_path: Path) -> None:
    turn_counter = 0

    def _handler(_request: httpx.Request) -> httpx.Response:
        nonlocal turn_counter
        turn_counter += 1
        if turn_counter == 1:
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_FragmentedBytesStream(
                    _sse_bytes(
                        [
                            {
                                "choices": [
                                    {
                                        "index": 0,
                                        "delta": {
                                            "tool_calls": [
                                                {
                                                    "index": 0,
                                                    "id": "call_write_1",
                                                    "type": "function",
                                                    "function": {
                                                        "name": "write_artifact",
                                                        "arguments": json.dumps(
                                                            {
                                                                "path": "product-brief.md",
                                                                "content": "# MVP Product Brief\nTodo REST API.",
                                                            }
                                                        ),
                                                    },
                                                }
                                            ]
                                        },
                                    }
                                ]
                            },
                            {
                                "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}],
                                "usage": {"prompt_tokens": 500, "completion_tokens": 40, "total_tokens": 540},
                            },
                        ]
                    ),
                    chunk_size=12,
                ),
            )
        summary = json.dumps({"status": "SUCCEEDED", "notes": "Wrote product-brief.md via Gemini."})
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_FragmentedBytesStream(
                _sse_bytes(
                    [
                        {"choices": [{"index": 0, "delta": {"content": f"Done!\n```json\n{summary}\n```"}}]},
                        {
                            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                            "usage": {"prompt_tokens": 600, "completion_tokens": 30, "total_tokens": 630},
                        },
                    ]
                ),
                chunk_size=12,
            ),
        )

    driver = ModelRuntimeDriver(
        [
            EndpointConfig(
                id="gemini-primary",
                provider="gemini",
                base_url=GEMINI_OPENAI_BASE_URL,
                api_key="test-gemini-key",
                model="gemini-2.5-flash",
            )
        ],
        transport=httpx.MockTransport(_handler),
    )
    adapter = DirectLLMHarnessAdapter(driver=driver)

    req = AgentExecutionRequest(
        execution_id="wf-direct:phase01:product:1",
        idempotency_key="b" * 64,
        project_id="proj-direct",
        workflow_id="wf-direct",
        phase=PhaseId.DISCOVERY,
        task_type="DISCOVER_PRODUCT",
        agent_id=AgentId.PRODUCT,
        definition_revision="rev-1",
        prompt_bundle_revision="bundle-1",
        task_directive="Create product-brief.md",
        llm_profile=LLMProfile(provider="gemini", base_url=GEMINI_OPENAI_BASE_URL, model="gemini-2.5-flash"),
        budget=ExecutionBudget(max_tool_calls=5, timeout_seconds=30),
        workspace=WorkspaceSpec(
            workspace_id="ws-direct",
            root_path=str(tmp_path / "repo"),
            staging_path=str(tmp_path / "staging"),
            access_mode=WorkspaceAccessMode.NONE,
        ),
        expected_outputs=[
            ExpectedOutput(artifact_type="product-brief.md", schema_id="aidlc.product-brief", required=True)
        ],
    )

    heartbeats: list[HeartbeatProgress] = []

    async def _on_hb(progress: HeartbeatProgress) -> None:
        heartbeats.append(progress)

    try:
        result = await adapter.execute(req, _on_hb, asyncio.Event())
    finally:
        await driver.aclose()

    assert result.status == ExecutionStatus.SUCCEEDED
    assert result.harness_metadata.harness_name == "aidlc-direct-llm"
    assert len(result.produced_artifacts) == 1
    assert result.produced_artifacts[0].artifact_type == "product-brief.md"
    assert result.usage.tool_calls == 1
    assert result.usage.prompt_tokens == 1100
    assert len(heartbeats) == 2
