"""HarnessAdapter protocol isolating AI-DLC from concrete harness implementations."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Protocol, runtime_checkable

from pydantic import Field

from aidlc.contracts.execution import AgentExecutionRequest, AgentExecutionResult, StrictModel


class HeartbeatProgress(StrictModel):
    """Compact progress signal forwarded to Temporal activity.heartbeat (no prompt content)."""

    execution_id: str
    elapsed_ms: int = Field(ge=0)
    tool_calls_observed: int = Field(default=0, ge=0)
    stage: str = "running"


class HarnessCapabilities(StrictModel):
    """Runtime capabilities reported by health_check()."""

    harness_name: str
    harness_commit: str | None = None
    healthy: bool
    supports_headless: bool = False
    supports_tool_allowlist: bool = False
    supports_usage_reporting: bool = False
    supports_turn_limit: bool = False
    details: dict[str, str] = Field(default_factory=dict)


HeartbeatCallback = Callable[[HeartbeatProgress], Awaitable[None]]


@runtime_checkable
class HarnessAdapter(Protocol):
    """Boundary contract between AI-DLC Temporal Activities and any Agent Harness."""

    async def health_check(self) -> HarnessCapabilities: ...

    async def execute(
        self,
        request: AgentExecutionRequest,
        on_heartbeat: HeartbeatCallback,
        cancel_event: asyncio.Event,
    ) -> AgentExecutionResult: ...
