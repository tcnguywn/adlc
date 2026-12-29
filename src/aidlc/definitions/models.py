"""Strict Pydantic models for YAML Source-of-Truth platform definitions."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from aidlc.contracts.enums import AgentId, LoadingPolicy, PhaseId, ReasoningEffort, ThinkingType


class StrictDefModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BudgetConfig(StrictDefModel):
    max_validation_attempts_per_phase: int = Field(ge=1, le=10)
    max_requirement_revisions: int = Field(ge=1, le=10)
    max_collaborations_per_phase: int = Field(ge=1, le=10)
    max_collaboration_hops: int = Field(ge=1, le=1)
    max_questions_per_collaboration: int = Field(ge=1, le=10)
    max_dev_fix_attempts_per_cycle: int = Field(ge=1, le=10)
    max_dev_qa_cycles: int = Field(ge=1, le=10)
    max_dev_qa_cycles_hard_cap: int = Field(ge=1, le=10)


class DefaultLLMDef(StrictDefModel):
    provider: Literal["deepseek"]
    base_url: str
    model: str
    thinking_type: ThinkingType
    reasoning_effort: ReasoningEffort
    max_output_tokens: int = Field(ge=256)


class GlobalDefinition(StrictDefModel):
    schema_version: str
    platform_name: str
    reserved_authorities: list[str] = Field(min_length=1)
    budgets: BudgetConfig
    artifact_statuses: list[str] = Field(min_length=1)
    conflict_precedence: list[str] = Field(min_length=1)
    default_llm: DefaultLLMDef


class PhaseDefinition(StrictDefModel):
    phase_id: PhaseId
    name: str
    order: int = Field(ge=1, le=4)
    primary_agents: list[AgentId]
    human_approval_gate: bool
    deterministic_validation_gate: bool
    required_artifacts: list[str]


class PhasesFile(StrictDefModel):
    schema_version: str
    phases: list[PhaseDefinition] = Field(min_length=4, max_length=4)


class AgentLLMDefaults(StrictDefModel):
    model: str
    thinking_type: ThinkingType
    reasoning_effort: ReasoningEffort
    max_output_tokens: int = Field(ge=256)


class AgentDefinition(StrictDefModel):
    schema_version: str
    agent_id: AgentId
    display_name: str
    primary_phase: PhaseId
    prompt_file: str
    workspace_access_mode: Literal["none", "read_only", "read_write"]
    allowed_write_paths: list[str]
    capabilities: list[str] = Field(min_length=1)
    owned_artifacts: list[str] = Field(min_length=1)
    llm_defaults: AgentLLMDefaults


class ArtifactDefinition(StrictDefModel):
    artifact_key: str
    artifact_type: str
    owner_agent: str
    phase: PhaseId
    format: Literal["markdown", "openapi_yaml", "json"]
    schema_id: str
    schema_version: str
    default_loading_policy: LoadingPolicy
    id_prefixes: list[str] = Field(default_factory=list)
    required_sections: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)


class ArtifactsCatalogFile(StrictDefModel):
    schema_version: str
    artifacts: list[ArtifactDefinition] = Field(min_length=1)
