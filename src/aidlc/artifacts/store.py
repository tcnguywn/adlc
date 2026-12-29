"""Immutable, versioned, idempotent ArtifactStore backed by Domain DB + BlobStorage."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from aidlc.artifacts.blob_storage import BlobStorage
from aidlc.artifacts.stale import mark_downstream_stale
from aidlc.core.exceptions import AiDlcError, ForbiddenError, NotFoundError
from aidlc.db.models import ArtifactDependencyModel, ArtifactModel
from aidlc.definitions import DefinitionRegistry

VALID_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "DRAFT": {"VALIDATED", "SUPERSEDED"},
    "VALIDATED": {"APPROVED", "STALE", "SUPERSEDED", "ARCHIVED"},
    "APPROVED": {"SUPERSEDED", "STALE", "ARCHIVED"},
    "STALE": {"SUPERSEDED"},
    "SUPERSEDED": set(),
    "ARCHIVED": set(),
}


@dataclass(frozen=True)
class DependencyPin:
    artifact_id: str
    artifact_key: str
    version: int


@dataclass(frozen=True)
class PublishOutcome:
    artifact: ArtifactModel
    created: bool
    marked_stale_ids: list[str]


class ArtifactStore:
    """Manages immutable artifact versions, lineage, idempotency, and STALE propagation."""

    def __init__(self, registry: DefinitionRegistry, blob_storage: BlobStorage) -> None:
        self._registry = registry
        self._blobs = blob_storage

    async def publish_artifact(
        self,
        session: AsyncSession,
        *,
        project_id: str,
        workflow_id: str,
        artifact_key: str,
        content: bytes,
        created_by: str,
        idempotency_key: str,
        status: str = "DRAFT",
        dependencies: list[DependencyPin] | None = None,
    ) -> PublishOutcome:
        if artifact_key not in self._registry.artifacts:
            raise AiDlcError("UNKNOWN_ARTIFACT", f"Artifact '{artifact_key}' is not registered in catalog.")
        art_def = self._registry.get_artifact(artifact_key)

        if created_by != art_def.owner_agent and not (created_by == "human" and art_def.owner_agent == "system"):
            raise ForbiddenError(
                f"Actor '{created_by}' cannot publish '{artifact_key}' (owned by '{art_def.owner_agent}')."
            )

        # Idempotency check (safe under Temporal Activity retries)
        existing_idem = (
            await session.execute(
                select(ArtifactModel).where(
                    ArtifactModel.workflow_id == workflow_id,
                    ArtifactModel.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing_idem is not None:
            return PublishOutcome(artifact=existing_idem, created=False, marked_stale_ids=[])

        # Find latest version to compute version + 1 and mark prior version SUPERSEDED
        prior = (
            await session.execute(
                select(ArtifactModel)
                .where(
                    ArtifactModel.project_id == project_id,
                    ArtifactModel.workflow_id == workflow_id,
                    ArtifactModel.artifact_key == artifact_key,
                )
                .order_by(desc(ArtifactModel.version))
                .limit(1)
            )
        ).scalar_one_or_none()

        next_version = 1 if prior is None else prior.version + 1
        supersedes_id = prior.artifact_id if prior is not None else None
        if prior is not None and prior.status not in {"SUPERSEDED", "ARCHIVED"}:
            prior.status = "SUPERSEDED"

        sha256, uri = self._blobs.put_if_absent(content)

        record = ArtifactModel(
            project_id=project_id,
            workflow_id=workflow_id,
            artifact_key=artifact_key,
            version=next_version,
            artifact_type=art_def.artifact_type,
            created_by=created_by,
            status=status,
            schema_id=art_def.schema_id,
            schema_version=art_def.schema_version,
            sha256=sha256,
            content_uri=uri,
            supersedes_artifact_id=supersedes_id,
            idempotency_key=idempotency_key,
        )
        session.add(record)
        await session.flush()

        for dep in dependencies or []:
            session.add(
                ArtifactDependencyModel(
                    artifact_id=record.artifact_id,
                    depends_on_artifact_id=dep.artifact_id,
                    depends_on_key=dep.artifact_key,
                    depends_on_version=dep.version,
                )
            )
        await session.flush()

        stale_ids = await mark_downstream_stale(
            session,
            workflow_id=workflow_id,
            upstream_key=artifact_key,
            new_version=next_version,
        )
        return PublishOutcome(artifact=record, created=True, marked_stale_ids=stale_ids)

    async def transition_status(
        self,
        session: AsyncSession,
        *,
        artifact_id: str,
        new_status: str,
    ) -> ArtifactModel:
        record = await session.get(ArtifactModel, artifact_id)
        if record is None:
            raise NotFoundError("Artifact", artifact_id)
        allowed = VALID_STATUS_TRANSITIONS.get(record.status, set())
        if new_status not in allowed:
            raise AiDlcError(
                "INVALID_STATUS_TRANSITION",
                f"Cannot transition artifact '{record.artifact_key}' from '{record.status}' to '{new_status}'.",
                status_code=409,
            )
        record.status = new_status
        await session.flush()
        return record

    async def get_latest(
        self,
        session: AsyncSession,
        *,
        workflow_id: str,
        artifact_key: str,
    ) -> ArtifactModel | None:
        return (
            await session.execute(
                select(ArtifactModel)
                .where(
                    ArtifactModel.workflow_id == workflow_id,
                    ArtifactModel.artifact_key == artifact_key,
                )
                .order_by(desc(ArtifactModel.version))
                .limit(1)
            )
        ).scalar_one_or_none()

    async def list_artifacts(
        self,
        session: AsyncSession,
        *,
        workflow_id: str,
        latest_only: bool = False,
        status_filter: str | None = None,
    ) -> list[ArtifactModel]:
        stmt = (
            select(ArtifactModel)
            .where(ArtifactModel.workflow_id == workflow_id)
            .order_by(ArtifactModel.artifact_key, desc(ArtifactModel.version))
        )
        if status_filter is not None:
            stmt = stmt.where(ArtifactModel.status == status_filter)
        rows = list((await session.execute(stmt)).scalars().all())
        if not latest_only:
            return rows
        seen: set[str] = set()
        latest: list[ArtifactModel] = []
        for row in rows:
            if row.artifact_key not in seen:
                seen.add(row.artifact_key)
                latest.append(row)
        return latest

    def read_verified_bytes(self, artifact: ArtifactModel) -> bytes:
        return self._blobs.get_verified(artifact.content_uri, artifact.sha256)

    def read_verified_text(self, artifact: ArtifactModel) -> str:
        return self.read_verified_bytes(artifact).decode("utf-8")

    async def get_dependencies(self, session: AsyncSession, artifact_id: str) -> list[dict[str, Any]]:
        rows = (
            await session.execute(
                select(ArtifactDependencyModel).where(ArtifactDependencyModel.artifact_id == artifact_id)
            )
        ).scalars().all()
        return [
            {
                "depends_on_artifact_id": r.depends_on_artifact_id,
                "depends_on_key": r.depends_on_key,
                "depends_on_version": r.depends_on_version,
            }
            for r in rows
        ]
