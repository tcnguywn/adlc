"""Workflows, Phase 01 Approval Gate, Intervention, Artifacts, Collaborations, and Delivery endpoints."""

from __future__ import annotations

from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aidlc.api.deps import (
    WorkflowBridge,
    get_artifact_store,
    get_current_user,
    get_db_session,
    get_registry,
    get_workflow_bridge,
)
from aidlc.artifacts import ArtifactStore
from aidlc.core.exceptions import ConflictError, NotFoundError, StaleApprovalError
from aidlc.db import (
    ApprovalRecordModel,
    CollaborationRecordModel,
    ProjectModel,
    UserModel,
    WorkflowRunModel,
)
from aidlc.definitions import DefinitionRegistry
from aidlc.workflows import ApprovalSubmission, CycleWorkflowInput, InterventionAction

router = APIRouter(prefix="/api/v1", tags=["workflows"])


class StartWorkflowResponse(BaseModel):
    workflow_id: str
    project_id: str
    temporal_run_id: str | None
    status: str
    current_phase: str


class ApprovalFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = ""
    items: list[dict[str, str]] = Field(default_factory=list)


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    manifest_sha256: str = Field(min_length=64, max_length=64)
    decision: Literal["APPROVED", "CHANGES_REQUESTED"]
    reviewer: str = Field(min_length=1)
    feedback: ApprovalFeedback | None = None


class InterventionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["RESUME", "ABORT"]
    notes: str = ""
    target_phase: str | None = None


async def _get_owned_workflow(
    session: AsyncSession, workflow_id: str, user: UserModel
) -> tuple[WorkflowRunModel, ProjectModel]:
    wf = await session.get(WorkflowRunModel, workflow_id)
    if wf is None:
        raise NotFoundError("Workflow", workflow_id)
    project = await session.get(ProjectModel, wf.project_id)
    if project is None or project.owner_id != user.id:
        raise NotFoundError("Workflow", workflow_id)
    return wf, project


