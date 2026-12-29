"""Isolated per-workflow workspace layout and DB-backed monotonic fencing lease."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from aidlc.core.exceptions import ConflictError
from aidlc.db.models import WorkspaceLeaseModel


@dataclass(frozen=True)
class WorkflowWorkspacePaths:
    root: Path
    repo: Path
    runtime: Path
    staging: Path
    lock_file: Path


class WorkspaceManager:
    """Provisions isolated workspace directories and enforces monotonic fencing leases."""

    def __init__(self, workspaces_root: Path) -> None:
        self._root = workspaces_root.resolve()

    def paths_for(self, project_id: str, workflow_id: str) -> WorkflowWorkspacePaths:
        base = self._root / project_id / workflow_id
        runtime = base / ".aidlc-runtime"
        return WorkflowWorkspacePaths(
            root=base,
            repo=base / "repo",
            runtime=runtime,
            staging=base / "artifacts-stage",
            lock_file=runtime / "lock.json",
        )

    def provision(self, project_id: str, workflow_id: str) -> WorkflowWorkspacePaths:
        paths = self.paths_for(project_id, workflow_id)
        paths.repo.mkdir(parents=True, exist_ok=True)
        paths.runtime.mkdir(parents=True, exist_ok=True)
        paths.staging.mkdir(parents=True, exist_ok=True)
        return paths

    async def acquire_lease(
        self,
        session: AsyncSession,
        *,
        project_id: str,
        workflow_id: str,
        holder_activity_id: str,
        ttl_seconds: int = 600,
    ) -> int:
        paths = self.provision(project_id, workflow_id)
        now = datetime.now(UTC)
        expires_at = now + timedelta(seconds=ttl_seconds)

        existing = await session.get(WorkspaceLeaseModel, workflow_id)
        if existing is not None:
            existing_exp = (
                existing.expires_at
                if existing.expires_at.tzinfo is not None
                else existing.expires_at.replace(tzinfo=UTC)
            )
            if existing_exp > now and existing.holder_activity_id != holder_activity_id:
                raise ConflictError(
                    "WORKSPACE_CONFLICT",
                    f"Workspace '{workflow_id}' is currently locked by '{existing.holder_activity_id}'.",
                )
            existing.fencing_token += 1
            existing.holder_activity_id = holder_activity_id
            existing.expires_at = expires_at
            token = existing.fencing_token
        else:
            token = 1
            session.add(
                WorkspaceLeaseModel(
                    workflow_id=workflow_id,
                    workspace_path=str(paths.repo),
                    fencing_token=token,
                    holder_activity_id=holder_activity_id,
                    expires_at=expires_at,
                )
            )

        await session.flush()
        paths.lock_file.write_text(
            json.dumps(
                {
                    "workflow_id": workflow_id,
                    "holder_activity_id": holder_activity_id,
                    "fencing_token": token,
                    "expires_at": expires_at.isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return token

    async def assert_valid_lease(
        self,
        session: AsyncSession,
        *,
        workflow_id: str,
        fencing_token: int,
    ) -> None:
        existing = await session.get(WorkspaceLeaseModel, workflow_id)
        if existing is None or existing.fencing_token != fencing_token:
            raise ConflictError(
                "WORKSPACE_CONFLICT",
                f"Stale or missing fencing_token={fencing_token} for workspace '{workflow_id}'.",
            )

    async def release_lease(
        self,
        session: AsyncSession,
        *,
        workflow_id: str,
        fencing_token: int,
    ) -> None:
        existing = await session.get(WorkspaceLeaseModel, workflow_id)
        if existing is not None and existing.fencing_token == fencing_token:
            existing.expires_at = datetime.now(UTC) - timedelta(seconds=1)
            await session.flush()
