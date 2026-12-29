"""Static integrity validation rules (`INT-001` .. `INT-008`) for AI-DLC YAML definitions."""

from __future__ import annotations

from pathlib import Path

from aidlc.contracts.enums import AgentId, PhaseId
from aidlc.definitions.models import (
    AgentDefinition,
    ArtifactDefinition,
    GlobalDefinition,
    PhaseDefinition,
)


def validate_definitions_integrity(
    *,
    global_def: GlobalDefinition,
    phases: list[PhaseDefinition],
    agents: dict[AgentId, AgentDefinition],
    artifacts: dict[str, ArtifactDefinition],
    prompts_dir: Path,
) -> list[str]:
    """Run all static `INT-*` rules and return a list of violation descriptions."""
    violations: list[str] = []

    # INT-001: Exactly 4 specialized Agents
    expected_agents = set(AgentId)
    if set(agents.keys()) != expected_agents:
        violations.append(f"INT-001: Expected exactly 4 agents {sorted(expected_agents)}, got {sorted(agents.keys())}")

    # INT-002: Exactly 4 ordered Phases and ONLY Phase 01 has human_approval_gate=True
    ordered = sorted(phases, key=lambda p: p.order)
    if [p.phase_id for p in ordered] != [
        PhaseId.DISCOVERY,
        PhaseId.ARCHITECTURE,
        PhaseId.CONSTRUCTION,
        PhaseId.DELIVERY,
    ]:
        violations.append("INT-002: Phases must be ordered DISCOVERY -> ARCHITECTURE -> CONSTRUCTION -> DELIVERY")

    human_gate_phases = [p.phase_id for p in phases if p.human_approval_gate]
    if human_gate_phases != [PhaseId.DISCOVERY]:
        violations.append(
            f"INT-002: ONLY PHASE_01_DISCOVERY may have human_approval_gate=true; got {human_gate_phases}"
        )

    # INT-003: No Agent may hold any reserved authority in its capabilities
    reserved = set(global_def.reserved_authorities)
    for agent in agents.values():
        illegal = reserved & set(agent.capabilities)
        if illegal:
            violations.append(f"INT-003: Agent '{agent.agent_id}' holds reserved authority: {sorted(illegal)}")

    # INT-004: Every Agent prompt file (and global.md) must exist and be non-empty
    if not (prompts_dir / "global.md").is_file():
        violations.append("INT-004: Missing required prompts/global.md")
    for agent in agents.values():
        prompt_path = prompts_dir / agent.prompt_file
        if not prompt_path.is_file() or not prompt_path.read_text(encoding="utf-8").strip():
            violations.append(f"INT-004: Missing or empty prompt file '{agent.prompt_file}' for '{agent.agent_id}'")

    # INT-005: Artifact ownership uniqueness & consistency with Agent definitions
    claimed_by_agents: dict[str, AgentId] = {}
    for agent in agents.values():
        for key in agent.owned_artifacts:
            if key in claimed_by_agents:
                violations.append(
                    f"INT-005: Artifact '{key}' owned by multiple agents ({claimed_by_agents[key]}, {agent.agent_id})"
                )
            claimed_by_agents[key] = agent.agent_id
            if key not in artifacts:
                violations.append(f"INT-005: Agent '{agent.agent_id}' owns unknown artifact '{key}'")
            elif artifacts[key].owner_agent != agent.agent_id.value:
                violations.append(
                    f"INT-005: Ownership mismatch for '{key}': catalog='{artifacts[key].owner_agent}' "
                    f"vs agent='{agent.agent_id.value}'"
                )

    # INT-006: Phase required_artifacts must all exist in catalog
    for phase in phases:
        for key in phase.required_artifacts:
            if key not in artifacts:
                violations.append(f"INT-006: Phase '{phase.phase_id}' requires unknown artifact '{key}'")

    # INT-007: Artifact dependency graph must reference known artifacts and be strictly acyclic
    for art in artifacts.values():
        for dep in art.dependencies:
            if dep not in artifacts:
                violations.append(f"INT-007: Artifact '{art.artifact_key}' depends on unknown artifact '{dep}'")
    cycle = _find_dependency_cycle(artifacts)
    if cycle:
        violations.append(f"INT-007: Cyclic artifact dependency detected: {' -> '.join(cycle)}")

    # INT-008: Hard workspace boundary — QA cannot write src/, Dev cannot write tests/qa/
    if AgentId.QA in agents and any(p.startswith("src") for p in agents[AgentId.QA].allowed_write_paths):
        violations.append("INT-008: qa-agent must never have write access to src/")
    if AgentId.DEV in agents and any("tests/qa" in p for p in agents[AgentId.DEV].allowed_write_paths):
        violations.append("INT-008: dev-agent must never have write access to tests/qa/")
    if AgentId.PRODUCT in agents and agents[AgentId.PRODUCT].workspace_access_mode != "none":
        violations.append("INT-008: product-agent must have workspace_access_mode='none'")

    return violations


def _find_dependency_cycle(artifacts: dict[str, ArtifactDefinition]) -> list[str] | None:
    visiting: set[str] = set()
    visited: set[str] = set()
    stack: list[str] = []

    def dfs(node: str) -> list[str] | None:
        visiting.add(node)
        stack.append(node)
        art = artifacts.get(node)
        if art is not None:
            for dep in art.dependencies:
                if dep in visiting:
                    idx = stack.index(dep)
                    return [*stack[idx:], dep]
                if dep not in visited and dep in artifacts:
                    found = dfs(dep)
                    if found:
                        return found
        stack.pop()
        visiting.remove(node)
        visited.add(node)
        return None

    for key in sorted(artifacts):
        if key not in visited:
            found = dfs(key)
            if found:
                return found
    return None
