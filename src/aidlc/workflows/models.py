"""Deterministic dataclass payloads for Temporal Workflows and Activities."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class CycleWorkflowInput:
    project_id: str
    workflow_id: str
    project_name: str
    idea_input: str
    project_language: str = "vi"
    max_validation_attempts: int = 3
    max_requirement_revisions: int = 3
    max_collaborations_per_phase: int = 3
    max_dev_fix_attempts: int = 3
    max_dev_qa_cycles: int = 3


@dataclass
class ApprovalSubmission:
    manifest_sha256: str
    decision: str  # "APPROVED" | "CHANGES_REQUESTED"
    reviewer: str
    feedback_summary: str = ""
    feedback_items: list[dict[str, str]] = field(default_factory=list)


@dataclass
class ApprovalAck:
    accepted: bool
    reason: str | None = None
    decision_id: str | None = None
    new_status: str | None = None
    requirement_revision: int = 1


@dataclass
class InterventionAction:
    action: str  # "RESUME" | "ABORT"
    notes: str = ""
    target_phase: str | None = None


@dataclass
class WorkflowProgress:
    workflow_id: str
    phase: str
    status: str
    current_activity: str | None = None
    requirement_revision: int = 1
    pending_manifest_sha256: str | None = None
    dev_qa_cycle: int = 0
    collaboration_count: int = 0
    intervention_reason_code: str | None = None
    intervention_message: str | None = None
    verified_tree_sha: str | None = None
    final_commit_sha: str | None = None


@dataclass
class AgentPhaseActivityInput:
    project_id: str
    workflow_id: str
    phase: str
    agent_id: str
    task_type: str
    attempt: int
    revision: int = 1
    cycle: int = 0
    feedback_summary: str = ""
    defect_report_ref: str | None = None
    collaboration_response_summary: str = ""


@dataclass
class AgentPhaseActivityResult:
    status: str  # "SUCCEEDED" | "NEEDS_COLLABORATION" | "BLOCKED" | "FAILED"
    reason_code: str | None = None
    error_message: str | None = None
    manifest_sha256: str | None = None
    tree_sha256: str | None = None
    collaboration_target_agent: str | None = None
    collaboration_question: str | None = None
    validation_errors: list[str] = field(default_factory=list)


@dataclass
class CollaborationActivityInput:
    workflow_id: str
    phase: str
    requesting_agent: str
    receiving_agent: str
    question: str


@dataclass
class CollaborationActivityResult:
    resolved: bool
    changes_approved_scope: bool = False
    decision_summary: str = ""
    error_message: str | None = None


@dataclass
class BuildUnitActivityInput:
    workflow_id: str
    cycle: int
    attempt: int
    tree_sha256: str


@dataclass
class BuildUnitActivityResult:
    passed: bool
    reason_code: str | None = None
    error_log: str = ""
    tree_sha256: str = ""


@dataclass
class QaVerificationActivityInput:
    workflow_id: str
    cycle: int
    expected_tree_sha256: str


@dataclass
class QaVerificationActivityResult:
    passed: bool
    evaluated_tree_sha256: str
    critical_high_defects: int = 0
    defect_hash: str | None = None
    defect_report_ref: str | None = None
    qa_report_version: int = 1
    error_message: str | None = None


@dataclass
class DeliveryActivityInput:
    workflow_id: str
    project_name: str
    approval_manifest_sha256: str
    verified_tree_sha256: str
    qa_report_version: int


@dataclass
class DeliveryActivityResult:
    succeeded: bool
    final_commit_sha: str | None = None
    execution_report_ref: str | None = None
    reason_code: str | None = None
    error_message: str | None = None


@dataclass
class CycleWorkflowResult:
    workflow_id: str
    status: str
    final_phase: str
    requirement_revision: int
    dev_qa_cycle: int
    verified_tree_sha: str | None = None
    final_commit_sha: str | None = None
    execution_report_ref: str | None = None
    intervention_reason_code: str | None = None
    intervention_message: str | None = None
