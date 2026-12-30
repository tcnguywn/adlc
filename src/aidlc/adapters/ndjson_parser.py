"""Parser for `dsh --profile headless --json` newline-delimited run events."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from aidlc.contracts import ExecutionStatus, ReasonCode, UsageMetrics

_JSON_FENCE_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)


@dataclass
class ParsedHeadlessStream:
    """Normalized state accumulated from a `dsh --profile headless --json` stdout stream."""

    session_id: str | None = None
    final_text: str = ""
    turn_end_reason: dict[str, Any] | None = None
    error_messages: list[str] = field(default_factory=list)
    tool_calls: int = 0
    prompt_tokens: int = 0
    cached_prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    malformed_lines: int = 0
    events_count: int = 0
    text_chunks: list[str] = field(default_factory=list)

    def ingest_line(self, line: str) -> dict[str, Any] | None:
        stripped = line.strip()
        if not stripped:
            return None
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError:
            self.malformed_lines += 1
            return None

        if not isinstance(event, dict):
            self.malformed_lines += 1
            return None

        self.events_count += 1
        event_type = event.get("type")

        if event_type == "session":
            sid = event.get("sessionId")
            if isinstance(sid, str) and sid:
                self.session_id = sid
        elif event_type == "tool_call":
            self.tool_calls += 1
        elif event_type == "text":
            txt = event.get("text")
            if isinstance(txt, str) and txt:
                self.text_chunks.append(txt)
        elif event_type == "status":
            phase = event.get("phase")
            if phase == "step_end" and isinstance(event.get("usage"), dict):
                self._add_usage(event["usage"])
            elif phase == "turn_end" and isinstance(event.get("reason"), dict):
                self.turn_end_reason = event["reason"]
        elif event_type == "final":
            sid = event.get("sessionId")
            if isinstance(sid, str) and sid:
                self.session_id = sid
            txt = event.get("text")
            if isinstance(txt, str):
                self.final_text = txt
            reason = event.get("reason")
            if isinstance(reason, dict):
                self.turn_end_reason = reason
        elif event_type == "error":
            msg = event.get("message")
            if isinstance(msg, str) and msg:
                self.error_messages.append(msg)

        return event

    def _add_usage(self, usage: dict[str, Any]) -> None:
        self.prompt_tokens += _safe_nonneg_int(usage.get("inputTokens"))
        self.completion_tokens += _safe_nonneg_int(usage.get("outputTokens"))
        self.cached_prompt_tokens += _safe_nonneg_int(usage.get("cacheReadTokens"))
        self.reasoning_tokens += _safe_nonneg_int(usage.get("reasoningTokens"))

    def effective_text(self) -> str:
        if self.final_text:
            return self.final_text
        return "\n".join(self.text_chunks)

    def to_usage_metrics(self, duration_ms: int) -> UsageMetrics:
        return UsageMetrics(
            prompt_tokens=self.prompt_tokens,
            cached_prompt_tokens=self.cached_prompt_tokens,
            completion_tokens=self.completion_tokens,
            tool_calls=self.tool_calls,
            duration_ms=max(0, duration_ms),
        )


def _safe_nonneg_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int) and value >= 0:
        return value
    return 0


def extract_execution_summary(text: str) -> dict[str, Any] | None:
    """Extract the last fenced ```json``` ExecutionSummary block from the agent's final reply."""
    matches = _JSON_FENCE_RE.findall(text)
    for raw in reversed(matches):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and "status" in parsed:
            return parsed

    stripped = text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, dict) and "status" in parsed:
                return parsed
        except json.JSONDecodeError:
            pass
    return None


def classify_error_reason(message: str, exit_code: int | None = None) -> ReasonCode:
    """Map raw DeepSeek API or `dsh` error messages onto canonical AI-DLC ReasonCodes."""
    lower = message.lower()
    if "429" in lower or "rate limit" in lower or "too many requests" in lower:
        return ReasonCode.DEEPSEEK_RATE_LIMITED
    if "timeout" in lower or "timed out" in lower or "etimedout" in lower:
        return ReasonCode.DEEPSEEK_TIMEOUT
    if "context" in lower and ("overflow" in lower or "budget" in lower or "too long" in lower):
        return ReasonCode.CONTEXT_BUDGET_EXCEEDED
    if exit_code == 130:
        return ReasonCode.CANCELLED
    return ReasonCode.HARNESS_EXECUTION_FAILED


def parse_summary_status(raw_status: Any) -> ExecutionStatus | None:
    if not isinstance(raw_status, str):
        return None
    try:
        return ExecutionStatus(raw_status.upper())
    except ValueError:
        return None
