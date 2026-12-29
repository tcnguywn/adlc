"""Initial AI-DLC 9-table domain schema.

Revision ID: 0001_initial_aidlc_schema
Revises:
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_aidlc_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "projects",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("initial_input", sa.JSON(), nullable=False),
        sa.Column("repo_url", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "workflow_runs",
        sa.Column("workflow_id", sa.String(128), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("temporal_run_id", sa.String(128), nullable=True),
        sa.Column("current_phase", sa.String(64), nullable=False),
        sa.Column("status", sa.String(64), nullable=False),
        sa.Column("requirement_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("dev_qa_cycle", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("definition_revision", sa.String(64), nullable=False),
        sa.Column("verified_tree_sha", sa.String(64), nullable=True),
        sa.Column("final_commit_sha", sa.String(64), nullable=True),
        sa.Column("intervention_reason_code", sa.String(64), nullable=True),
        sa.Column("intervention_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "artifacts",
        sa.Column("artifact_id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "workflow_id",
            sa.String(128),
            sa.ForeignKey("workflow_runs.workflow_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("artifact_key", sa.String(128), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("artifact_type", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("schema_id", sa.String(128), nullable=False),
        sa.Column("schema_version", sa.String(32), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("content_uri", sa.String(512), nullable=False),
        sa.Column("supersedes_artifact_id", sa.String(36), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "workflow_id", "artifact_key", "version", name="uq_artifact_version"),
        sa.UniqueConstraint("workflow_id", "idempotency_key", name="uq_artifact_idempotency"),
        sa.CheckConstraint(
            "status IN ('DRAFT','VALIDATED','APPROVED','STALE','SUPERSEDED','ARCHIVED')",
            name="ck_artifact_status",
        ),
    )
    op.create_index("ix_artifacts_artifact_key", "artifacts", ["artifact_key"])

    op.create_table(
        "artifact_dependencies",
        sa.Column(
            "artifact_id",
            sa.String(36),
            sa.ForeignKey("artifacts.artifact_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "depends_on_artifact_id",
            sa.String(36),
            sa.ForeignKey("artifacts.artifact_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("depends_on_key", sa.String(128), nullable=False),
        sa.Column("depends_on_version", sa.Integer(), nullable=False),
    )

    op.create_table(
        "approval_records",
        sa.Column("decision_id", sa.String(36), primary_key=True),
        sa.Column(
            "workflow_id",
            sa.String(128),
            sa.ForeignKey("workflow_runs.workflow_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "manifest_artifact_id",
            sa.String(36),
            sa.ForeignKey("artifacts.artifact_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("manifest_sha256", sa.String(64), nullable=False),
        sa.Column("reviewer", sa.String(320), nullable=False),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("feedback_artifact_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("decision IN ('APPROVED','CHANGES_REQUESTED')", name="ck_approval_decision"),
    )

    op.create_table(
        "collaboration_records",
        sa.Column("collaboration_id", sa.String(128), primary_key=True),
        sa.Column(
            "workflow_id",
            sa.String(128),
            sa.ForeignKey("workflow_runs.workflow_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("phase", sa.String(64), nullable=False),
        sa.Column("requesting_agent", sa.String(64), nullable=False),
        sa.Column("receiving_agent", sa.String(64), nullable=False),
        sa.Column("hop_depth", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "execution_attempts",
        sa.Column("execution_id", sa.String(200), primary_key=True),
        sa.Column(
            "workflow_id",
            sa.String(128),
            sa.ForeignKey("workflow_runs.workflow_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("phase", sa.String(64), nullable=False),
        sa.Column("agent_id", sa.String(64), nullable=False),
        sa.Column("task_type", sa.String(64), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("reason_code", sa.String(64), nullable=True),
        sa.Column("usage_metrics", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "workspace_leases",
        sa.Column(
            "workflow_id",
            sa.String(128),
            sa.ForeignKey("workflow_runs.workflow_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("workspace_path", sa.String(512), nullable=False),
        sa.Column("fencing_token", sa.BigInteger(), nullable=False),
        sa.Column("holder_activity_id", sa.String(200), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for table in (
        "workspace_leases",
        "execution_attempts",
        "collaboration_records",
        "approval_records",
        "artifact_dependencies",
        "artifacts",
        "workflow_runs",
        "projects",
        "users",
    ):
        op.drop_table(table)
