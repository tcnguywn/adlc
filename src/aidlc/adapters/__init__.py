"""Unified AI-DLC adapter exports (vendor harness bridges + in-process LLM runtime driver)."""

from aidlc.adapters.cordis_patch import build_cordis_patch_entries, write_cordis_patch
from aidlc.adapters.deepseek_adapter import DeepSeekHarnessAdapter, is_supported_node_version, parse_node_version
from aidlc.adapters.fixture_adapter import FixtureHarnessAdapter
from aidlc.adapters.llm_adapter import DirectLLMHarnessAdapter
from aidlc.adapters.ndjson_parser import ParsedHeadlessStream, classify_error_reason, extract_execution_summary
from aidlc.adapters.prompt_assembler import AssembledPrompt, PromptAssembler
from aidlc.adapters.protocol import HarnessAdapter, HarnessCapabilities, HeartbeatCallback, HeartbeatProgress
from aidlc.adapters.runtime import EndpointConfig, ModelRuntimeDriver
from aidlc.adapters.skill_loader import SkillCatalog, SkillMetadata

__all__ = [
    "AssembledPrompt",
    "DeepSeekHarnessAdapter",
    "DirectLLMHarnessAdapter",
    "EndpointConfig",
    "FixtureHarnessAdapter",
    "HarnessAdapter",
    "HarnessCapabilities",
    "HeartbeatCallback",
    "HeartbeatProgress",
    "ModelRuntimeDriver",
    "ParsedHeadlessStream",
    "PromptAssembler",
    "SkillCatalog",
    "SkillMetadata",
    "build_cordis_patch_entries",
    "classify_error_reason",
    "extract_execution_summary",
    "is_supported_node_version",
    "parse_node_version",
    "write_cordis_patch",
]
