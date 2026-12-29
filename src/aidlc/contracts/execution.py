"""Typed Pydantic v2 contracts for Agent execution and inter-agent collaboration."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from aidlc.contracts.enums import (
    AgentId,
    ExecutionStatus,
    LoadingPolicy,
    PhaseId,
    ReasonCode,
    ReasoningEffort,
    ThinkingType,
    WorkspaceAccessMode,
)


class StrictModel(BaseModel):
    """Base contract model forbidding unknown fields."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ThinkingConfig(StrictModel):
    type: ThinkingType = ThinkingType.ENABLED


class LLMProfile(StrictModel):
    """Unified DeepSeek-V4.1-Flash (`deepseek-flash`) execution profile."""

    provider: Literal["deepseek"] = "deepseek"
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-flash"
    thinking: ThinkingConfig = Field(default_factory=ThinkingConfig)
    reasoning_effort: ReasoningEffort = ReasoningEffort.HIGH
    max_output_tokens: int = Field(default=16384, ge=256, le=65536)


class ExecutionBudget(StrictModel):
    max_input_tokens: int = Field(default=64000, ge=1000)
    max_output_tokens: int = Field(default=16384, ge=256)
    max_tool_calls: int = Field(default=30, ge=0, le=200)
    timeout_seconds: int = Field(default=300, ge=5, le=3600)


class WorkspaceSpec(StrictModel):
    workspace_id: str
    root_path: str
    staging_path: str
    access_mode: WorkspaceAccessMode = WorkspaceAccessMode.NONE
    allowed_write_paths: list[str] = Field(default_factory=list)
    base_commit_sha: str | None = None


class ContextRef(StrictModel):
    artifact_id: str
    artifact_type: str
    version: int = Field(ge=1)
    sha256: str = Field(min_length=64, max_length=64)
    schema_id: str
    schema_version: str = "1.0.0"
    loading_policy: LoadingPolicy = LoadingPolicy.EAGER
    section_hint: str | None = None
    local_path: str | None = None


class ExpectedOutput(StrictModel):
    artifact_type: str
    schema_id: str
    required: bool = True


class CollaborationQuestion(StrictModel):
    question_id: str
    question: str
    options: list[str] = Field(default_factory=list)


class CollaborationRequest(StrictModel):
    collaboration_id: str | None = None
    requesting_agent: AgentId
    receiving_agent: AgentId
    hop_depth: int = Field(default=1, ge=1, le=1)
    blocking: bool = True
    reason: str
    context_references: list[ContextRef] = Field(default_factory=list)
    specific_questions: list[CollaborationQuestion] = Field(min_length=1, max_length=5)
    related_artifacts: list[str] = Field(default_factory=list)


class CollaborationAnswer(StrictModel):
    question_id: str
    answer: str
    changes_approved_scope: bool = False
    citations: list[str] = Field(default_factory=list)


class CollaborationDecision(StrictModel):
    decision_id: str
    summary: str
    authoritative_owner: AgentId
    conflict_status: Literal["NONE", "CONFLICT"] = "NONE"


class CollaborationResponse(StrictModel):
    collaboration_id: str
    answers: list[CollaborationAnswer] = Field(min_length=1)
    resulting_decision: CollaborationDecision
    responded_at: datetime | None = None


class CollaborationContext(StrictModel):
    incoming_request: CollaborationRequest | None = None
    prior_responses: list[CollaborationResponse] = Field(default_factory=list)


class ConflictRecord(StrictModel):
    conflict_id: str
    summary: str
    conflicting_artifacts: list[str] = Field(min_length=1)
    violates_approved_requirements: bool = False


class AgentExecutionRequest(StrictModel):
    schema_version: str = "1.0.0"
    execution_id: str
    idempotency_key: str
    project_id: str
    workflow_id: str
    phase: PhaseId
    task_type: str
    attempt: int = Field(default=1, ge=1)
    agent_id: AgentId
    definition_revision: str
    prompt_bundle_revision: str
    project_language: str = "vi"
    task_directive: str = ""
    llm_profile: LLMProfile = Field(default_factory=LLMProfile)
    budget: ExecutionBudget = Field(default_factory=ExecutionBudget)
    capabilities: list[str] = Field(default_factory=list)
    workspace: WorkspaceSpec
    context_refs: list[ContextRef] = Field(default_factory=list)
    expected_outputs: list[ExpectedOutput] = Field(default_factory=list)
    collaboration_context: CollaborationContext = Field(default_factory=CollaborationContext)


class ProducedArtifact(StrictModel):
    artifact_id: str | None = None
    artifact_type: str
    version: int = Field(default=1, ge=1)
    sha256: str = Field(min_length=64, max_length=64)
    schema_id: str | None = None
    schema_version: str = "1.0.0"
    content_uri: str


class WorkspaceChanges(StrictModel):
    modified_files: list[str] = Field(default_factory=list)
    tree_sha256: str | None = None


class UsageMetrics(StrictModel):
    prompt_tokens: int = Field(default=0, ge=0)
    cached_prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    duration_ms: int = Field(default=0, ge=0)


class HarnessMetadata(StrictModel):
    harness_name: str
    harness_commit: str | None = None
    session_id: str | None = None
    exit_code: int | None = None
    stderr_tail: str | None = None


class AgentExecutionResult(StrictModel):
    schema_version: str = "1.0.0"
    execution_id: str
    agent_id: AgentId
    status: ExecutionStatus
    reason_code: ReasonCode | None = None
    error_message: str | None = None
    produced_artifacts: list[ProducedArtifact] = Field(default_factory=list)
    collaboration_requests: list[CollaborationRequest] = Field(default_factory=list)
    collaboration_response: CollaborationResponse | None = None
    conflicts_detected: list[ConflictRecord] = Field(default_factory=list)
    workspace_changes: WorkspaceChanges = Field(default_factory=WorkspaceChanges)
    usage: UsageMetrics = Field(default_factory=UsageMetrics)
    harness_metadata: HarnessMetadata
    raw_output: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _validate_status_invariants(self) -> AgentExecutionResult:
        if self.status == ExecutionStatus.SUCCEEDED:
            if self.reason_code is not None:
                raise ValueError("reason_code must be None when status is SUCCEEDED")
        elif self.status == ExecutionStatus.NEEDS_COLLABORATION:
            if not self.collaboration_requests:
                raise ValueError("collaboration_requests must be non-empty when status is NEEDS_COLLABORATION")
        elif self.status in {ExecutionStatus.BLOCKED, ExecutionStatus.FAILED}:
            if self.reason_code is None:
                raise ValueError(f"reason_code is required when status is {self.status.value}")
            if not self.error_message:
                raise ValueError(f"error_message is required when status is {self.status.value}")
        return self
