"""All 9 domain ORM models for AI-DLC Platform (Section 14.2 ER Diagram)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from aidlc.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _new_uuid() -> str:
    return str(uuid4())


class UserModel(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ProjectModel(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    initial_input: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    repo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class WorkflowRunModel(Base):
    __tablename__ = "workflow_runs"

    workflow_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    temporal_run_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    current_phase: Mapped[str] = mapped_column(String(64), nullable=False, default="PHASE_01_DISCOVERY")
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="RUNNING")
    requirement_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    dev_qa_cycle: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    definition_revision: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    verified_tree_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    final_commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    intervention_reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    intervention_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class ArtifactModel(Base):
    __tablename__ = "artifacts"
    __table_args__ = (
        UniqueConstraint("project_id", "workflow_id", "artifact_key", "version", name="uq_artifact_version"),
        UniqueConstraint("workflow_id", "idempotency_key", name="uq_artifact_idempotency"),
        CheckConstraint(
            "status IN ('DRAFT','VALIDATED','APPROVED','STALE','SUPERSEDED','ARCHIVED')",
            name="ck_artifact_status",
        ),
    )

    artifact_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    workflow_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("workflow_runs.workflow_id", ondelete="CASCADE"), nullable=False
    )
    artifact_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    artifact_type: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT")
    schema_id: Mapped[str] = mapped_column(String(128), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    content_uri: Mapped[str] = mapped_column(String(512), nullable=False)
    supersedes_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ArtifactDependencyModel(Base):
    __tablename__ = "artifact_dependencies"

    artifact_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("artifacts.artifact_id", ondelete="CASCADE"), primary_key=True
    )
    depends_on_artifact_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("artifacts.artifact_id", ondelete="CASCADE"), primary_key=True
    )
    depends_on_key: Mapped[str] = mapped_column(String(128), nullable=False)
    depends_on_version: Mapped[int] = mapped_column(Integer, nullable=False)


class ApprovalRecordModel(Base):
    __tablename__ = "approval_records"
    __table_args__ = (
        CheckConstraint("decision IN ('APPROVED','CHANGES_REQUESTED')", name="ck_approval_decision"),
    )

    decision_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    workflow_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("workflow_runs.workflow_id", ondelete="CASCADE"), nullable=False
    )
    manifest_artifact_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("artifacts.artifact_id", ondelete="RESTRICT"), nullable=False
    )
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewer: Mapped[str] = mapped_column(String(320), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    feedback_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class CollaborationRecordModel(Base):
    __tablename__ = "collaboration_records"

    collaboration_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    workflow_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("workflow_runs.workflow_id", ondelete="CASCADE"), nullable=False
    )
    phase: Mapped[str] = mapped_column(String(64), nullable=False)
    requesting_agent: Mapped[str] = mapped_column(String(64), nullable=False)
    receiving_agent: Mapped[str] = mapped_column(String(64), nullable=False)
    hop_depth: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExecutionAttemptModel(Base):
    __tablename__ = "execution_attempts"

    execution_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    workflow_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("workflow_runs.workflow_id", ondelete="CASCADE"), nullable=False
    )
    phase: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_id: Mapped[str] = mapped_column(String(64), nullable=False)
    task_type: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    usage_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkspaceLeaseModel(Base):
    __tablename__ = "workspace_leases"

    workflow_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("workflow_runs.workflow_id", ondelete="CASCADE"), primary_key=True
    )
    workspace_path: Mapped[str] = mapped_column(String(512), nullable=False)
    fencing_token: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)
    holder_activity_id: Mapped[str] = mapped_column(String(200), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
