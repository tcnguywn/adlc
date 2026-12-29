"""Transitive downstream STALE propagation over `artifact_dependencies`."""

from __future__ import annotations

from collections import deque

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aidlc.db.models import ArtifactDependencyModel, ArtifactModel


async def mark_downstream_stale(
    session: AsyncSession,
    *,
    workflow_id: str,
    upstream_key: str,
    new_version: int,
) -> list[str]:
    """Mark all VALIDATED/APPROVED downstream artifacts depending on older versions as STALE.

    Returns the list of artifact_ids transitioned to STALE within the active transaction.
    """
    if new_version <= 1:
        return []

    # Load all non-superseded/non-archived artifacts and dependency edges for this workflow
    art_rows = (
        await session.execute(
            select(ArtifactModel).where(
                ArtifactModel.workflow_id == workflow_id,
                ArtifactModel.status.in_(["DRAFT", "VALIDATED", "APPROVED", "STALE"]),
            )
        )
    ).scalars().all()
    by_id = {row.artifact_id: row for row in art_rows}

    dep_rows = (
        await session.execute(
            select(ArtifactDependencyModel).where(
                ArtifactDependencyModel.artifact_id.in_(list(by_id.keys()))
            )
        )
    ).scalars().all()

    # Build reverse adjacency: upstream_key -> list of (downstream_artifact_id, depends_on_version)
    dependents_by_key: dict[str, list[tuple[str, int]]] = {}
    for edge in dep_rows:
        dependents_by_key.setdefault(edge.depends_on_key, []).append(
            (edge.artifact_id, edge.depends_on_version)
        )

    stale_ids: list[str] = []
    visited: set[str] = set()
    queue: deque[tuple[str, int | None]] = deque([(upstream_key, new_version)])

    while queue:
        key, min_fresh_version = queue.popleft()
        for child_id, dep_ver in dependents_by_key.get(key, []):
            if child_id in visited:
                continue
            if min_fresh_version is not None and dep_ver >= min_fresh_version:
                continue
            child = by_id.get(child_id)
            if child is None:
                continue
            visited.add(child_id)
            if child.status in {"VALIDATED", "APPROVED"}:
                child.status = "STALE"
                stale_ids.append(child_id)
            # Propagate transitively to anything depending on this stale child key
            queue.append((child.artifact_key, None))

    await session.flush()
    return stale_ids
