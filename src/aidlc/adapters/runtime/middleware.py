"""Prefix-safe runtime middleware: Context Budget Compaction & Tool Loop Guard."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from aidlc.adapters.runtime.canonical import (
    CanonicalMessage,
    CanonicalMessageMetadata,
    CanonicalRole,
    CanonicalToolCall,
    CanonicalToolDefinition,
    CanonicalUsage,
    ContextBudgetConfig,
    LoopGuardConfig,
)
from aidlc.adapters.runtime.translator import canonical_dumps


@dataclass(frozen=True)
class LoopDetectionResult:
    triggered: bool
    consecutive_count: int
    messages: tuple[CanonicalMessage, ...]
    tool_name: str | None = None
    normalized_signature: str | None = None


def normalize_tool_call_signature(tool_call: CanonicalToolCall) -> str:
    return f"{tool_call.name}::{canonical_dumps(tool_call.arguments)}"


class ToolLoopGuard:
    """Detects consecutive identical normalized tool calls and injects a tail corrective hint."""

    def __init__(self, config: LoopGuardConfig | None = None) -> None:
        self._config = config or LoopGuardConfig()

    def evaluate(
        self,
        messages: tuple[CanonicalMessage, ...] | list[CanonicalMessage],
    ) -> LoopDetectionResult:
        msg_tuple = tuple(messages)
        threshold = self._config.max_identical_consecutive
        if threshold <= 1 or not msg_tuple:
            return LoopDetectionResult(triggered=False, consecutive_count=0, messages=msg_tuple)

        recent: list[tuple[str, str]] = []
        for msg in reversed(msg_tuple):
            if msg.role == CanonicalRole.USER or (msg.metadata and msg.metadata.loop_guard_hint):
                break
            if msg.role == CanonicalRole.ASSISTANT and msg.tool_calls:
                for tc in reversed(msg.tool_calls):
                    recent.append((tc.name, normalize_tool_call_signature(tc)))
        recent.reverse()

        if len(recent) < threshold:
            return LoopDetectionResult(triggered=False, consecutive_count=len(recent), messages=msg_tuple)

        latest_name, latest_sig = recent[-1]
        consecutive = 1
        for i in range(len(recent) - 2, -1, -1):
            if recent[i][1] == latest_sig:
                consecutive += 1
            else:
                break

        if consecutive < threshold:
            return LoopDetectionResult(
                triggered=False,
                consecutive_count=consecutive,
                messages=msg_tuple,
                tool_name=latest_name,
                normalized_signature=latest_sig,
            )

        role = CanonicalRole.SYSTEM if self._config.injection_role == "system" else CanonicalRole.USER
        hint = CanonicalMessage(
            role=role,
            content=(
                f'[LOOP GUARD INTERVENTION] You have invoked tool "{latest_name}" with identical arguments '
                f"{consecutive} times consecutively without progress. STOP repeating this exact call. "
                "Analyze previous tool output and adopt a different strategy."
            ),
            metadata=CanonicalMessageMetadata(loop_guard_hint=True),
        )
        return LoopDetectionResult(
            triggered=True,
            consecutive_count=consecutive,
            messages=(*msg_tuple, hint),
            tool_name=latest_name,
            normalized_signature=latest_sig,
        )


@dataclass(frozen=True)
class ContextCompactionResult:
    messages: tuple[CanonicalMessage, ...]
    compacted_count: int
    estimated_prompt_tokens_before: int
    estimated_prompt_tokens_after: int
    threshold_exceeded: bool


def estimate_text_tokens(text: str) -> int:
    return math.ceil(len(text) / 3.5) if text else 0


def estimate_message_tokens(msg: CanonicalMessage) -> int:
    chars = len(msg.content) + 16
    if msg.reasoning_content:
        chars += len(msg.reasoning_content)
    if msg.tool_name:
        chars += len(msg.tool_name)
    if msg.tool_call_id:
        chars += len(msg.tool_call_id)
    for tc in msg.tool_calls:
        chars += len(tc.name) + len(tc.id) + len(json.dumps(tc.arguments, ensure_ascii=False)) + 24
    return math.ceil(chars / 3.5)


def estimate_request_prompt_tokens(
    system_prompt: str,
    tools: tuple[CanonicalToolDefinition, ...],
    messages: tuple[CanonicalMessage, ...] | list[CanonicalMessage],
) -> int:
    total = estimate_text_tokens(system_prompt) + 32
    if tools:
        total += estimate_text_tokens(json.dumps([t.model_dump() for t in tools], ensure_ascii=False))
    for msg in messages:
        total += estimate_message_tokens(msg)
    return total


def compact_tool_result_content(
    content: str,
    tool_name: str | None,
    head_chars: int,
    tail_chars: int,
) -> str:
    if len(content) <= head_chars + tail_chars + 128:
        return content
    line_count = content.count("\n") + 1
    head = content[:head_chars].rstrip()
    tail = content[-tail_chars:].lstrip()
    omitted = len(content) - len(head) - len(tail)
    return (
        f"[COMPACTED TOOL OUTPUT: {tool_name or 'tool'} | original={len(content)} chars, "
        f"{line_count} lines | omitted={omitted} chars]\n"
        f"--- HEAD ---\n{head}\n"
        f"... [{omitted} characters omitted to stay within context budget] ...\n"
        f"--- TAIL ---\n{tail}"
    )


def _find_protected_tail_start(messages: tuple[CanonicalMessage, ...], preserve_recent_turns: int) -> int:
    if preserve_recent_turns <= 0:
        return len(messages)
    users_seen = 0
    assistants_seen = 0
    for i in range(len(messages) - 1, -1, -1):
        role = messages[i].role
        if role == CanonicalRole.USER:
            users_seen += 1
            if users_seen >= preserve_recent_turns:
                return i
        elif role == CanonicalRole.ASSISTANT:
            assistants_seen += 1
            if users_seen == 0 and assistants_seen >= preserve_recent_turns:
                return i
    return 0


class ContextBudgetManager:
    """Tracks prompt & cached token usage and compacts older verbose tool outputs above 64K."""

    def __init__(self, config: ContextBudgetConfig | None = None) -> None:
        self._config = config or ContextBudgetConfig()
        self.last_prompt_tokens = 0
        self.last_cached_tokens = 0
        self.cumulative_prompt_tokens = 0
        self.cumulative_cached_tokens = 0

    def record_usage(self, usage: CanonicalUsage) -> None:
        self.last_prompt_tokens = usage.prompt_tokens
        self.last_cached_tokens = usage.cached_tokens
        self.cumulative_prompt_tokens += usage.prompt_tokens
        self.cumulative_cached_tokens += usage.cached_tokens

    @property
    def cumulative_cache_hit_ratio(self) -> float:
        if self.cumulative_prompt_tokens <= 0:
            return 0.0
        return round(self.cumulative_cached_tokens / self.cumulative_prompt_tokens, 4)

    def apply_budget(
        self,
        system_prompt: str,
        tools: tuple[CanonicalToolDefinition, ...],
        messages: tuple[CanonicalMessage, ...],
        override: ContextBudgetConfig | None = None,
    ) -> ContextCompactionResult:
        cfg = override or self._config
        estimated_before = estimate_request_prompt_tokens(system_prompt, tools, messages)
        effective_tokens = max(estimated_before, self.last_prompt_tokens)

        if effective_tokens <= cfg.soft_token_threshold:
            return ContextCompactionResult(
                messages=messages,
                compacted_count=0,
                estimated_prompt_tokens_before=estimated_before,
                estimated_prompt_tokens_after=estimated_before,
                threshold_exceeded=False,
            )

        protected_start = _find_protected_tail_start(messages, cfg.preserve_recent_turns)
        compacted_count = 0
        running_tokens = estimated_before
        updated: list[CanonicalMessage] = []

        for idx, msg in enumerate(messages):
            already_compacted = bool(msg.metadata and msg.metadata.compacted)
            if (
                idx >= protected_start
                or msg.role != CanonicalRole.TOOL
                or already_compacted
                or len(msg.content) < cfg.min_compactable_chars
                or running_tokens <= cfg.soft_token_threshold * 0.85
            ):
                updated.append(msg)
                continue

            compacted_text = compact_tool_result_content(
                msg.content,
                msg.tool_name,
                cfg.compacted_head_chars,
                cfg.compacted_tail_chars,
            )
            if compacted_text == msg.content:
                updated.append(msg)
                continue

            saved = estimate_text_tokens(msg.content) - estimate_text_tokens(compacted_text)
            running_tokens = max(0, running_tokens - saved)
            compacted_count += 1
            meta = CanonicalMessageMetadata(
                compacted=True,
                original_char_length=len(msg.content),
                original_token_estimate=estimate_text_tokens(msg.content),
                loop_guard_hint=bool(msg.metadata and msg.metadata.loop_guard_hint),
            )
            updated.append(msg.model_copy(update={"content": compacted_text, "metadata": meta}))

        updated_tuple = tuple(updated)
        estimated_after = estimate_request_prompt_tokens(system_prompt, tools, updated_tuple)
        return ContextCompactionResult(
            messages=updated_tuple,
            compacted_count=compacted_count,
            estimated_prompt_tokens_before=estimated_before,
            estimated_prompt_tokens_after=estimated_after,
            threshold_exceeded=True,
        )
