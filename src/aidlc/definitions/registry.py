"""DefinitionRegistry: loads, validates (`INT-*`), and hashes the YAML Source of Truth."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from aidlc.contracts.enums import AgentId, PhaseId
from aidlc.core.exceptions import DefinitionIntegrityError
from aidlc.definitions.integrity import validate_definitions_integrity
from aidlc.definitions.loader import load_yaml_file_strict
from aidlc.definitions.models import (
    AgentDefinition,
    ArtifactDefinition,
    ArtifactsCatalogFile,
    GlobalDefinition,
    PhaseDefinition,
    PhasesFile,
)

DEFAULT_DEFINITIONS_DIR = Path(__file__).resolve().parent / "data"


@dataclass(frozen=True)
class DefinitionRegistry:
    global_def: GlobalDefinition
    phases: dict[PhaseId, PhaseDefinition]
    agents: dict[AgentId, AgentDefinition]
    artifacts: dict[str, ArtifactDefinition]
    definition_revision: str
    data_dir: Path

    @classmethod
    def load(cls, data_dir: Path | None = None) -> DefinitionRegistry:
        root = (data_dir or DEFAULT_DEFINITIONS_DIR).resolve()

        global_def = GlobalDefinition.model_validate(load_yaml_file_strict(root / "global.yaml"))
        phases_file = PhasesFile.model_validate(load_yaml_file_strict(root / "phases.yaml"))
        phases_map = {p.phase_id: p for p in phases_file.phases}

        agents_dir = root / "agents"
        agents_map: dict[AgentId, AgentDefinition] = {}
        for yaml_file in sorted(agents_dir.glob("*.yaml")):
            agent_def = AgentDefinition.model_validate(load_yaml_file_strict(yaml_file))
            agents_map[agent_def.agent_id] = agent_def

        catalog_file = ArtifactsCatalogFile.model_validate(load_yaml_file_strict(root / "artifacts" / "catalog.yaml"))
        artifacts_map: dict[str, ArtifactDefinition] = {}
        for art in catalog_file.artifacts:
            if art.artifact_key in artifacts_map:
                raise DefinitionIntegrityError([f"Duplicate artifact_key in catalog: {art.artifact_key}"])
            artifacts_map[art.artifact_key] = art

        violations = validate_definitions_integrity(
            global_def=global_def,
            phases=phases_file.phases,
            agents=agents_map,
            artifacts=artifacts_map,
            prompts_dir=root / "prompts",
        )
        if violations:
            raise DefinitionIntegrityError(violations)

        revision = _compute_directory_sha256(root)
        return cls(
            global_def=global_def,
            phases=phases_map,
            agents=agents_map,
            artifacts=artifacts_map,
            definition_revision=revision,
            data_dir=root,
        )

    def get_agent(self, agent_id: AgentId) -> AgentDefinition:
        return self.agents[agent_id]

    def get_artifact(self, artifact_key: str) -> ArtifactDefinition:
        return self.artifacts[artifact_key]

    def get_phase(self, phase_id: PhaseId) -> PhaseDefinition:
        return self.phases[phase_id]


def _compute_directory_sha256(root: Path) -> str:
    hasher = hashlib.sha256()
    for file_path in sorted(root.rglob("*")):
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(root).as_posix()
        hasher.update(rel.encode())
        hasher.update(b"\x00")
        hasher.update(file_path.read_bytes())
        hasher.update(b"\x00")
    return hasher.hexdigest()
