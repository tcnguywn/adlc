"""Resilient HTTP/SSE streaming client on `httpx.AsyncClient` with Keep-Alive, IPv4, retry & failover."""

from __future__ import annotations

import asyncio
import codecs
import importlib.util
import random
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Literal

import httpx

from aidlc.adapters.runtime.canonical import (
    AdapterErrorPayload,
    AdapterRuntimeError,
    EndpointConfig,
    RetryPolicyConfig,
)

SleepFn = Callable[[float], Awaitable[None]]
RandomFn = Callable[[], float]


@dataclass(frozen=True)
class SSEFrame:
    data: str
    event: str | None = None
    id: str | None = None


@dataclass(frozen=True)
class OpenedSSEStream:
    endpoint: EndpointConfig
    fallback_used: bool
    retry_count: int
    response: httpx.Response

    async def iter_frames(self) -> AsyncIterator[SSEFrame]:
        try:
            async for frame in parse_sse_bytes_stream(self.response.aiter_bytes()):
                yield frame
        finally:
            await self.response.aclose()


def _has_http2_support() -> bool:
    return importlib.util.find_spec("h2") is not None


def create_resilient_httpx_client(
    *,
    connect_timeout_s: float = 4.0,
    read_timeout_s: float = 90.0,
    write_timeout_s: float = 30.0,
    pool_timeout_s: float = 10.0,
    max_connections: int = 64,
    max_keepalive_connections: int = 32,
    keepalive_expiry_s: float = 30.0,
    force_ipv4: bool = True,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """Create a pooled `httpx.AsyncClient` (HTTP/2 if `h2` installed, forced IPv4, strict timeouts)."""
    timeout = httpx.Timeout(
        connect=connect_timeout_s,
        read=read_timeout_s,
        write=write_timeout_s,
        pool=pool_timeout_s,
    )
    limits = httpx.Limits(
        max_connections=max_connections,
        max_keepalive_connections=max_keepalive_connections,
        keepalive_expiry=keepalive_expiry_s,
    )
    use_http2 = _has_http2_support() if transport is None else False
    effective_transport = transport
    if effective_transport is None:
        effective_transport = httpx.AsyncHTTPTransport(
            http2=use_http2,
            limits=limits,
            local_address="0.0.0.0" if force_ipv4 else None,
        )
    return httpx.AsyncClient(
        http2=use_http2,
        timeout=timeout,
        limits=limits,
        transport=effective_transport,
    )


def compute_backoff_seconds(
    attempt: int,
    policy: RetryPolicyConfig,
    random_fn: RandomFn,
    retry_after_s: float | None = None,
) -> float:
    exp_ms = min(policy.max_delay_ms, policy.base_delay_ms * (2**attempt))
    spread = exp_ms * policy.jitter_ratio
    jittered_ms = max(0.0, exp_ms + (random_fn() * 2.0 - 1.0) * spread)
    delay_s = jittered_ms / 1000.0
    if retry_after_s is not None and retry_after_s > 0:
        return min(policy.max_delay_ms / 1000.0, max(delay_s, retry_after_s))
    return delay_s


def _parse_retry_after_seconds(raw: str | None) -> float | None:
    if not raw:
        return None
    stripped = raw.strip()
    try:
        secs = float(stripped)
        return max(0.0, secs)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(stripped)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return max(0.0, (dt - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError):
        return None


def _build_completions_url(base_url: str) -> str:
    trimmed = base_url.rstrip("/")
    if trimmed.endswith("/chat/completions"):
        return trimmed
    return f"{trimmed}/chat/completions"


def _classify_http_error(
    status_code: int,
    body_preview: str,
    endpoint_id: str,
    retryable_statuses: tuple[int, ...],
) -> AdapterRuntimeError:
    code: Literal["AUTHENTICATION_ERROR", "RATE_LIMITED", "UPSTREAM_5XX", "INVALID_RESPONSE"]
    if status_code in {401, 403}:
        code = "AUTHENTICATION_ERROR"
    elif status_code == 429:
        code = "RATE_LIMITED"
    elif status_code >= 500:
        code = "UPSTREAM_5XX"
    else:
        code = "INVALID_RESPONSE"
    return AdapterRuntimeError(
        AdapterErrorPayload(
            code=code,
            status_code=status_code,
            provider=endpoint_id,
            retryable=status_code in retryable_statuses,
            message=f"Provider '{endpoint_id}' returned HTTP {status_code}: {body_preview[:300]}",
        )
    )


async def parse_sse_bytes_stream(chunks: AsyncIterator[bytes]) -> AsyncIterator[SSEFrame]:
    """Fragmentation-safe UTF-8 SSE frame parser (handles 1-byte TCP splits and CRLF/LF)."""
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    buffer = ""
    current_event: str | None = None
    current_id: str | None = None
    data_lines: list[str] = []

    def _dispatch() -> SSEFrame | None:
        nonlocal current_event, current_id, data_lines
        if not data_lines:
            current_event = None
            current_id = None
            return None
        frame = SSEFrame(data="\n".join(data_lines), event=current_event, id=current_id)
        current_event = None
        current_id = None
        data_lines = []
        return frame

    def _process_line(raw_line: str) -> SSEFrame | None:
        nonlocal current_event, current_id
        line = raw_line[:-1] if raw_line.endswith("\r") else raw_line
        if line == "":
            return _dispatch()
        if line.startswith(":"):
            return None
        colon = line.find(":")
        if colon == -1:
            field, value = line, ""
        else:
            field, value = line[:colon], line[colon + 1 :]
            if value.startswith(" "):
                value = value[1:]
        if field == "data":
            data_lines.append(value)
        elif field == "event":
            current_event = value
        elif field == "id":
            current_id = value
        return None

    async for raw_chunk in chunks:
        if not raw_chunk:
            continue
        buffer += decoder.decode(raw_chunk, final=False)
        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            frame = _process_line(line)
            if frame is not None:
                yield frame

    buffer += decoder.decode(b"", final=True)
    if buffer:
        for line in buffer.split("\n"):
            frame = _process_line(line)
            if frame is not None:
                yield frame
    trailing = _dispatch()
    if trailing is not None:
        yield trailing


class ResilientStreamClient:
    """Pooled HTTP/SSE client with jittered retries and primary -> fallback endpoint failover."""

    def __init__(
        self,
        endpoints: list[EndpointConfig] | tuple[EndpointConfig, ...],
        *,
        retry_policy: RetryPolicyConfig | None = None,
        client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        connect_timeout_s: float = 4.0,
        read_timeout_s: float = 90.0,
        force_ipv4: bool = True,
        sleep_fn: SleepFn | None = None,
        random_fn: RandomFn | None = None,
    ) -> None:
        if not endpoints:
            raise ValueError("ResilientStreamClient requires at least one endpoint.")
        self._endpoints = tuple(endpoints)
        self._retry_policy = retry_policy or RetryPolicyConfig()
        self._owns_client = client is None
        self._client = client or create_resilient_httpx_client(
            connect_timeout_s=connect_timeout_s,
            read_timeout_s=read_timeout_s,
            force_ipv4=force_ipv4,
            transport=transport,
        )
        self._sleep_fn: SleepFn = sleep_fn or asyncio.sleep
        self._random_fn: RandomFn = random_fn or random.random

    @property
    def endpoints(self) -> tuple[EndpointConfig, ...]:
        return self._endpoints

    async def open_stream(
        self,
        build_body: Callable[[EndpointConfig], str],
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> OpenedSSEStream:
        total_retries = 0
        errors: list[str] = []

        for ep_idx, endpoint in enumerate(self._endpoints):
            fallback_used = ep_idx > 0
            url = _build_completions_url(endpoint.base_url)
            body_text = build_body(endpoint)
            headers = {
                "content-type": "application/json",
                "accept": "text/event-stream",
                "authorization": f"Bearer {endpoint.api_key}",
                **endpoint.headers,
            }

            for attempt in range(self._retry_policy.max_retries + 1):
                if cancel_event is not None and cancel_event.is_set():
                    raise AdapterRuntimeError(
                        AdapterErrorPayload(
                            code="ABORTED",
                            provider=endpoint.id,
                            message="Stream request cancelled before dispatch.",
                            retryable=False,
                        )
                    )

                try:
                    req = self._client.build_request("POST", url, headers=headers, content=body_text.encode("utf-8"))
                    response = await self._client.send(req, stream=True)
                except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as exc:
                    if attempt < self._retry_policy.max_retries:
                        total_retries += 1
                        delay = compute_backoff_seconds(attempt, self._retry_policy, self._random_fn)
                        await self._sleep_fn(delay)
                        continue
                    errors.append(f"[{endpoint.id}] {exc}")
                    break

                if 200 <= response.status_code < 300:
                    return OpenedSSEStream(
                        endpoint=endpoint,
                        fallback_used=fallback_used,
                        retry_count=total_retries,
                        response=response,
                    )

                err_bytes = await response.aread()
                await response.aclose()
                err_text = err_bytes.decode("utf-8", errors="replace")
                http_err = _classify_http_error(
                    response.status_code,
                    err_text,
                    endpoint.id,
                    self._retry_policy.retryable_status_codes,
                )
                retry_after = _parse_retry_after_seconds(response.headers.get("retry-after"))

                if http_err.payload.retryable and attempt < self._retry_policy.max_retries:
                    total_retries += 1
                    delay = compute_backoff_seconds(attempt, self._retry_policy, self._random_fn, retry_after)
                    await self._sleep_fn(delay)
                    continue

                errors.append(f"[{endpoint.id}] {http_err.payload.message}")
                break

        raise AdapterRuntimeError(
            AdapterErrorPayload(
                code="ALL_PROVIDERS_FAILED",
                retryable=False,
                message=f"All provider endpoints failed after {total_retries} retries: {' | '.join(errors)}",
            )
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
