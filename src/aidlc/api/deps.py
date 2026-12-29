"""FastAPI dependencies: DB session, JWT current user, and Temporal WorkflowClient bridge."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from aidlc.artifacts import ArtifactStore
from aidlc.core.config import PlatformSettings
from aidlc.core.exceptions import UnauthorizedError
from aidlc.core.security import decode_access_token
from aidlc.db import UserModel
from aidlc.definitions import DefinitionRegistry
from aidlc.workflows import (
    AiDlcCycleWorkflow,
    ApprovalAck,
    ApprovalSubmission,
    CycleWorkflowInput,
    InterventionAction,
    WorkflowProgress,
)


@runtime_checkable
class WorkflowBridge(Protocol):
    async def start_cycle(self, inp: CycleWorkflowInput) -> str | None: ...
    async def query_status(self, workflow_id: str) -> WorkflowProgress | None: ...
    async def submit_approval(self, workflow_id: str, payload: ApprovalSubmission) -> ApprovalAck: ...
    async def send_intervention(self, workflow_id: str, action: InterventionAction) -> None: ...


class TemporalWorkflowBridge:
    """Connects Platform API to a live Temporal Server (or test WorkflowEnvironment)."""

    def __init__(self, settings: PlatformSettings, client: object | None = None) -> None:
        self._settings = settings
        self._client = client

    async def _get_client(self) -> object:
        if self._client is None:
            from temporalio.client import Client

            self._client = await Client.connect(
                self._settings.temporal_address,
                namespace=self._settings.temporal_namespace,
            )
        return self._client

    async def start_cycle(self, inp: CycleWorkflowInput) -> str | None:
        client = await self._get_client()
        handle = await client.start_workflow(  # type: ignore[attr-defined]
            AiDlcCycleWorkflow.run,
            inp,
            id=inp.workflow_id,
            task_queue=self._settings.temporal_task_queue,
        )
        return str(handle.first_execution_run_id) if handle.first_execution_run_id else None

    async def query_status(self, workflow_id: str) -> WorkflowProgress | None:
        client = await self._get_client()
        handle = client.get_workflow_handle(workflow_id)  # type: ignore[attr-defined]
        progress: WorkflowProgress = await handle.query(AiDlcCycleWorkflow.get_status)
        return progress

    async def submit_approval(self, workflow_id: str, payload: ApprovalSubmission) -> ApprovalAck:
        client = await self._get_client()
        handle = client.get_workflow_handle(workflow_id)  # type: ignore[attr-defined]
        ack: ApprovalAck = await handle.execute_update(
            AiDlcCycleWorkflow.submit_requirement_approval,
            payload,
        )
        return ack

    async def send_intervention(self, workflow_id: str, action: InterventionAction) -> None:
        client = await self._get_client()
        handle = client.get_workflow_handle(workflow_id)  # type: ignore[attr-defined]
        if action.action == "ABORT":
            await handle.signal(AiDlcCycleWorkflow.abort, action.notes)
        else:
            await handle.signal(AiDlcCycleWorkflow.resume_intervention, action)


def get_settings(request: Request) -> PlatformSettings:
    settings: PlatformSettings = request.app.state.settings
    return settings


def get_registry(request: Request) -> DefinitionRegistry:
    registry: DefinitionRegistry = request.app.state.registry
    return registry


def get_artifact_store(request: Request) -> ArtifactStore:
    store: ArtifactStore = request.app.state.artifact_store
    return store


def get_workflow_bridge(request: Request) -> WorkflowBridge:
    bridge: WorkflowBridge = request.app.state.workflow_bridge
    return bridge


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


async def get_current_user(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_db_session),
    settings: PlatformSettings = Depends(get_settings),
) -> UserModel:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError("Missing Bearer token.")
    token = authorization.split(" ", 1)[1].strip()
    claims = decode_access_token(token, settings)
    user = await session.get(UserModel, str(claims["sub"]))
    if user is None or not user.is_active:
        raise UnauthorizedError("User account not found or inactive.")
    return user
