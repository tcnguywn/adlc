"""Canonical Intermediate Representation (Canonical IR) for the unified AI-DLC LLM runtime.

Isolates agent adapters from provider-specific OpenAI/Gemini/Qwen/DeepSeek quirks.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class CanonicalModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CanonicalRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ExecutionPhase(StrEnum):
    PLANNING = "planning"
    CODING = "coding"
    REVIEW = "review"
    TESTING = "testing"
    FILE_READ = "file_read"
    LINT = "lint"


class RuntimeReasoningEffort(StrEnum):
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"


class FinishReason(StrEnum):
    STOP = "stop"
    TOOL_CALLS = "tool_calls"
    LENGTH = "length"
    CONTENT_FILTER = "content_filter"
    ERROR = "error"
    CANCELLED = "cancelled"


class CanonicalToolDefinition(CanonicalModel):
    name: str = Field(min_length=1)
    description: str = ""
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})


class CanonicalToolCall(CanonicalModel):
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    raw_arguments: str = ""
    repaired: bool = False
    repair_steps: tuple[str, ...] = ()
    extra_content: dict[str, Any] | None = None


class SchemaValidationIssue(CanonicalModel):
    path: str
    code: Literal[
        "INVALID_JSON",
        "TYPE_MISMATCH",
        "REQUIRED_PROPERTY",
        "ENUM_MISMATCH",
        "ADDITIONAL_PROPERTY",
        "RANGE_ERROR",
        "LENGTH_ERROR",
        "UNKNOWN_TOOL",
    ]
    expected: str
    actual: str
    message: str


class CanonicalToolError(CanonicalModel):
    tool_call_id: str
    tool_name: str
    raw_arguments: str
    diagnostics: tuple[SchemaValidationIssue, ...]
    message: str


class CanonicalMessageMetadata(CanonicalModel):
    compacted: bool = False
    original_char_length: int | None = None
    original_token_estimate: int | None = None
    loop_guard_hint: bool = False


class CanonicalMessage(CanonicalModel):
    role: CanonicalRole
    content: str = ""
    reasoning_content: str | None = None
    tool_calls: tuple[CanonicalToolCall, ...] = ()
    tool_call_id: str | None = None
    tool_name: str | None = None
    is_error: bool = False
    metadata: CanonicalMessageMetadata | None = None


class SamplingParameters(CanonicalModel):
    temperature: float
    top_p: float
    top_k: int | None = None
    repetition_penalty: float | None = None
    max_tokens: int | None = None


class ContextBudgetConfig(CanonicalModel):
    soft_token_threshold: int = Field(default=65_536, ge=256)
    max_context_tokens: int = Field(default=1_000_000, ge=4_096)
    preserve_recent_turns: int = Field(default=4, ge=0)
    min_compactable_chars: int = Field(default=1_200, ge=100)
    compacted_head_chars: int = Field(default=600, ge=32)
    compacted_tail_chars: int = Field(default=600, ge=32)


class LoopGuardConfig(CanonicalModel):
    max_identical_consecutive: int = Field(default=3, ge=2)
    injection_role: Literal["system", "user"] = "system"


class RetryPolicyConfig(CanonicalModel):
    max_retries: int = Field(default=3, ge=0)
    base_delay_ms: int = Field(default=300, ge=0)
    max_delay_ms: int = Field(default=8_000, ge=0)
    jitter_ratio: float = Field(default=0.3, ge=0.0, le=1.0)
    retryable_status_codes: tuple[int, ...] = (429, 502, 503, 504)


class EndpointConfig(CanonicalModel):
    """OpenAI-compatible provider endpoint configuration (Gemini, Qwen4, DeepSeek, etc.)."""

    id: str
    provider: str = "gemini"
    base_url: str
    api_key: str
    model: str
    headers: dict[str, str] = Field(default_factory=dict)
    supports_reasoning_effort: bool | None = None
    supports_enable_thinking: bool | None = None
    supports_extended_sampling: bool | None = None
    supports_stream_usage: bool = True

    def effective_capabilities(self) -> tuple[bool, bool, bool]:
        """Return `(supports_reasoning_effort, supports_enable_thinking, supports_extended_sampling)`."""
        prov = self.provider.strip().lower()
        if prov in {"gemini", "google", "google-gemini"}:
            default_effort, default_thinking_kw, default_ext = True, False, False
        elif prov in {"qwen", "qwen4", "qwen-openai", "dashscope"}:
            default_effort, default_thinking_kw, default_ext = True, True, True
        elif prov in {"deepseek", "deepseek-official"}:
            default_effort, default_thinking_kw, default_ext = False, False, False
        else:
            default_effort, default_thinking_kw, default_ext = True, False, False

        return (
            default_effort if self.supports_reasoning_effort is None else self.supports_reasoning_effort,
            default_thinking_kw if self.supports_enable_thinking is None else self.supports_enable_thinking,
            default_ext if self.supports_extended_sampling is None else self.supports_extended_sampling,
        )


class AdapterExecutionConfig(CanonicalModel):
    trace_id: str | None = None
    phase: ExecutionPhase = ExecutionPhase.CODING
    reasoning_effort_override: RuntimeReasoningEffort | None = None
    enable_thinking_override: bool | None = None
    max_tokens: int | None = None
    stop_sequences: tuple[str, ...] = ()
    tool_choice: Literal["auto", "none", "required"] | str | None = None
    context_budget: ContextBudgetConfig | None = None
    loop_guard_enabled: bool = True


class CanonicalTurnRequest(CanonicalModel):
    system_prompt: str
    messages: tuple[CanonicalMessage, ...]
    tools: tuple[CanonicalToolDefinition, ...] = ()
    config: AdapterExecutionConfig = Field(default_factory=AdapterExecutionConfig)


class CanonicalUsage(CanonicalModel):
    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0


class TurnTelemetry(CanonicalModel):
    trace_id: str
    provider: str
    model: str
    phase: ExecutionPhase
    reasoning_effort: RuntimeReasoningEffort
    thinking_enabled: bool
    ttft_ms: int | None
    total_latency_ms: int
    tokens_per_sec: float
    prompt_tokens: int
    cached_tokens: int
    cache_hit_ratio: float
    reasoning_tokens: int
    completion_tokens: int
    tool_parse_repaired: bool
    tool_errors_count: int = 0
    compacted_messages_count: int = 0
    fallback_used: bool = False
    retry_count: int = 0
    loop_guard_triggered: bool = False


class AdapterErrorPayload(CanonicalModel):
    code: Literal[
        "NETWORK_ERROR",
        "TIMEOUT",
        "RATE_LIMITED",
        "UPSTREAM_5XX",
        "INVALID_RESPONSE",
        "AUTHENTICATION_ERROR",
        "ABORTED",
        "ALL_PROVIDERS_FAILED",
    ]
    message: str
    status_code: int | None = None
    provider: str | None = None
    retryable: bool = False
    cause: str | None = None


class AdapterRuntimeError(RuntimeError):
    def __init__(self, payload: AdapterErrorPayload) -> None:
        super().__init__(payload.message)
        self.payload = payload


# --- Discriminated Stream Events ---


class ThinkingDeltaEvent(CanonicalModel):
    type: Literal["thinking_delta"] = "thinking_delta"
    delta: str
    index: int = 0


class TextDeltaEvent(CanonicalModel):
    type: Literal["text_delta"] = "text_delta"
    delta: str
    index: int = 0


class ToolCallDeltaEvent(CanonicalModel):
    type: Literal["tool_call_delta"] = "tool_call_delta"
    index: int
    id: str | None = None
    name: str | None = None
    arguments_delta: str = ""


class ToolCallCompleteEvent(CanonicalModel):
    type: Literal["tool_call_complete"] = "tool_call_complete"
    tool_call: CanonicalToolCall


class ToolErrorEvent(CanonicalModel):
    type: Literal["tool_error"] = "tool_error"
    error: CanonicalToolError
    tool_message: CanonicalMessage


class UsageEvent(CanonicalModel):
    type: Literal["usage"] = "usage"
    usage: CanonicalUsage


class DoneEvent(CanonicalModel):
    type: Literal["done"] = "done"
    finish_reason: FinishReason
    assistant_message: CanonicalMessage
    tool_errors: tuple[CanonicalToolError, ...] = ()
    telemetry: TurnTelemetry
    prefix_hash: str = ""


class ErrorEvent(CanonicalModel):
    type: Literal["error"] = "error"
    error: AdapterErrorPayload
    telemetry: TurnTelemetry | None = None


CanonicalStreamEvent = Annotated[
    ThinkingDeltaEvent
    | TextDeltaEvent
    | ToolCallDeltaEvent
    | ToolCallCompleteEvent
    | ToolErrorEvent
    | UsageEvent
    | DoneEvent
    | ErrorEvent,
    Field(discriminator="type"),
]

TelemetrySink = Callable[[TurnTelemetry], Awaitable[None] | None]
