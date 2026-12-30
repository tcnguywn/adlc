"""Bidirectional OpenAI-compatible protocol translator, prefix determinism, reasoning lifecycle & multiplexer."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from aidlc.adapters.runtime.canonical import (
    AdapterExecutionConfig,
    CanonicalMessage,
    CanonicalRole,
    CanonicalStreamEvent,
    CanonicalToolCall,
    CanonicalToolDefinition,
    CanonicalToolError,
    CanonicalTurnRequest,
    CanonicalUsage,
    EndpointConfig,
    ExecutionPhase,
    FinishReason,
    RuntimeReasoningEffort,
    SamplingParameters,
    SchemaValidationIssue,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolCallCompleteEvent,
    ToolCallDeltaEvent,
    ToolErrorEvent,
    UsageEvent,
)
from aidlc.adapters.runtime.repair import (
    build_tool_error_message,
    parse_qwen_xml_tool_body,
    repair_and_validate_tool_call,
)

# ---------------------------------------------------------------------------
# 1. Deterministic Prefix Serialization
# ---------------------------------------------------------------------------


def sort_json_value(value: Any) -> Any:
    if isinstance(value, list):
        return [sort_json_value(item) for item in value]
    if isinstance(value, dict):
        return {k: sort_json_value(value[k]) for k in sorted(value) if value[k] is not None}
    return value


def canonical_dumps(value: Any) -> str:
    return json.dumps(sort_json_value(value), separators=(",", ":"), ensure_ascii=False)


def canonicalize_tools(
    tools: tuple[CanonicalToolDefinition, ...] | list[CanonicalToolDefinition],
) -> list[dict[str, Any]]:
    ordered = sorted(tools, key=lambda t: t.name)
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": sort_json_value(tool.parameters),
            },
        }
        for tool in ordered
    ]


# ---------------------------------------------------------------------------
# 2. Dynamic Effort & Sampling Preset Router
# ---------------------------------------------------------------------------

QWEN4_THINKING_ON = SamplingParameters(temperature=1.0, top_p=0.95, top_k=20, repetition_penalty=1.0)
QWEN4_THINKING_OFF = SamplingParameters(temperature=0.7, top_p=0.80, top_k=20)

_PHASE_DEFAULTS: dict[ExecutionPhase, tuple[RuntimeReasoningEffort, bool]] = {
    ExecutionPhase.PLANNING: (RuntimeReasoningEffort.HIGH, True),
    ExecutionPhase.CODING: (RuntimeReasoningEffort.MEDIUM, True),
    ExecutionPhase.REVIEW: (RuntimeReasoningEffort.MEDIUM, True),
    ExecutionPhase.TESTING: (RuntimeReasoningEffort.MEDIUM, True),
    ExecutionPhase.FILE_READ: (RuntimeReasoningEffort.LOW, False),
    ExecutionPhase.LINT: (RuntimeReasoningEffort.LOW, False),
}


@dataclass(frozen=True)
class ResolvedPhaseRouting:
    phase: ExecutionPhase
    reasoning_effort: RuntimeReasoningEffort
    thinking_enabled: bool
    sampling: SamplingParameters


def resolve_phase_routing(config: AdapterExecutionConfig) -> ResolvedPhaseRouting:
    default_effort, default_thinking = _PHASE_DEFAULTS[config.phase]
    effort = config.reasoning_effort_override or default_effort
    thinking = default_thinking if config.enable_thinking_override is None else config.enable_thinking_override

    if config.reasoning_effort_override == RuntimeReasoningEffort.NONE:
        thinking = False
    elif config.enable_thinking_override is False and config.reasoning_effort_override is None:
        effort = RuntimeReasoningEffort.LOW
    elif (
        config.enable_thinking_override is True
        and config.reasoning_effort_override is None
        and effort == RuntimeReasoningEffort.NONE
    ):
        effort = RuntimeReasoningEffort.MEDIUM

    preset = QWEN4_THINKING_ON if thinking else QWEN4_THINKING_OFF
    sampling = preset.model_copy(update={"max_tokens": config.max_tokens}) if config.max_tokens is not None else preset
    return ResolvedPhaseRouting(
        phase=config.phase,
        reasoning_effort=effort,
        thinking_enabled=thinking,
        sampling=sampling,
    )


# ---------------------------------------------------------------------------
# 3. Turn-Level Reasoning Retention Policy
# ---------------------------------------------------------------------------


def find_active_turn_start_index(messages: tuple[CanonicalMessage, ...] | list[CanonicalMessage]) -> int:
    """Return index of the latest active multi-step tool-use turn, or `len(messages)` if committed."""
    last_user_idx = -1
    for i in range(len(messages) - 1, -1, -1):
        if messages[i].role == CanonicalRole.USER:
            last_user_idx = i
            break

    scan_start = last_user_idx + 1 if last_user_idx >= 0 else 0
    for i in range(scan_start, len(messages)):
        msg = messages[i]
        if msg.role == CanonicalRole.ASSISTANT and not msg.tool_calls:
            return len(messages)

    return last_user_idx if last_user_idx >= 0 else 0


def apply_reasoning_retention_policy(
    messages: tuple[CanonicalMessage, ...] | list[CanonicalMessage],
) -> list[CanonicalMessage]:
    """Keep `reasoning_content` inside active tool-use turns; strip from committed history."""
    active_start = find_active_turn_start_index(messages)
    result: list[CanonicalMessage] = []
    for idx, msg in enumerate(messages):
        if msg.role != CanonicalRole.ASSISTANT or msg.reasoning_content is None:
            result.append(msg)
            continue
        if idx >= active_start and bool(msg.tool_calls):
            result.append(msg)
        else:
            result.append(msg.model_copy(update={"reasoning_content": None}))
    return result


def commit_turn_history(
    messages: tuple[CanonicalMessage, ...] | list[CanonicalMessage],
) -> list[CanonicalMessage]:
    """Strip historical `reasoning_content` after a turn produces a final user-facing response."""
    return apply_reasoning_retention_policy(messages)


# ---------------------------------------------------------------------------
# 4. Canonical IR -> OpenAI-Compatible Request Translation (Gemini / Qwen4 / DeepSeek)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TranslatedRequestBundle:
    payload: dict[str, Any]
    serialized_body: str
    serialized_prefix: str
    prefix_hash: str
    routing: ResolvedPhaseRouting


def _map_reasoning_effort_for_provider(provider: str, effort: RuntimeReasoningEffort) -> str:
    prov = provider.strip().lower()
    if prov in {"gemini", "google", "google-gemini"} and effort == RuntimeReasoningEffort.XHIGH:
        return "high"
    return effort.value


def translate_to_openai_request(
    request: CanonicalTurnRequest,
    endpoint: EndpointConfig,
) -> TranslatedRequestBundle:
    routing = resolve_phase_routing(request.config)
    retained = apply_reasoning_retention_policy(request.messages)
    supports_effort, supports_enable_thinking, supports_ext_sampling = endpoint.effective_capabilities()
    is_gemini = endpoint.provider.strip().lower() in {"gemini", "google", "google-gemini"}

    openai_messages: list[dict[str, Any]] = [
        {"role": "system", "content": request.system_prompt},
    ]

    for msg in retained:
        if msg.role == CanonicalRole.SYSTEM:
            openai_messages.append({"role": "system", "content": msg.content})
        elif msg.role == CanonicalRole.USER:
            openai_messages.append({"role": "user", "content": msg.content})
        elif msg.role == CanonicalRole.ASSISTANT:
            serialized_calls: list[dict[str, Any]] = []
            for tc in msg.tool_calls:
                call_obj: dict[str, Any] = {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": canonical_dumps(tc.arguments)},
                }
                if tc.extra_content is not None:
                    call_obj["extra_content"] = tc.extra_content
                serialized_calls.append(call_obj)
            entry: dict[str, Any] = {
                "role": "assistant",
                "content": None if (msg.content == "" and serialized_calls) else msg.content,
            }
            if msg.reasoning_content and not is_gemini:
                entry["reasoning_content"] = msg.reasoning_content
            if serialized_calls:
                entry["tool_calls"] = serialized_calls
            openai_messages.append(entry)
        elif msg.role == CanonicalRole.TOOL:
            tool_entry: dict[str, Any] = {
                "role": "tool",
                "tool_call_id": msg.tool_call_id or "",
                "content": msg.content,
            }
            if msg.tool_name:
                tool_entry["name"] = msg.tool_name
            openai_messages.append(tool_entry)

    canonical_tools = canonicalize_tools(request.tools)

    payload: dict[str, Any] = {
        "model": endpoint.model,
        "messages": openai_messages,
        "stream": True,
        "temperature": routing.sampling.temperature,
        "top_p": routing.sampling.top_p,
    }
    if endpoint.supports_stream_usage:
        payload["stream_options"] = {"include_usage": True}

    if canonical_tools:
        payload["tools"] = canonical_tools
        if request.config.tool_choice is not None:
            tc_spec = request.config.tool_choice
            if tc_spec in {"auto", "none", "required"}:
                payload["tool_choice"] = tc_spec
            else:
                payload["tool_choice"] = {"type": "function", "function": {"name": tc_spec}}

    if supports_ext_sampling:
        if routing.sampling.top_k is not None:
            payload["top_k"] = routing.sampling.top_k
        if routing.sampling.repetition_penalty is not None:
            payload["repetition_penalty"] = routing.sampling.repetition_penalty

    if routing.sampling.max_tokens is not None:
        payload["max_tokens"] = routing.sampling.max_tokens
    if request.config.stop_sequences:
        payload["stop"] = list(request.config.stop_sequences)

    if supports_effort:
        if routing.thinking_enabled:
            payload["reasoning_effort"] = _map_reasoning_effort_for_provider(
                endpoint.provider, routing.reasoning_effort
            )
        elif is_gemini:
            payload["reasoning_effort"] = "none"

    if supports_enable_thinking:
        payload["chat_template_kwargs"] = {"enable_thinking": routing.thinking_enabled}

    serialized_prefix = json.dumps(
        {"system": openai_messages[0], "tools": canonical_tools},
        separators=(",", ":"),
        ensure_ascii=False,
    )
    prefix_hash = hashlib.sha256(serialized_prefix.encode("utf-8")).hexdigest()

    return TranslatedRequestBundle(
        payload=payload,
        serialized_body=json.dumps(payload, ensure_ascii=False),
        serialized_prefix=serialized_prefix,
        prefix_hash=prefix_hash,
        routing=routing,
    )


# ---------------------------------------------------------------------------
# 5. Streaming Tag Splitter & Multiplexer
# ---------------------------------------------------------------------------

_OPEN_THINK = "<think>"
_CLOSE_THINK = "</think>"
_OPEN_TOOL = "<tool_call>"
_CLOSE_TOOL = "</tool_call>"


def _partial_tag_holdback(text: str, tags: tuple[str, ...]) -> int:
    lower = text.lower()
    max_hold = 0
    for tag in tags:
        limit = min(len(tag) - 1, len(lower))
        for length in range(limit, 0, -1):
            if lower.endswith(tag[:length]):
                max_hold = max(max_hold, length)
                break
    return max_hold


class _StreamingTagSplitter:
    """Separates inline `<think>...</think>` and `<tool_call>...</tool_call>` across split chunks."""

    def __init__(self) -> None:
        self._mode = "text"
        self._buffer = ""
        self._tool_buffer = ""

    def push(self, chunk: str) -> list[tuple[str, str]]:
        if not chunk:
            return []
        self._buffer += chunk
        segments: list[tuple[str, str]] = []

        while self._buffer:
            lower = self._buffer.lower()
            if self._mode == "text":
                think_idx = lower.find(_OPEN_THINK)
                tool_idx = lower.find(_OPEN_TOOL)

                match_idx = -1
                match_tag = ""
                next_mode = "text"
                if think_idx != -1 and (tool_idx == -1 or think_idx < tool_idx):
                    match_idx, match_tag, next_mode = think_idx, _OPEN_THINK, "thinking"
                elif tool_idx != -1:
                    match_idx, match_tag, next_mode = tool_idx, _OPEN_TOOL, "tool_call"

                if match_idx != -1:
                    if match_idx > 0:
                        segments.append(("text", self._buffer[:match_idx]))
                    self._buffer = self._buffer[match_idx + len(match_tag) :]
                    self._mode = next_mode
                    if next_mode == "tool_call":
                        self._tool_buffer = ""
                    continue

                hold = _partial_tag_holdback(self._buffer, (_OPEN_THINK, _OPEN_TOOL))
                safe = len(self._buffer) - hold
                if safe > 0:
                    segments.append(("text", self._buffer[:safe]))
                    self._buffer = self._buffer[safe:]
                break

            if self._mode == "thinking":
                close_idx = lower.find(_CLOSE_THINK)
                if close_idx != -1:
                    if close_idx > 0:
                        segments.append(("thinking", self._buffer[:close_idx]))
                    self._buffer = self._buffer[close_idx + len(_CLOSE_THINK) :]
                    self._mode = "text"
                    continue
                hold = _partial_tag_holdback(self._buffer, (_CLOSE_THINK,))
                safe = len(self._buffer) - hold
                if safe > 0:
                    segments.append(("thinking", self._buffer[:safe]))
                    self._buffer = self._buffer[safe:]
                break

            close_idx = lower.find(_CLOSE_TOOL)
            if close_idx != -1:
                self._tool_buffer += self._buffer[:close_idx]
                segments.append(("xml_tool_call", self._tool_buffer))
                self._tool_buffer = ""
                self._buffer = self._buffer[close_idx + len(_CLOSE_TOOL) :]
                self._mode = "text"
                continue
            hold = _partial_tag_holdback(self._buffer, (_CLOSE_TOOL,))
            safe = len(self._buffer) - hold
            if safe > 0:
                self._tool_buffer += self._buffer[safe:]
                self._buffer = self._buffer[safe:]
            break

        return segments

    def flush(self) -> list[tuple[str, str]]:
        segments: list[tuple[str, str]] = []
        if self._mode == "text" and self._buffer:
            segments.append(("text", self._buffer))
        elif self._mode == "thinking" and self._buffer:
            segments.append(("thinking", self._buffer))
        elif self._mode == "tool_call":
            combined = self._tool_buffer + self._buffer
            if combined.strip():
                segments.append(("xml_tool_call", combined))
        self._buffer = ""
        self._tool_buffer = ""
        self._mode = "text"
        return segments


@dataclass
class _PendingToolCall:
    index: int
    id: str
    name: str
    arguments_chunks: list[str] = field(default_factory=list)
    extra_content: dict[str, Any] | None = None


@dataclass(frozen=True)
class MultiplexerFinalState:
    finish_reason: FinishReason
    assistant_message: CanonicalMessage
    tool_calls: tuple[CanonicalToolCall, ...]
    tool_errors: tuple[CanonicalToolError, ...]
    tool_error_messages: tuple[CanonicalMessage, ...]
    usage: CanonicalUsage
    any_tool_repaired: bool
    events: tuple[CanonicalStreamEvent, ...]


def _normalize_finish_reason(raw: str | None, has_tools: bool) -> FinishReason:
    if has_tools:
        return FinishReason.TOOL_CALLS
    mapping = {
        "stop": FinishReason.STOP,
        "tool_calls": FinishReason.TOOL_CALLS,
        "function_call": FinishReason.TOOL_CALLS,
        "length": FinishReason.LENGTH,
        "content_filter": FinishReason.CONTENT_FILTER,
    }
    return mapping.get(raw or "", FinishReason.STOP)


class StreamMultiplexer:
    """Multiplexes OpenAI/Gemini/Qwen SSE chunks into strict CanonicalStreamEvents."""

    def __init__(self, tool_definitions: tuple[CanonicalToolDefinition, ...]) -> None:
        self._tool_defs = tool_definitions
        self._splitter = _StreamingTagSplitter()
        self._pending_calls: dict[int, _PendingToolCall] = {}
        self._id_to_slot: dict[str, int] = {}
        self._xml_tool_bodies: list[str] = []
        self._reasoning_parts: list[str] = []
        self._text_parts: list[str] = []
        self._raw_finish_reason: str | None = None
        self._usage = CanonicalUsage()
        self._synthetic_counter = 0

    def ingest_chunk(self, chunk: dict[str, Any]) -> list[CanonicalStreamEvent]:
        events: list[CanonicalStreamEvent] = []

        usage_raw = chunk.get("usage")
        if isinstance(usage_raw, dict):
            prompt_details = usage_raw.get("prompt_tokens_details")
            comp_details = usage_raw.get("completion_tokens_details")
            prompt_tokens = int(usage_raw.get("prompt_tokens") or self._usage.prompt_tokens)
            raw_cached = (
                prompt_details.get("cached_tokens")
                if isinstance(prompt_details, dict) and prompt_details.get("cached_tokens") is not None
                else usage_raw.get("cached_tokens")
            )
            cached_tokens = int(raw_cached) if raw_cached is not None else self._usage.cached_tokens
            completion_tokens = int(usage_raw.get("completion_tokens") or self._usage.completion_tokens)
            raw_reasoning = (
                comp_details.get("reasoning_tokens")
                if isinstance(comp_details, dict) and comp_details.get("reasoning_tokens") is not None
                else None
            )
            reasoning_tokens = int(raw_reasoning) if raw_reasoning is not None else self._usage.reasoning_tokens
            total_tokens = int(usage_raw.get("total_tokens") or (prompt_tokens + completion_tokens))
            self._usage = CanonicalUsage(
                prompt_tokens=prompt_tokens,
                cached_tokens=cached_tokens,
                completion_tokens=completion_tokens,
                reasoning_tokens=reasoning_tokens,
                total_tokens=total_tokens,
            )
            events.append(UsageEvent(usage=self._usage))

        choices = chunk.get("choices")
        if not isinstance(choices, list) or not choices:
            return events

        choice = choices[0]
        if not isinstance(choice, dict):
            return events

        choice_idx = int(choice.get("index") or 0)
        if choice.get("finish_reason"):
            self._raw_finish_reason = str(choice["finish_reason"])

        delta = choice.get("delta")
        if not isinstance(delta, dict):
            return events

        native_reasoning = delta.get("reasoning_content") or delta.get("reasoning")
        if isinstance(native_reasoning, str) and native_reasoning:
            self._reasoning_parts.append(native_reasoning)
            events.append(ThinkingDeltaEvent(delta=native_reasoning, index=choice_idx))

        content = delta.get("content")
        if isinstance(content, str) and content:
            for kind, value in self._splitter.push(content):
                if kind == "thinking":
                    self._reasoning_parts.append(value)
                    events.append(ThinkingDeltaEvent(delta=value, index=choice_idx))
                elif kind == "text":
                    self._text_parts.append(value)
                    events.append(TextDeltaEvent(delta=value, index=choice_idx))
                elif kind == "xml_tool_call":
                    self._xml_tool_bodies.append(value)

        tool_calls_delta = delta.get("tool_calls")
        if isinstance(tool_calls_delta, list):
            for tc in tool_calls_delta:
                if not isinstance(tc, dict):
                    continue
                raw_index = tc.get("index")
                explicit_idx = int(raw_index) if raw_index is not None else None
                raw_fn = tc.get("function")
                fn: dict[str, Any] = raw_fn if isinstance(raw_fn, dict) else {}
                tc_id = tc.get("id") if isinstance(tc.get("id"), str) and tc.get("id") else None
                raw_name = fn.get("name")
                tc_name = raw_name if isinstance(raw_name, str) else None
                raw_arg_delta = fn.get("arguments")
                arg_delta = raw_arg_delta if isinstance(raw_arg_delta, str) else ""
                raw_extra = tc.get("extra_content")
                extra_content = raw_extra if isinstance(raw_extra, dict) else None

                # Resolve target slot safely: Gemini's OpenAI-compatible SSE often omits `index`
                # or reuses `index: 0` across parallel tool calls while assigning distinct `id`s.
                acc: _PendingToolCall | None = None
                slot_idx: int
                if tc_id is not None and tc_id in self._id_to_slot:
                    slot_idx = self._id_to_slot[tc_id]
                    acc = self._pending_calls[slot_idx]
                elif (
                    explicit_idx is not None
                    and explicit_idx in self._pending_calls
                    and (tc_id is None or tc_id == self._pending_calls[explicit_idx].id)
                ):
                    slot_idx = explicit_idx
                    acc = self._pending_calls[slot_idx]
                elif explicit_idx is None and tc_id is None and self._pending_calls:
                    slot_idx = max(self._pending_calls)
                    acc = self._pending_calls[slot_idx]
                else:
                    if explicit_idx is not None and explicit_idx not in self._pending_calls:
                        slot_idx = explicit_idx
                    else:
                        slot_idx = (max(self._pending_calls) + 1) if self._pending_calls else 0
                    self._synthetic_counter += 1
                    resolved_id = tc_id or f"call_{slot_idx}_{self._synthetic_counter}"
                    acc = _PendingToolCall(
                        index=slot_idx,
                        id=resolved_id,
                        name=tc_name or "",
                        extra_content=extra_content,
                    )
                    self._pending_calls[slot_idx] = acc
                    self._id_to_slot[resolved_id] = slot_idx
                    if arg_delta:
                        acc.arguments_chunks.append(arg_delta)
                    events.append(
                        ToolCallDeltaEvent(
                            index=slot_idx,
                            id=tc_id,
                            name=tc_name,
                            arguments_delta=arg_delta,
                        )
                    )
                    continue

                if tc_id and tc_id != acc.id:
                    acc.id = tc_id
                    self._id_to_slot[tc_id] = slot_idx
                if tc_name:
                    acc.name += tc_name
                if extra_content is not None:
                    acc.extra_content = extra_content
                if arg_delta:
                    acc.arguments_chunks.append(arg_delta)

                events.append(
                    ToolCallDeltaEvent(
                        index=slot_idx,
                        id=tc_id,
                        name=tc_name,
                        arguments_delta=arg_delta,
                    )
                )

        return events

    def finalize(self) -> MultiplexerFinalState:
        events: list[CanonicalStreamEvent] = []
        for kind, value in self._splitter.flush():
            if kind == "thinking":
                self._reasoning_parts.append(value)
                events.append(ThinkingDeltaEvent(delta=value, index=0))
            elif kind == "text":
                self._text_parts.append(value)
                events.append(TextDeltaEvent(delta=value, index=0))
            elif kind == "xml_tool_call":
                self._xml_tool_bodies.append(value)

        tool_calls: list[CanonicalToolCall] = []
        tool_errors: list[CanonicalToolError] = []
        tool_error_messages: list[CanonicalMessage] = []
        any_repaired = False

        for acc in sorted(self._pending_calls.values(), key=lambda c: c.index):
            raw_args = "".join(acc.arguments_chunks)
            outcome = repair_and_validate_tool_call(
                call_id=acc.id,
                name=acc.name,
                raw_arguments=raw_args,
                tool_definitions=self._tool_defs,
                extra_content=acc.extra_content,
            )
            if outcome.ok and outcome.tool_call is not None:
                any_repaired = any_repaired or outcome.tool_call.repaired
                tool_calls.append(outcome.tool_call)
                events.append(ToolCallCompleteEvent(tool_call=outcome.tool_call))
            elif outcome.error is not None and outcome.tool_message is not None:
                tool_errors.append(outcome.error)
                tool_error_messages.append(outcome.tool_message)
                events.append(ToolErrorEvent(error=outcome.error, tool_message=outcome.tool_message))

        for xml_body in self._xml_tool_bodies:
            self._synthetic_counter += 1
            call_id = f"xml_call_{self._synthetic_counter}"
            parsed_xml = parse_qwen_xml_tool_body(xml_body)
            if parsed_xml is None:
                issue = SchemaValidationIssue(
                    path="$",
                    code="INVALID_JSON",
                    expected="valid <tool_call> JSON or <function=name> XML block",
                    actual=xml_body[:200],
                    message="Failed to parse Qwen <tool_call> XML block.",
                )
                err = CanonicalToolError(
                    tool_call_id=call_id,
                    tool_name="unknown",
                    raw_arguments=xml_body,
                    diagnostics=(issue,),
                    message=issue.message,
                )
                tool_msg = build_tool_error_message(err)
                tool_errors.append(err)
                tool_error_messages.append(tool_msg)
                events.append(ToolErrorEvent(error=err, tool_message=tool_msg))
                continue

            outcome = repair_and_validate_tool_call(
                call_id=call_id,
                name=parsed_xml.name,
                raw_arguments=parsed_xml.raw_arguments,
                tool_definitions=self._tool_defs,
                initial_repair_steps=parsed_xml.repair_steps,
            )
            if outcome.ok and outcome.tool_call is not None:
                any_repaired = True
                tool_calls.append(outcome.tool_call)
                events.append(ToolCallCompleteEvent(tool_call=outcome.tool_call))
            elif outcome.error is not None and outcome.tool_message is not None:
                tool_errors.append(outcome.error)
                tool_error_messages.append(outcome.tool_message)
                events.append(ToolErrorEvent(error=outcome.error, tool_message=outcome.tool_message))

        reasoning_text = "".join(self._reasoning_parts)
        assistant_text = "".join(self._text_parts)
        usage = self._usage
        if usage.reasoning_tokens == 0 and reasoning_text:
            usage = usage.model_copy(update={"reasoning_tokens": (len(reasoning_text) + 3) // 4})

        has_tools = bool(tool_calls or tool_errors)
        finish_reason = _normalize_finish_reason(self._raw_finish_reason, has_tools)
        assistant_msg = CanonicalMessage(
            role=CanonicalRole.ASSISTANT,
            content=assistant_text,
            reasoning_content=reasoning_text if (has_tools and reasoning_text) else None,
            tool_calls=tuple(tool_calls),
        )

        return MultiplexerFinalState(
            finish_reason=finish_reason,
            assistant_message=assistant_msg,
            tool_calls=tuple(tool_calls),
            tool_errors=tuple(tool_errors),
            tool_error_messages=tuple(tool_error_messages),
            usage=usage,
            any_tool_repaired=any_repaired,
            events=tuple(events),
        )
