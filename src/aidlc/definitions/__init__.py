"""YAML Source-of-Truth definitions package."""

from aidlc.definitions.loader import DuplicateKeyError, load_yaml_file_strict, load_yaml_strict
from aidlc.definitions.models import (
    AgentDefinition,
    ArtifactDefinition,
    GlobalDefinition,
    PhaseDefinition,
)
from aidlc.definitions.registry import DEFAULT_DEFINITIONS_DIR, DefinitionRegistry

__all__ = [
    "DEFAULT_DEFINITIONS_DIR",
    "AgentDefinition",
    "ArtifactDefinition",
    "DefinitionRegistry",
    "DuplicateKeyError",
    "GlobalDefinition",
    "PhaseDefinition",
    "load_yaml_file_strict",
    "load_yaml_strict",
]
