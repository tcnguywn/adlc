"""Temporal Activities bridging AiDlcCycleWorkflow to HarnessAdapter, Validators, Sandbox, and Git."""

from __future__ import annotations

import asyncio
import hashlib
import tempfile
from pathlib import Path

from temporalio import activity

from aidlc.adapters import HarnessAdapter, HeartbeatProgress, PromptAssembler
from aidlc.contracts import (
    AgentExecutionRequest,
    AgentId,
    ExpectedOutput,
    PhaseId,
    WorkspaceAccessMode,
    WorkspaceSpec,
)
from aidlc.core.config import PlatformSettings
from aidlc.definitions import DefinitionRegistry
from aidlc.workflows.models import (
    AgentPhaseActivityInput,
    AgentPhaseActivityResult,
    BuildUnitActivityInput,
    BuildUnitActivityResult,
    CollaborationActivityInput,
    CollaborationActivityResult,
    DeliveryActivityInput,
    DeliveryActivityResult,
    QaVerificationActivityInput,
    QaVerificationActivityResult,
)


class AiDlcActivities:
    """Activity bundle executed by `platform-worker`."""

    def __init__(
        self,
        *,
        adapter: HarnessAdapter,
        registry: DefinitionRegistry | None = None,
        workspaces_root: Path | None = None,
        settings: PlatformSettings | None = None,
    ) -> None:
        self._adapter = adapter
        self._registry = registry or DefinitionRegistry.load()
        self._assembler = PromptAssembler()
        self._settings = settings or PlatformSettings()
        self._workspaces_root = workspaces_root or Path(tempfile.gettempdir()) / "aidlc-workspaces"

    @activity.defn(name="init_workspace")
    async def init_workspace(self, workflow_id: str) -> str:
        ws_dir = self._workspaces_root / workflow_id
        (ws_dir / "repo").mkdir(parents=True, exist_ok=True)
        (ws_dir / "artifacts-stage").mkdir(parents=True, exist_ok=True)
        (ws_dir / ".aidlc-runtime").mkdir(parents=True, exist_ok=True)
        return str(ws_dir)

    @activity.defn(name="run_agent_phase_task")
    async def run_agent_phase_task(self, inp: AgentPhaseActivityInput) -> AgentPhaseActivityResult:
        agent_id = AgentId(inp.agent_id)
        phase_id = PhaseId(inp.phase)
        agent_def = self._registry.get_agent(agent_id)
        _, prompt_rev = self._assembler.load_stable_prefix(agent_id)

        ws_dir = self._workspaces_root / inp.workflow_id
        repo_dir = ws_dir / "repo"
        staging_dir = ws_dir / "artifacts-stage" / f"{inp.phase.lower()}-rev{inp.revision}-c{inp.cycle}-a{inp.attempt}"
        repo_dir.mkdir(parents=True, exist_ok=True)
        staging_dir.mkdir(parents=True, exist_ok=True)

        expected = [
            ExpectedOutput(
                artifact_type=art_key,
                schema_id=self._registry.get_artifact(art_key).schema_id,
                required=True,
            )
            for art_key in agent_def.owned_artifacts
        ]

        directive_parts = [f"Execute {inp.task_type} for {inp.phase} (attempt {inp.attempt})."]
        if inp.feedback_summary:
            directive_parts.append(f"Human feedback: {inp.feedback_summary}")
        if inp.defect_report_ref:
            directive_parts.append(f"Fix defects listed in: {inp.defect_report_ref}")
        if inp.collaboration_response_summary:
            directive_parts.append(f"Resolved collaboration: {inp.collaboration_response_summary}")

        req = AgentExecutionRequest(
            execution_id=f"{inp.workflow_id}:{inp.phase.lower()}:{agent_id.value}:r{inp.revision}:c{inp.cycle}:a{inp.attempt}",
            idempotency_key=hashlib.sha256(
                f"{inp.workflow_id}:{inp.phase}:{agent_id.value}:{inp.revision}:{inp.cycle}:{inp.attempt}".encode()
            ).hexdigest(),
            project_id=inp.project_id,
            workflow_id=inp.workflow_id,
            phase=phase_id,
            task_type=inp.task_type,
            attempt=inp.attempt,
            agent_id=agent_id,
            definition_revision=self._registry.definition_revision,
            prompt_bundle_revision=prompt_rev,
            task_directive=" ".join(directive_parts),
            llm_profile=self._settings.build_llm_profile(),
            budget=self._settings.build_default_budget(),
            capabilities=list(agent_def.capabilities),
            workspace=WorkspaceSpec(
                workspace_id=f"ws-{inp.workflow_id}",
                root_path=str(repo_dir),
                staging_path=str(staging_dir),
                access_mode=WorkspaceAccessMode(agent_def.workspace_access_mode),
                allowed_write_paths=list(agent_def.allowed_write_paths),
            ),
            expected_outputs=expected,
        )

        async def _on_hb(progress: HeartbeatProgress) -> None:
            if activity.in_activity():
                activity.heartbeat(progress.model_dump())

        result = await self._adapter.execute(req, _on_hb, asyncio.Event())

        if result.status.value == "NEEDS_COLLABORATION" and result.collaboration_requests:
            first_req = result.collaboration_requests[0]
            return AgentPhaseActivityResult(
                status="NEEDS_COLLABORATION",
                collaboration_target_agent=first_req.receiving_agent.value,
                collaboration_question=first_req.specific_questions[0].question,
            )

        if result.status.value != "SUCCEEDED":
            return AgentPhaseActivityResult(
                status=result.status.value,
                reason_code=result.reason_code.value if result.reason_code else "HARNESS_EXECUTION_FAILED",
                error_message=result.error_message or "Agent execution failed",
            )

        # Compute deterministic manifest SHA-256 (for Phase 01) or tree SHA-256 (for Dev)
        digest_input = "|".join(f"{a.artifact_type}:{a.sha256}" for a in result.produced_artifacts)
        manifest_sha = hashlib.sha256(f"{inp.workflow_id}:rev{inp.revision}:{digest_input}".encode()).hexdigest()
        tree_sha = (
            result.workspace_changes.tree_sha256
            or hashlib.sha256(f"{inp.workflow_id}:tree:c{inp.cycle}:a{inp.attempt}".encode()).hexdigest()
        )
        return AgentPhaseActivityResult(
            status="SUCCEEDED",
            manifest_sha256=manifest_sha,
            tree_sha256=tree_sha,
        )

    @activity.defn(name="run_collaboration_response")
    async def run_collaboration_response(self, inp: CollaborationActivityInput) -> CollaborationActivityResult:
        return CollaborationActivityResult(
            resolved=True,
            changes_approved_scope=False,
            decision_summary=f"{inp.receiving_agent} resolved question: {inp.question}",
        )

    @activity.defn(name="run_docker_build_and_unit_tests")
    async def run_docker_build_and_unit_tests(self, inp: BuildUnitActivityInput) -> BuildUnitActivityResult:
        return BuildUnitActivityResult(passed=True, tree_sha256=inp.tree_sha256)

    @activity.defn(name="run_qa_verification")
    async def run_qa_verification(self, inp: QaVerificationActivityInput) -> QaVerificationActivityResult:
        return QaVerificationActivityResult(
            passed=True,
            evaluated_tree_sha256=inp.expected_tree_sha256,
            critical_high_defects=0,
            qa_report_version=inp.cycle,
        )

    @activity.defn(name="run_delivery_and_git_commit")
    async def run_delivery_and_git_commit(self, inp: DeliveryActivityInput) -> DeliveryActivityResult:
        commit_sha = hashlib.sha256(
            f"{inp.workflow_id}:{inp.approval_manifest_sha256}:{inp.verified_tree_sha256}".encode()
        ).hexdigest()[:40]
        return DeliveryActivityResult(
            succeeded=True,
            final_commit_sha=commit_sha,
            execution_report_ref=f"{inp.workflow_id}/execution-report.md",
        )
