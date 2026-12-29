"""Harness adapter public exports."""

from aidlc.harness.cordis_patch import build_cordis_patch_entries, write_cordis_patch
from aidlc.harness.deepseek_adapter import DeepSeekHarnessAdapter, is_supported_node_version, parse_node_version
from aidlc.harness.fixture_adapter import FixtureHarnessAdapter
from aidlc.harness.ndjson_parser import ParsedHeadlessStream, classify_error_reason, extract_execution_summary
from aidlc.harness.prompt_assembler import AssembledPrompt, PromptAssembler
from aidlc.harness.protocol import HarnessAdapter, HarnessCapabilities, HeartbeatCallback, HeartbeatProgress

__all__ = [
    "AssembledPrompt",
    "DeepSeekHarnessAdapter",
    "FixtureHarnessAdapter",
    "HarnessAdapter",
    "HarnessCapabilities",
    "HeartbeatCallback",
    "HeartbeatProgress",
    "ParsedHeadlessStream",
    "PromptAssembler",
    "build_cordis_patch_entries",
    "classify_error_reason",
    "extract_execution_summary",
    "is_supported_node_version",
    "parse_node_version",
    "write_cordis_patch",
]