@router.post(
    "/projects/{project_id}/workflows",
    response_model=StartWorkflowResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_workflow(
    project_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    registry: DefinitionRegistry = Depends(get_registry),
    bridge: WorkflowBridge = Depends(get_workflow_bridge),
) -> StartWorkflowResponse:
    project = await session.get(ProjectModel, project_id)
    if project is None or project.owner_id != user.id:
        raise NotFoundError("Project", project_id)

    count = (
        await session.execute(
            select(func.count()).select_from(WorkflowRunModel).where(WorkflowRunModel.project_id == project.id)
        )
    ).scalar_one()
    workflow_id = f"aidlc-{project.id[:8]}-{count + 1:03d}"

    run_id = await bridge.start_cycle(
        CycleWorkflowInput(
            project_id=project.id,
            workflow_id=workflow_id,
            project_name=project.name,
            idea_input=str(project.initial_input.get("idea", project.description)),
            project_language=str(project.initial_input.get("project_language", "vi")),
        )
    )

    wf = WorkflowRunModel(
        workflow_id=workflow_id,
        project_id=project.id,
        temporal_run_id=run_id,
        current_phase="PHASE_01_DISCOVERY",
        status="RUNNING",
        definition_revision=registry.definition_revision,
    )
    session.add(wf)
    await session.commit()
    return StartWorkflowResponse(
        workflow_id=wf.workflow_id,
        project_id=wf.project_id,
        temporal_run_id=wf.temporal_run_id,
        status=wf.status,
        current_phase=wf.current_phase,
    )


@router.get("/workflows/{workflow_id}")
async def get_workflow_status(
    workflow_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    bridge: WorkflowBridge = Depends(get_workflow_bridge),
) -> dict[str, Any]:
    wf, _ = await _get_owned_workflow(session, workflow_id, user)
    live = await bridge.query_status(workflow_id)
    if live is not None:
        wf.current_phase = live.phase
        wf.status = live.status
        wf.requirement_revision = live.requirement_revision
        wf.dev_qa_cycle = live.dev_qa_cycle
        wf.verified_tree_sha = live.verified_tree_sha or wf.verified_tree_sha
        wf.final_commit_sha = live.final_commit_sha or wf.final_commit_sha
        wf.intervention_reason_code = live.intervention_reason_code
        wf.intervention_message = live.intervention_message
        await session.commit()

    return {
        "workflow_id": wf.workflow_id,
        "project_id": wf.project_id,
        "phase": wf.current_phase,
        "status": wf.status,
        "requirement_revision": wf.requirement_revision,
        "dev_qa_cycle": wf.dev_qa_cycle,
        "pending_manifest_sha256": live.pending_manifest_sha256 if live else None,
        "collaboration_count": live.collaboration_count if live else 0,
        "verified_tree_sha": wf.verified_tree_sha,
        "final_commit_sha": wf.final_commit_sha,
        "intervention_reason_code": wf.intervention_reason_code,
        "intervention_message": wf.intervention_message,
    }


@router.post("/workflows/{workflow_id}/approval")
async def submit_approval(
    workflow_id: str,
    payload: ApprovalRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    bridge: WorkflowBridge = Depends(get_workflow_bridge),
    store: ArtifactStore = Depends(get_artifact_store),
) -> dict[str, Any]:
    wf, project = await _get_owned_workflow(session, workflow_id, user)
    ack = await bridge.submit_approval(
        workflow_id,
        ApprovalSubmission(
            manifest_sha256=payload.manifest_sha256,
            decision=payload.decision,
            reviewer=payload.reviewer,
            feedback_summary=payload.feedback.summary if payload.feedback else "",
            feedback_items=payload.feedback.items if payload.feedback else [],
        ),
    )
    if not ack.accepted:
        raise StaleApprovalError(ack.reason or "Approval rejected by workflow.")

    # Persist approval manifest & decision record if manifest artifact exists
    manifest_art = await store.get_latest(session, workflow_id=workflow_id, artifact_key="approval-manifest.json")
    if manifest_art is None:
        pub = await store.publish_artifact(
            session,
            project_id=project.id,
            workflow_id=workflow_id,
            artifact_key="approval-manifest.json",
            content=f'{{"manifest_sha256": "{payload.manifest_sha256}"}}'.encode(),
            created_by="system",
            idempotency_key=f"manifest-{workflow_id}-{payload.manifest_sha256[:16]}",
            status="VALIDATED",
        )
        manifest_art = pub.artifact

    session.add(
        ApprovalRecordModel(
            decision_id=ack.decision_id or str(uuid4()),
            workflow_id=workflow_id,
            manifest_artifact_id=manifest_art.artifact_id,
            manifest_sha256=payload.manifest_sha256,
            reviewer=payload.reviewer,
            decision=payload.decision,
        )
    )
    wf.requirement_revision = ack.requirement_revision
    await session.commit()

    return {
        "accepted": True,
        "workflow_id": workflow_id,
        "decision_id": ack.decision_id,
        "new_status": ack.new_status,
        "requirement_revision": ack.requirement_revision,
    }


@router.post("/workflows/{workflow_id}/intervention")
async def submit_intervention(
    workflow_id: str,
    payload: InterventionRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    bridge: WorkflowBridge = Depends(get_workflow_bridge),
) -> dict[str, Any]:
    await _get_owned_workflow(session, workflow_id, user)
    live = await bridge.query_status(workflow_id)
    if live is None or (payload.action == "RESUME" and live.status != "NEEDS_INTERVENTION"):
        raise ConflictError(
            "INVALID_INTERVENTION_STATE",
            f"Workflow '{workflow_id}' is not in NEEDS_INTERVENTION state.",
        )
    await bridge.send_intervention(
        workflow_id,
        InterventionAction(action=payload.action, notes=payload.notes, target_phase=payload.target_phase),
    )
    return {"accepted": True, "workflow_id": workflow_id, "action": payload.action}


@router.get("/workflows/{workflow_id}/artifacts")
async def list_workflow_artifacts(
    workflow_id: str,
    latest_only: bool = Query(default=False),
    status_filter: str | None = Query(default=None, alias="status"),
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    store: ArtifactStore = Depends(get_artifact_store),
) -> list[dict[str, Any]]:
    await _get_owned_workflow(session, workflow_id, user)
    rows = await store.list_artifacts(
        session,
        workflow_id=workflow_id,
        latest_only=latest_only,
        status_filter=status_filter,
    )
    result: list[dict[str, Any]] = []
    for art in rows:
        deps = await store.get_dependencies(session, art.artifact_id)
        result.append(
            {
                "artifact_id": art.artifact_id,
                "artifact_key": art.artifact_key,
                "version": art.version,
                "artifact_type": art.artifact_type,
                "created_by": art.created_by,
                "status": art.status,
                "sha256": art.sha256,
                "dependencies": deps,
            }
        )
    return result


@router.get("/workflows/{workflow_id}/artifacts/{artifact_id}/content")
async def get_artifact_content(
    workflow_id: str,
    artifact_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    store: ArtifactStore = Depends(get_artifact_store),
) -> Response:
    await _get_owned_workflow(session, workflow_id, user)
    from aidlc.db import ArtifactModel

    art = await session.get(ArtifactModel, artifact_id)
    if art is None or art.workflow_id != workflow_id:
        raise NotFoundError("Artifact", artifact_id)
    data = store.read_verified_bytes(art)
    media = "application/json" if art.artifact_key.endswith(".json") else "text/plain; charset=utf-8"
    return Response(content=data, media_type=media)


@router.get("/workflows/{workflow_id}/collaborations")
async def list_collaborations(
    workflow_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    await _get_owned_workflow(session, workflow_id, user)
    rows = (
        await session.execute(
            select(CollaborationRecordModel)
            .where(CollaborationRecordModel.workflow_id == workflow_id)
            .order_by(desc(CollaborationRecordModel.created_at))
        )
    ).scalars().all()
    return [
        {
            "collaboration_id": r.collaboration_id,
            "phase": r.phase,
            "requesting_agent": r.requesting_agent,
            "receiving_agent": r.receiving_agent,
            "hop_depth": r.hop_depth,
            "status": r.status,
            "payload": r.payload,
        }
        for r in rows
    ]


@router.get("/workflows/{workflow_id}/delivery")
async def get_delivery_info(
    workflow_id: str,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    bridge: WorkflowBridge = Depends(get_workflow_bridge),
) -> dict[str, Any]:
    wf, _ = await _get_owned_workflow(session, workflow_id, user)
    live = await bridge.query_status(workflow_id)
    if live is not None:
        wf.status = live.status
        wf.verified_tree_sha = live.verified_tree_sha or wf.verified_tree_sha
        wf.final_commit_sha = live.final_commit_sha or wf.final_commit_sha
        await session.commit()
    return {
        "workflow_id": wf.workflow_id,
        "status": wf.status,
        "branch": "main",
        "verified_tree_sha": wf.verified_tree_sha,
        "final_commit_sha": wf.final_commit_sha,
        "execution_report_ref": f"{wf.workflow_id}/execution-report.md" if wf.final_commit_sha else None,
        "qa_report_ref": f"{wf.workflow_id}/qa-report.md" if wf.verified_tree_sha else None,
    }
