"""100% deterministic Temporal 4-Phase Workflow (`AiDlcCycleWorkflow`)."""

from __future__ import annotations

from datetime import timedelta

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from aidlc.workflows.models import (
        AgentPhaseActivityInput,
        AgentPhaseActivityResult,
        ApprovalAck,
        ApprovalSubmission,
        BuildUnitActivityInput,
        BuildUnitActivityResult,
        CollaborationActivityInput,
        CollaborationActivityResult,
        CycleWorkflowInput,
        CycleWorkflowResult,
        DeliveryActivityInput,
        DeliveryActivityResult,
        InterventionAction,
        QaVerificationActivityInput,
        QaVerificationActivityResult,
        WorkflowProgress,
    )


@workflow.defn(name="AiDlcCycleWorkflow")
class AiDlcCycleWorkflow:
    """Orchestrates Phase 01 -> ONLY Human Approval Gate -> Phase 02 -> Phase 03 (Dev<->QA) -> Phase 04."""

    def __init__(self) -> None:
        self._workflow_id = ""
        self._phase = "PHASE_01_DISCOVERY"
        self._status = "RUNNING"
        self._current_activity: str | None = None
        self._requirement_revision = 1
        self._pending_manifest_sha256: str | None = None
        self._approval_submission: ApprovalSubmission | None = None
        self._dev_qa_cycle = 0
        self._collaboration_count = 0
        self._intervention_reason_code: str | None = None
        self._intervention_message: str | None = None
        self._intervention_action: InterventionAction | None = None
        self._verified_tree_sha: str | None = None
        self._final_commit_sha: str | None = None

    @workflow.query
    def get_status(self) -> WorkflowProgress:
        return WorkflowProgress(
            workflow_id=self._workflow_id,
            phase=self._phase,
            status=self._status,
            current_activity=self._current_activity,
            requirement_revision=self._requirement_revision,
            pending_manifest_sha256=self._pending_manifest_sha256,
            dev_qa_cycle=self._dev_qa_cycle,
            collaboration_count=self._collaboration_count,
            intervention_reason_code=self._intervention_reason_code,
            intervention_message=self._intervention_message,
            verified_tree_sha=self._verified_tree_sha,
            final_commit_sha=self._final_commit_sha,
        )

    @workflow.update
    def submit_requirement_approval(self, payload: ApprovalSubmission) -> ApprovalAck:
        """ONLY Human Approval Gate — replay-safe synchronous SHA-256 anti-stale validation."""
        if self._status != "AWAITING_REQUIREMENTS_APPROVAL":
            return ApprovalAck(
                accepted=False,
                reason=f"Workflow is not awaiting requirement approval (current status: {self._status}).",
                requirement_revision=self._requirement_revision,
            )
        if not self._pending_manifest_sha256 or payload.manifest_sha256 != self._pending_manifest_sha256:
            return ApprovalAck(
                accepted=False,
                reason="Stale approval rejected: manifest_sha256 does not match latest validated requirements.",
                requirement_revision=self._requirement_revision,
            )
        if payload.decision not in {"APPROVED", "CHANGES_REQUESTED"}:
            return ApprovalAck(
                accepted=False,
                reason=f"Invalid decision: {payload.decision!r}",
                requirement_revision=self._requirement_revision,
            )
        if not payload.reviewer.strip():
            return ApprovalAck(
                accepted=False,
                reason="Reviewer identity must not be empty.",
                requirement_revision=self._requirement_revision,
            )
        if (
            payload.decision == "CHANGES_REQUESTED"
            and not payload.feedback_summary.strip()
            and not payload.feedback_items
        ):
            return ApprovalAck(
                accepted=False,
                reason="CHANGES_REQUESTED requires non-empty feedback.",
                requirement_revision=self._requirement_revision,
            )

        decision_id = str(workflow.uuid4())
        self._approval_submission = payload
        next_status = "PHASE_02_ARCHITECTURE" if payload.decision == "APPROVED" else "PHASE_01_DISCOVERY"
        next_rev = self._requirement_revision if payload.decision == "APPROVED" else self._requirement_revision + 1
        return ApprovalAck(
            accepted=True,
            decision_id=decision_id,
            new_status=next_status,
            requirement_revision=next_rev,
        )

    @workflow.signal
    def resume_intervention(self, action: InterventionAction) -> None:
        if self._status == "NEEDS_INTERVENTION":
            self._intervention_action = action

    @workflow.signal
    def abort(self, reason: str = "Aborted by operator") -> None:
        self._intervention_action = InterventionAction(action="ABORT", notes=reason)

    async def _enter_intervention(self, reason_code: str, message: str) -> InterventionAction:
        self._status = "NEEDS_INTERVENTION"
        self._intervention_reason_code = reason_code
        self._intervention_message = message
        self._intervention_action = None
        await workflow.wait_condition(lambda: self._intervention_action is not None)
        assert self._intervention_action is not None
        action = self._intervention_action
        self._intervention_action = None
        if action.action != "ABORT":
            self._status = "RUNNING"
            self._intervention_reason_code = None
            self._intervention_message = None
        return action

    async def _run_agent_with_collaboration(
        self,
        inp: CycleWorkflowInput,
        *,
        phase: str,
        agent_id: str,
        task_type: str,
        revision: int = 1,
        cycle: int = 0,
        feedback_summary: str = "",
        defect_report_ref: str | None = None,
        allow_scope_change: bool = False,
    ) -> AgentPhaseActivityResult:
        phase_collabs = 0
        collab_notes = ""

        for attempt in range(1, inp.max_validation_attempts + 1):
            self._current_activity = f"run_agent_phase_task:{agent_id}"
            res: AgentPhaseActivityResult = await workflow.execute_activity(
                "run_agent_phase_task",
                AgentPhaseActivityInput(
                    project_id=inp.project_id,
                    workflow_id=inp.workflow_id,
                    phase=phase,
                    agent_id=agent_id,
                    task_type=task_type,
                    attempt=attempt,
                    revision=revision,
                    cycle=cycle,
                    feedback_summary=feedback_summary,
                    defect_report_ref=defect_report_ref,
                    collaboration_response_summary=collab_notes,
                ),
                result_type=AgentPhaseActivityResult,
                start_to_close_timeout=timedelta(minutes=15),
                heartbeat_timeout=timedelta(seconds=60),
            )

            if res.status == "SUCCEEDED":
                return res

            if res.status == "NEEDS_COLLABORATION":
                if phase_collabs >= inp.max_collaborations_per_phase:
                    return AgentPhaseActivityResult(
                        status="BLOCKED",
                        reason_code="COLLAB_BUDGET_EXCEEDED",
                        error_message=f"Exceeded max collaborations ({inp.max_collaborations_per_phase}) in {phase}.",
                    )
                phase_collabs += 1
                self._collaboration_count += 1
                self._current_activity = f"run_collaboration_response:{res.collaboration_target_agent}"
                c_res = await workflow.execute_activity(
                    "run_collaboration_response",
                    CollaborationActivityInput(
                        workflow_id=inp.workflow_id,
                        phase=phase,
                        requesting_agent=agent_id,
                        receiving_agent=res.collaboration_target_agent or "product-agent",
                        question=res.collaboration_question or "",
                    ),
                    result_type=CollaborationActivityResult,
                    start_to_close_timeout=timedelta(minutes=5),
                )
                if c_res.changes_approved_scope and not allow_scope_change:
                    return AgentPhaseActivityResult(
                        status="BLOCKED",
                        reason_code="CONFLICTING_DECISIONS",
                        error_message="Collaboration requires altering already-approved Phase 01 requirements.",
                    )
                collab_notes = c_res.decision_summary
                continue

            # Retry validation errors up to max_validation_attempts; otherwise stop immediately
            if res.reason_code != "INVALID_AGENT_OUTPUT":
                return res

        return AgentPhaseActivityResult(
            status="FAILED",
            reason_code="RETRY_BUDGET_EXHAUSTED",
            error_message=f"{agent_id} exhausted {inp.max_validation_attempts} attempts in {phase}.",
        )

    @workflow.run
    async def run(self, inp: CycleWorkflowInput) -> CycleWorkflowResult:
        self._workflow_id = inp.workflow_id
        self._current_activity = "init_workspace"
        await workflow.execute_activity(
            "init_workspace",
            inp.workflow_id,
            start_to_close_timeout=timedelta(minutes=2),
        )

        # ── PHASE 01: DISCOVERY + ONLY HUMAN APPROVAL GATE ────────────────────────
        approved_manifest_sha: str | None = None
        feedback_summary = ""
        while approved_manifest_sha is None:
            self._phase = "PHASE_01_DISCOVERY"
            p1_res = await self._run_agent_with_collaboration(
                inp,
                phase="PHASE_01_DISCOVERY",
                agent_id="product-agent",
                task_type="DISCOVER_PRODUCT",
                revision=self._requirement_revision,
                feedback_summary=feedback_summary,
                allow_scope_change=True,
            )
            if p1_res.status != "SUCCEEDED" or not p1_res.manifest_sha256:
                action = await self._enter_intervention(
                    p1_res.reason_code or "HARNESS_EXECUTION_FAILED",
                    p1_res.error_message or "Phase 01 discovery failed.",
                )
                if action.action == "ABORT":
                    return self._aborted_result(action.notes)
                continue

            self._pending_manifest_sha256 = p1_res.manifest_sha256
            self._approval_submission = None
            self._status = "AWAITING_REQUIREMENTS_APPROVAL"
            self._current_activity = None

            await workflow.wait_condition(
                lambda: self._approval_submission is not None or self._intervention_action is not None
            )
            if self._intervention_action is not None and self._intervention_action.action == "ABORT":
                return self._aborted_result(self._intervention_action.notes)

            assert self._approval_submission is not None
            submission = self._approval_submission
            self._approval_submission = None
            self._status = "RUNNING"

            if submission.decision == "APPROVED":
                approved_manifest_sha = submission.manifest_sha256
                self._pending_manifest_sha256 = None
            else:
                if self._requirement_revision >= inp.max_requirement_revisions:
                    action = await self._enter_intervention(
                        "RETRY_BUDGET_EXHAUSTED",
                        f"Reached max requirement revisions ({inp.max_requirement_revisions}).",
                    )
                    if action.action == "ABORT":
                        return self._aborted_result(action.notes)
                self._requirement_revision += 1
                feedback_summary = submission.feedback_summary

        # ── PHASE 02: ARCHITECTURE (NO HUMAN GATE) ────────────────────────────────
        self._phase = "PHASE_02_ARCHITECTURE"
        while True:
            p2_res = await self._run_agent_with_collaboration(
                inp,
                phase="PHASE_02_ARCHITECTURE",
                agent_id="architecture-agent",
                task_type="DESIGN_ARCHITECTURE",
                revision=self._requirement_revision,
                allow_scope_change=False,
            )
            if p2_res.status == "SUCCEEDED":
                break
            action = await self._enter_intervention(
                p2_res.reason_code or "HARNESS_EXECUTION_FAILED",
                p2_res.error_message or "Phase 02 architecture failed.",
            )
            if action.action == "ABORT":
                return self._aborted_result(action.notes)

        # ── PHASE 03: CONSTRUCTION (BOUNDED DEV <-> QA LOOP, NO HUMAN GATE) ───────
        self._phase = "PHASE_03_CONSTRUCTION"
        defect_ref: str | None = None
        last_defect_hash: str | None = None
        verified_tree_sha: str | None = None
        qa_report_version = 1

        while verified_tree_sha is None:
            for cycle in range(1, inp.max_dev_qa_cycles + 1):
                self._dev_qa_cycle = cycle
                # Inner Dev -> Build/Unit loop
                dev_tree_sha: str | None = None
                build_err = ""
                for fix_attempt in range(1, inp.max_dev_fix_attempts + 1):
                    dev_res = await self._run_agent_with_collaboration(
                        inp,
                        phase="PHASE_03_CONSTRUCTION",
                        agent_id="dev-agent",
                        task_type="IMPLEMENT_AND_FIX",
                        cycle=cycle,
                        feedback_summary=build_err,
                        defect_report_ref=defect_ref,
                        allow_scope_change=False,
                    )
                    if dev_res.status != "SUCCEEDED" or not dev_res.tree_sha256:
                        build_err = dev_res.error_message or "Dev agent failed"
                        continue

                    self._current_activity = "run_docker_build_and_unit_tests"
                    build_res = await workflow.execute_activity(
                        "run_docker_build_and_unit_tests",
                        BuildUnitActivityInput(
                            workflow_id=inp.workflow_id,
                            cycle=cycle,
                            attempt=fix_attempt,
                            tree_sha256=dev_res.tree_sha256,
                        ),
                        result_type=BuildUnitActivityResult,
                        start_to_close_timeout=timedelta(minutes=10),
                        heartbeat_timeout=timedelta(seconds=30),
                    )
                    if build_res.passed:
                        dev_tree_sha = build_res.tree_sha256
                        break
                    build_err = build_res.error_log or "Build/unit tests failed"

                if dev_tree_sha is None:
                    action = await self._enter_intervention(
                        "BUILD_FAILED",
                        f"Dev/Build failed after {inp.max_dev_fix_attempts} attempts in cycle {cycle}: {build_err}",
                    )
                    if action.action == "ABORT":
                        return self._aborted_result(action.notes)
                    break

                # QA Verification Gate on exact dev_tree_sha
                self._current_activity = "run_qa_verification"
                qa_res = await workflow.execute_activity(
                    "run_qa_verification",
                    QaVerificationActivityInput(
                        workflow_id=inp.workflow_id,
                        cycle=cycle,
                        expected_tree_sha256=dev_tree_sha,
                    ),
                    result_type=QaVerificationActivityResult,
                    start_to_close_timeout=timedelta(minutes=10),
                    heartbeat_timeout=timedelta(seconds=30),
                )

                if (
                    qa_res.passed
                    and qa_res.critical_high_defects == 0
                    and qa_res.evaluated_tree_sha256 == dev_tree_sha
                ):
                    verified_tree_sha = dev_tree_sha
                    qa_report_version = qa_res.qa_report_version
                    self._verified_tree_sha = verified_tree_sha
                    break

                defect_ref = qa_res.defect_report_ref
                if qa_res.defect_hash and qa_res.defect_hash == last_defect_hash:
                    action = await self._enter_intervention(
                        "QA_VERIFICATION_FAILED",
                        f"Identical QA defect hash repeated across consecutive cycles ({qa_res.defect_hash}).",
                    )
                    if action.action == "ABORT":
                        return self._aborted_result(action.notes)
                    last_defect_hash = None
                    break
                last_defect_hash = qa_res.defect_hash

            if verified_tree_sha is None:
                action = await self._enter_intervention(
                    "QA_VERIFICATION_FAILED",
                    f"QA did not pass within {inp.max_dev_qa_cycles} Dev<->QA cycles.",
                )
                if action.action == "ABORT":
                    return self._aborted_result(action.notes)

        # ── PHASE 04: AUTOMATED DETERMINISTIC GIT DELIVERY ────────────────────────
        self._phase = "PHASE_04_DELIVERY"
        while True:
            self._current_activity = "run_delivery_and_git_commit"
            deliv = await workflow.execute_activity(
                "run_delivery_and_git_commit",
                DeliveryActivityInput(
                    workflow_id=inp.workflow_id,
                    project_name=inp.project_name,
                    approval_manifest_sha256=approved_manifest_sha,
                    verified_tree_sha256=verified_tree_sha,
                    qa_report_version=qa_report_version,
                ),
                result_type=DeliveryActivityResult,
                start_to_close_timeout=timedelta(minutes=3),
            )
            if deliv.succeeded:
                self._final_commit_sha = deliv.final_commit_sha
                self._status = "COMPLETED"
                self._current_activity = None
                return CycleWorkflowResult(
                    workflow_id=inp.workflow_id,
                    status="COMPLETED",
                    final_phase=self._phase,
                    requirement_revision=self._requirement_revision,
                    dev_qa_cycle=self._dev_qa_cycle,
                    verified_tree_sha=verified_tree_sha,
                    final_commit_sha=deliv.final_commit_sha,
                    execution_report_ref=deliv.execution_report_ref,
                )

            action = await self._enter_intervention(
                deliv.reason_code or "GIT_COMMIT_FAILED",
                deliv.error_message or "Delivery gate failed.",
            )
            if action.action == "ABORT":
                return self._aborted_result(action.notes)

    def _aborted_result(self, notes: str) -> CycleWorkflowResult:
        self._status = "ABORTED"
        self._current_activity = None
        return CycleWorkflowResult(
            workflow_id=self._workflow_id,
            status="ABORTED",
            final_phase=self._phase,
            requirement_revision=self._requirement_revision,
            dev_qa_cycle=self._dev_qa_cycle,
            verified_tree_sha=self._verified_tree_sha,
            final_commit_sha=self._final_commit_sha,
            intervention_reason_code=self._intervention_reason_code,
            intervention_message=notes or self._intervention_message,
        )
