"""M3 Temporal Workflow integration tests using time-skipping WorkflowEnvironment + FixtureHarnessAdapter."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from temporalio import activity
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from aidlc.adapters import FixtureHarnessAdapter
from aidlc.workflows import (
    AiDlcCycleWorkflow,
    ApprovalSubmission,
    CycleWorkflowInput,
    WorkflowProgress,
)
from aidlc.workflows.activities import AiDlcActivities
from aidlc.workflows.models import (
    QaVerificationActivityInput,
    QaVerificationActivityResult,
)


async def _wait_for_status(handle: object, target_status: str, timeout: float = 10.0) -> WorkflowProgress:
    elapsed = 0.0
    while elapsed < timeout:
        progress: WorkflowProgress = await handle.query(AiDlcCycleWorkflow.get_status)  # type: ignore[attr-defined]
        if progress.status == target_status:
            return progress
        await asyncio.sleep(0.05)
        elapsed += 0.05
    raise TimeoutError(f"Workflow did not reach status '{target_status}' within {timeout}s")


@pytest.mark.asyncio
async def test_temporal_workflow_happy_path_and_stale_approval_rejection(tmp_path: Path) -> None:
    activities = AiDlcActivities(adapter=FixtureHarnessAdapter(), workspaces_root=tmp_path / "ws")

    async with await WorkflowEnvironment.start_time_skipping() as env, Worker(
        env.client,
        task_queue="aidlc-test-q",
        workflows=[AiDlcCycleWorkflow],
        activities=[
            activities.init_workspace,
            activities.run_agent_phase_task,
            activities.run_collaboration_response,
            activities.run_docker_build_and_unit_tests,
            activities.run_qa_verification,
            activities.run_delivery_and_git_commit,
        ],
    ):
        handle = await env.client.start_workflow(
            AiDlcCycleWorkflow.run,
            CycleWorkflowInput(
                project_id="proj-1",
                workflow_id="aidlc-proj1-happy",
                project_name="Demo App",
                idea_input="Todo API",
            ),
            id="aidlc-proj1-happy",
            task_queue="aidlc-test-q",
        )

        prog = await _wait_for_status(handle, "AWAITING_REQUIREMENTS_APPROVAL")
        assert prog.pending_manifest_sha256 is not None

        # 1. Stale SHA-256 MUST be rejected synchronously by @workflow.update
        stale_ack = await handle.execute_update(
            AiDlcCycleWorkflow.submit_requirement_approval,
            ApprovalSubmission(
                manifest_sha256="0" * 64,
                decision="APPROVED",
                reviewer="pm@company.com",
            ),
        )
        assert stale_ack.accepted is False
        assert "Stale" in (stale_ack.reason or "")

        # 2. Exact SHA-256 accepted -> Phases 02, 03, 04 run autonomously with zero extra human gates
        ok_ack = await handle.execute_update(
            AiDlcCycleWorkflow.submit_requirement_approval,
            ApprovalSubmission(
                manifest_sha256=prog.pending_manifest_sha256,
                decision="APPROVED",
                reviewer="pm@company.com",
            ),
        )
        assert ok_ack.accepted is True

        result = await handle.result()
        assert result.status == "COMPLETED"
        assert result.final_phase == "PHASE_04_DELIVERY"
        assert result.final_commit_sha is not None
        assert result.verified_tree_sha is not None


@pytest.mark.asyncio
async def test_temporal_workflow_changes_requested_and_dev_qa_fix_cycle(tmp_path: Path) -> None:
    activities = AiDlcActivities(adapter=FixtureHarnessAdapter(), workspaces_root=tmp_path / "ws")
    qa_calls = 0

    @activity.defn(name="run_qa_verification")
    async def flaky_qa(inp: QaVerificationActivityInput) -> QaVerificationActivityResult:
        nonlocal qa_calls
        qa_calls += 1
        if qa_calls == 1:
            return QaVerificationActivityResult(
                passed=False,
                evaluated_tree_sha256=inp.expected_tree_sha256,
                critical_high_defects=1,
                defect_hash="hash-def-001",
                defect_report_ref="defect-report-v1.md",
                qa_report_version=1,
            )
        return QaVerificationActivityResult(
            passed=True,
            evaluated_tree_sha256=inp.expected_tree_sha256,
            critical_high_defects=0,
            qa_report_version=2,
        )

    async with await WorkflowEnvironment.start_time_skipping() as env, Worker(
        env.client,
        task_queue="aidlc-test-q2",
        workflows=[AiDlcCycleWorkflow],
        activities=[
            activities.init_workspace,
            activities.run_agent_phase_task,
            activities.run_collaboration_response,
            activities.run_docker_build_and_unit_tests,
            flaky_qa,
            activities.run_delivery_and_git_commit,
        ],
    ):
        handle = await env.client.start_workflow(
            AiDlcCycleWorkflow.run,
            CycleWorkflowInput(
                project_id="proj-2",
                workflow_id="aidlc-proj2-loop",
                project_name="Loop App",
                idea_input="Inventory API",
            ),
            id="aidlc-proj2-loop",
            task_queue="aidlc-test-q2",
        )

        prog1 = await _wait_for_status(handle, "AWAITING_REQUIREMENTS_APPROVAL")
        assert prog1.requirement_revision == 1
        assert prog1.pending_manifest_sha256 is not None

        # Request changes -> triggers revision 2
        rev_ack = await handle.execute_update(
            AiDlcCycleWorkflow.submit_requirement_approval,
            ApprovalSubmission(
                manifest_sha256=prog1.pending_manifest_sha256,
                decision="CHANGES_REQUESTED",
                reviewer="pm@company.com",
                feedback_summary="Add CSV export limit.",
            ),
        )
        assert rev_ack.accepted is True
        assert rev_ack.requirement_revision == 2

        # Wait for revision 2 to be ready
        for _ in range(100):
            prog2 = await handle.query(AiDlcCycleWorkflow.get_status)
            if prog2.status == "AWAITING_REQUIREMENTS_APPROVAL" and prog2.requirement_revision == 2:
                break
            await asyncio.sleep(0.05)
        assert prog2.requirement_revision == 2
        assert prog2.pending_manifest_sha256 is not None
        assert prog2.pending_manifest_sha256 != prog1.pending_manifest_sha256

        # Approve revision 2 -> Phase 03 runs 2 Dev<->QA cycles then completes!
        ok_ack = await handle.execute_update(
            AiDlcCycleWorkflow.submit_requirement_approval,
            ApprovalSubmission(
                manifest_sha256=prog2.pending_manifest_sha256,
                decision="APPROVED",
                reviewer="pm@company.com",
            ),
        )
        assert ok_ack.accepted is True

        result = await handle.result()
        assert result.status == "COMPLETED"
        assert result.requirement_revision == 2
        assert result.dev_qa_cycle == 2
        assert qa_calls == 2


@pytest.mark.asyncio
async def test_temporal_workflow_enters_needs_intervention_and_aborts(tmp_path: Path) -> None:
    activities = AiDlcActivities(adapter=FixtureHarnessAdapter(), workspaces_root=tmp_path / "ws")

    @activity.defn(name="run_qa_verification")
    async def always_same_defect_qa(inp: QaVerificationActivityInput) -> QaVerificationActivityResult:
        return QaVerificationActivityResult(
            passed=False,
            evaluated_tree_sha256=inp.expected_tree_sha256,
            critical_high_defects=1,
            defect_hash="same-stuck-defect-hash",
            defect_report_ref="defect-report.md",
            qa_report_version=inp.cycle,
        )

    async with await WorkflowEnvironment.start_time_skipping() as env, Worker(
        env.client,
        task_queue="aidlc-test-q3",
        workflows=[AiDlcCycleWorkflow],
        activities=[
            activities.init_workspace,
            activities.run_agent_phase_task,
            activities.run_collaboration_response,
            activities.run_docker_build_and_unit_tests,
            always_same_defect_qa,
            activities.run_delivery_and_git_commit,
        ],
    ):
        handle = await env.client.start_workflow(
            AiDlcCycleWorkflow.run,
            CycleWorkflowInput(
                project_id="proj-3",
                workflow_id="aidlc-proj3-stuck",
                project_name="Stuck App",
                idea_input="Broken API",
            ),
            id="aidlc-proj3-stuck",
            task_queue="aidlc-test-q3",
        )

        prog1 = await _wait_for_status(handle, "AWAITING_REQUIREMENTS_APPROVAL")
        assert prog1.pending_manifest_sha256 is not None
        await handle.execute_update(
            AiDlcCycleWorkflow.submit_requirement_approval,
            ApprovalSubmission(
                manifest_sha256=prog1.pending_manifest_sha256,
                decision="APPROVED",
                reviewer="pm@company.com",
            ),
        )

        # Same defect hash repeats -> early-stop into NEEDS_INTERVENTION
        ni_prog = await _wait_for_status(handle, "NEEDS_INTERVENTION")
        assert ni_prog.intervention_reason_code == "QA_VERIFICATION_FAILED"

        await handle.signal(AiDlcCycleWorkflow.abort, "Operator aborted stuck run")
        result = await handle.result()
        assert result.status == "ABORTED"
