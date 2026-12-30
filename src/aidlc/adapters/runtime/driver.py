"""Unified Model-Harness Runtime Driver & Telemetry Wrapper (Gemini, Qwen4, DeepSeek, OpenAI-compat)."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx

from aidlc.adapters.runtime.canonical import (
    AdapterErrorPayload,
    AdapterRuntimeError,
    CanonicalMessage,
    CanonicalStreamEvent,
    CanonicalTurnRequest,
    CanonicalUsage,
    ContextBudgetConfig,
    DoneEvent,
    EndpointConfig,
    ErrorEvent,
    LoopGuardConfig,
    RetryPolicyConfig,
    TelemetrySink,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolCallDeltaEvent,
    TurnTelemetry,
)
from aidlc.adapters.runtime.middleware import ContextBudgetManager, ToolLoopGuard
from aidlc.adapters.runtime.translator import (
    StreamMultiplexer,
    TranslatedRequestBundle,
    commit_turn_history,
    resolve_phase_routing,
    translate_to_openai_request,
)
from aidlc.adapters.runtime.transport import RandomFn, ResilientStreamClient, SleepFn

logger = logging.getLogger(__name__)


def _default_telemetry_sink(telemetry: TurnTelemetry) -> None:
    logger.info("llm_turn_telemetry %s", telemetry.model_dump_json())


def _parse_sse_json(
    raw_data: str,
    provider_id: str,
) -> tuple[str, dict[str, Any] | AdapterErrorPayload | None]:
    trimmed = raw_data.strip()
    if trimmed == "[DONE]":
        return "done", None
    try:
        parsed = json.loads(trimmed)
    except json.JSONDecodeError as exc:
        return (
            "error",
            AdapterErrorPayload(
                code="INVALID_RESPONSE",
                provider=provider_id,
                retryable=False,
                message=f"Malformed SSE JSON chunk from '{provider_id}': {exc}",
                cause=trimmed[:200],
            ),
        )
    if isinstance(parsed, dict) and parsed.get("error") is not None:
        err_obj = parsed["error"]
        msg = err_obj.get("message", str(err_obj)) if isinstance(err_obj, dict) else str(err_obj)
        return (
            "error",
            AdapterErrorPayload(
                code="UPSTREAM_5XX",
                provider=provider_id,
                retryable=True,
                message=f"Upstream stream error from '{provider_id}': {msg}",
            ),
        )
    if not isinstance(parsed, dict):
        return (
            "error",
            AdapterErrorPayload(
                code="INVALID_RESPONSE",
                provider=provider_id,
                retryable=False,
                message=f"Unexpected non-object SSE payload from '{provider_id}'",
            ),
        )
    return "chunk", parsed


class ModelRuntimeDriver:
    """Hexagonal runtime driver decoupling AI-DLC from Gemini / Qwen4 / DeepSeek endpoints."""

    def __init__(
        self,
        endpoints: list[EndpointConfig] | tuple[EndpointConfig, ...],
        *,
        retry_policy: RetryPolicyConfig | None = None,
        context_budget: ContextBudgetConfig | None = None,
        loop_guard: LoopGuardConfig | None = None,
        telemetry_sink: TelemetrySink | None = None,
        client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        connect_timeout_s: float = 4.0,
        read_timeout_s: float = 90.0,
        force_ipv4: bool = True,
        sleep_fn: SleepFn | None = None,
        random_fn: RandomFn | None = None,
        clock_ms: Callable[[], float] | None = None,
    ) -> None:
        self._stream_client = ResilientStreamClient(
            endpoints,
            retry_policy=retry_policy,
            client=client,
            transport=transport,
            connect_timeout_s=connect_timeout_s,
            read_timeout_s=read_timeout_s,
            force_ipv4=force_ipv4,
            sleep_fn=sleep_fn,
            random_fn=random_fn,
        )
        self._budget = ContextBudgetManager(context_budget)
        self._loop_guard = ToolLoopGuard(loop_guard)
        self._telemetry_sink: TelemetrySink = telemetry_sink or _default_telemetry_sink
        self._clock_ms = clock_ms or (lambda: time.perf_counter() * 1000.0)

    @property
    def budget_manager(self) -> ContextBudgetManager:
        return self._budget

    @staticmethod
    def commit_turn_history(
        messages: tuple[CanonicalMessage, ...] | list[CanonicalMessage],
    ) -> list[CanonicalMessage]:
        return commit_turn_history(messages)

    async def _emit_telemetry(self, telemetry: TurnTelemetry) -> None:
        try:
            result = self._telemetry_sink(telemetry)
            if inspect.isawaitable(result):
                await result
        except Exception:
            logger.debug("Telemetry sink error suppressed", exc_info=True)

    async def stream_turn(
        self,
        request: CanonicalTurnRequest,
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[CanonicalStreamEvent]:
        trace_id = request.config.trace_id or str(uuid.uuid4())
        started_ms = self._clock_ms()
        routing = resolve_phase_routing(request.config)

        loop_res = (
            self._loop_guard.evaluate(request.messages)
            if request.config.loop_guard_enabled
            else None
        )
        msgs_after_loop = loop_res.messages if loop_res is not None else request.messages
        loop_triggered = bool(loop_res and loop_res.triggered)

        budget_res = self._budget.apply_budget(
            request.system_prompt,
            request.tools,
            msgs_after_loop,
            request.config.context_budget,
        )
        prepared_req = request.model_copy(update={"messages": budget_res.messages})

        active_translation: TranslatedRequestBundle | None = None

        def _build_body(ep: EndpointConfig) -> str:
            nonlocal active_translation
            active_translation = translate_to_openai_request(prepared_req, ep)
            return active_translation.serialized_body

        try:
            stream = await self._stream_client.open_stream(_build_body, cancel_event=cancel_event)
        except AdapterRuntimeError as exc:
            first_ep = self._stream_client.endpoints[0]
            failed_tel = TurnTelemetry(
                trace_id=trace_id,
                provider=exc.payload.provider or first_ep.id,
                model=first_ep.model,
                phase=routing.phase,
                reasoning_effort=routing.reasoning_effort,
                thinking_enabled=routing.thinking_enabled,
                ttft_ms=None,
                total_latency_ms=max(0, round(self._clock_ms() - started_ms)),
                tokens_per_sec=0.0,
                prompt_tokens=budget_res.estimated_prompt_tokens_after,
                cached_tokens=0,
                cache_hit_ratio=0.0,
                reasoning_tokens=0,
                completion_tokens=0,
                tool_parse_repaired=False,
                compacted_messages_count=budget_res.compacted_count,
                loop_guard_triggered=loop_triggered,
            )
            await self._emit_telemetry(failed_tel)
            yield ErrorEvent(error=exc.payload, telemetry=failed_tel)
            return

        multiplexer = StreamMultiplexer(request.tools)
        first_token_ms: float | None = None
        streamed_chars = 0

        try:
            async for frame in stream.iter_frames():
                if cancel_event is not None and cancel_event.is_set():
                    raise AdapterRuntimeError(
                        AdapterErrorPayload(
                            code="ABORTED",
                            provider=stream.endpoint.id,
                            message="Stream cancelled while reading SSE frames.",
                            retryable=False,
                        )
                    )

                kind, parsed = _parse_sse_json(frame.data, stream.endpoint.id)
                if kind == "done":
                    break
                if kind == "error" and isinstance(parsed, AdapterErrorPayload):
                    raise AdapterRuntimeError(parsed)
                if not isinstance(parsed, dict):
                    continue

                for ev in multiplexer.ingest_chunk(parsed):
                    if first_token_ms is None and isinstance(
                        ev, (ThinkingDeltaEvent, TextDeltaEvent, ToolCallDeltaEvent)
                    ):
                        first_token_ms = self._clock_ms()

                    if isinstance(ev, (ThinkingDeltaEvent, TextDeltaEvent)):
                        streamed_chars += len(ev.delta)
                    elif isinstance(ev, ToolCallDeltaEvent):
                        streamed_chars += len(ev.arguments_delta)
                    yield ev
        except (AdapterRuntimeError, httpx.HTTPError) as exc:
            err_payload = (
                exc.payload
                if isinstance(exc, AdapterRuntimeError)
                else AdapterErrorPayload(
                    code="NETWORK_ERROR",
                    provider=stream.endpoint.id,
                    retryable=True,
                    message=str(exc),
                )
            )
            failed_tel = TurnTelemetry(
                trace_id=trace_id,
                provider=stream.endpoint.id,
                model=stream.endpoint.model,
                phase=routing.phase,
                reasoning_effort=routing.reasoning_effort,
                thinking_enabled=routing.thinking_enabled,
                ttft_ms=max(0, round(first_token_ms - started_ms)) if first_token_ms is not None else None,
                total_latency_ms=max(0, round(self._clock_ms() - started_ms)),
                tokens_per_sec=0.0,
                prompt_tokens=budget_res.estimated_prompt_tokens_after,
                cached_tokens=0,
                cache_hit_ratio=0.0,
                reasoning_tokens=0,
                completion_tokens=0,
                tool_parse_repaired=False,
                compacted_messages_count=budget_res.compacted_count,
                fallback_used=stream.fallback_used,
                retry_count=stream.retry_count,
                loop_guard_triggered=loop_triggered,
            )
            await self._emit_telemetry(failed_tel)
            yield ErrorEvent(error=err_payload, telemetry=failed_tel)
            return

        final_state = multiplexer.finalize()
        for ev in final_state.events:
            yield ev

        ended_ms = self._clock_ms()
        total_latency_ms = max(1, round(ended_ms - started_ms))
        ttft_ms = max(0, round(first_token_ms - started_ms)) if first_token_ms is not None else None

        prompt_tokens = (
            final_state.usage.prompt_tokens
            if final_state.usage.prompt_tokens > 0
            else budget_res.estimated_prompt_tokens_after
        )
        cached_tokens = final_state.usage.cached_tokens
        completion_tokens = (
            final_state.usage.completion_tokens
            if final_state.usage.completion_tokens > 0
            else (streamed_chars + 3) // 4
        )
        reasoning_tokens = final_state.usage.reasoning_tokens
        gen_ms = max(1.0, ended_ms - (first_token_ms if first_token_ms is not None else started_ms))
        tokens_per_sec = round((completion_tokens / gen_ms) * 1000.0, 2) if completion_tokens > 0 else 0.0
        cache_hit_ratio = round(cached_tokens / prompt_tokens, 4) if prompt_tokens > 0 else 0.0

        self._budget.record_usage(
            CanonicalUsage(
                prompt_tokens=prompt_tokens,
                cached_tokens=cached_tokens,
                completion_tokens=completion_tokens,
                reasoning_tokens=reasoning_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            )
        )

        telemetry = TurnTelemetry(
            trace_id=trace_id,
            provider=stream.endpoint.id,
            model=stream.endpoint.model,
            phase=routing.phase,
            reasoning_effort=routing.reasoning_effort,
            thinking_enabled=routing.thinking_enabled,
            ttft_ms=ttft_ms,
            total_latency_ms=total_latency_ms,
            tokens_per_sec=tokens_per_sec,
            prompt_tokens=prompt_tokens,
            cached_tokens=cached_tokens,
            cache_hit_ratio=cache_hit_ratio,
            reasoning_tokens=reasoning_tokens,
            completion_tokens=completion_tokens,
            tool_parse_repaired=final_state.any_tool_repaired,
            tool_errors_count=len(final_state.tool_errors),
            compacted_messages_count=budget_res.compacted_count,
            fallback_used=stream.fallback_used,
            retry_count=stream.retry_count,
            loop_guard_triggered=loop_triggered,
        )
        await self._emit_telemetry(telemetry)

        yield DoneEvent(
            finish_reason=final_state.finish_reason,
            assistant_message=final_state.assistant_message,
            tool_errors=final_state.tool_errors,
            telemetry=telemetry,
            prefix_hash=active_translation.prefix_hash if active_translation is not None else "",
        )

    async def aclose(self) -> None:
        await self._stream_client.aclose()
