"""Deterministic offline HarnessAdapter used for unit and Temporal workflow testing."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
from collections.abc import Callable
from pathlib import Path

from aidlc.adapters.protocol import HarnessCapabilities, HeartbeatCallback, HeartbeatProgress
from aidlc.contracts import (
    AgentExecutionRequest,
    AgentExecutionResult,
    ExecutionStatus,
    HarnessMetadata,
    ProducedArtifact,
    ReasonCode,
    UsageMetrics,
)

FixtureHandler = Callable[[AgentExecutionRequest], AgentExecutionResult]


class FixtureHarnessAdapter:
    """In-memory deterministic harness implementing HarnessAdapter for zero-LLM tests."""

    def __init__(self, handler: FixtureHandler | None = None, delay_seconds: float = 0.0) -> None:
        self._handler = handler
        self._delay_seconds = delay_seconds
        self.recorded_requests: list[AgentExecutionRequest] = []

    async def health_check(self) -> HarnessCapabilities:
        return HarnessCapabilities(
            harness_name="fixture-harness",
            harness_commit="deterministic",
            healthy=True,
            supports_headless=True,
            supports_tool_allowlist=True,
            supports_usage_reporting=True,
            supports_turn_limit=True,
        )

    async def execute(
        self,
        request: AgentExecutionRequest,
        on_heartbeat: HeartbeatCallback,
        cancel_event: asyncio.Event,
    ) -> AgentExecutionResult:
        self.recorded_requests.append(request)
        await on_heartbeat(HeartbeatProgress(execution_id=request.execution_id, elapsed_ms=0, stage="starting"))

        if self._delay_seconds > 0:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(cancel_event.wait(), timeout=self._delay_seconds)

        if cancel_event.is_set():
            return AgentExecutionResult(
                execution_id=request.execution_id,
                agent_id=request.agent_id,
                status=ExecutionStatus.FAILED,
                reason_code=ReasonCode.CANCELLED,
                error_message="Execution cancelled via cancel_event",
                harness_metadata=HarnessMetadata(harness_name="fixture-harness", exit_code=130),
            )

        result = self._handler(request) if self._handler is not None else self._default_success(request)

        await on_heartbeat(HeartbeatProgress(execution_id=request.execution_id, elapsed_ms=10, stage="completed"))
        return result

    def _default_success(self, request: AgentExecutionRequest) -> AgentExecutionResult:
        staging_dir = Path(request.workspace.staging_path)
        staging_dir.mkdir(parents=True, exist_ok=True)
        produced: list[ProducedArtifact] = []
        for expected in request.expected_outputs:
            content = (
                f"---\n"
                f"artifact_key: {expected.artifact_type}\n"
                f"schema: {expected.schema_id}@1.0.0\n"
                f"version: 1\n"
                f"created_by: {request.agent_id.value}\n"
                f"dependencies: []\n"
                f"---\n\n"
                f"# Fixture Output: {expected.artifact_type}\n"
            ).encode()
            target = staging_dir / expected.artifact_type
            target.write_bytes(content)
            digest = hashlib.sha256(content).hexdigest()
            produced.append(
                ProducedArtifact(
                    artifact_type=expected.artifact_type,
                    version=1,
                    sha256=digest,
                    schema_id=expected.schema_id,
                    content_uri=str(target),
                )
            )
        return AgentExecutionResult(
            execution_id=request.execution_id,
            agent_id=request.agent_id,
            status=ExecutionStatus.SUCCEEDED,
            produced_artifacts=produced,
            usage=UsageMetrics(prompt_tokens=100, cached_prompt_tokens=50, completion_tokens=60, duration_ms=10),
            harness_metadata=HarnessMetadata(
                harness_name="fixture-harness",
                harness_commit="deterministic",
                exit_code=0,
            ),
            notes="Generated deterministic fixture outputs.",
        )
