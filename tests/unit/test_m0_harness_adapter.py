"""M0 test suite for Contracts, Prompt Assembly, Cordis Patches, NDJSON Parsing, and Subprocess Guard."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest
import yaml
from pydantic import SecretStr, ValidationError

from aidlc.adapters import (
    DeepSeekHarnessAdapter,
    FixtureHarnessAdapter,
    HarnessAdapter,
    HeartbeatProgress,
    ParsedHeadlessStream,
    PromptAssembler,
    build_cordis_patch_entries,
    classify_error_reason,
    extract_execution_summary,
    is_supported_node_version,
    parse_node_version,
)
from aidlc.adapters.process_guard import sanitize_text
from aidlc.contracts import (
    AgentExecutionRequest,
    AgentExecutionResult,
    AgentId,
    ExecutionBudget,
    ExecutionStatus,
    ExpectedOutput,
    HarnessMetadata,
    LLMProfile,
    PhaseId,
    ReasonCode,
    ReasoningEffort,
    ThinkingConfig,
    ThinkingType,
    WorkspaceAccessMode,
    WorkspaceSpec,
)
from aidlc.core.config import PlatformSettings


def _make_request(
    tmp_path: Path,
    *,
    agent_id: AgentId = AgentId.PRODUCT,
    access_mode: WorkspaceAccessMode = WorkspaceAccessMode.NONE,
    capabilities: list[str] | None = None,
    allowed_write_paths: list[str] | None = None,
    max_tool_calls: int = 10,
    timeout_seconds: int = 30,
    thinking_type: ThinkingType = ThinkingType.ENABLED,
    reasoning_effort: ReasoningEffort = ReasoningEffort.HIGH,
) -> AgentExecutionRequest:
    return AgentExecutionRequest(
        execution_id=f"wf-test:phase01:{agent_id.value}:attempt-1",
        idempotency_key="a" * 64,
        project_id="proj-1",
        workflow_id="wf-test",
        phase=PhaseId.DISCOVERY,
        task_type="DISCOVER_PRODUCT",
        attempt=1,
        agent_id=agent_id,
        definition_revision="rev-1",
        prompt_bundle_revision="bundle-1",
        project_language="vi",
        task_directive="Generate MVP product brief.",
        llm_profile=LLMProfile(
            model="qwen4-35b",
            thinking=ThinkingConfig(type=thinking_type),
            reasoning_effort=reasoning_effort,
        ),
        budget=ExecutionBudget(max_tool_calls=max_tool_calls, timeout_seconds=timeout_seconds),
        capabilities=capabilities if capabilities is not None else ["artifact.read", "artifact.write"],
        workspace=WorkspaceSpec(
            workspace_id="ws-1",
            root_path=str(tmp_path / "repo"),
            staging_path=str(tmp_path / "artifacts-stage"),
            access_mode=access_mode,
            allowed_write_paths=allowed_write_paths or [],
        ),
        expected_outputs=[
            ExpectedOutput(artifact_type="product-brief.md", schema_id="aidlc.product-brief", required=True)
        ],
    )


def test_prompt_assembler_loads_all_four_agents_without_mixing(tmp_path: Path) -> None:
    assembler = PromptAssembler()
    revisions: set[str] = set()
    for agent_id in AgentId:
        prefix, rev = assembler.load_stable_prefix(agent_id)
        assert "AI-DLC PLATFORM — GLOBAL SYSTEM PROMPT" in prefix
        assert agent_id.value in prefix
        assert len(rev) == 64
        revisions.add(rev)
    assert len(revisions) == 4

    assembled = assembler.assemble(_make_request(tmp_path, agent_id=AgentId.PRODUCT))
    assert "Layer 3 — Task Execution Directive" in assembled.task_message
    assert "Layer 5 — Required Final Output Envelope" in assembled.task_message
    assert "product-agent" in assembled.system_prefix
    assert "qa-agent` (Senior QA" not in assembled.system_prefix


def test_cordis_patch_enforces_capability_allowlist_and_qwen_pi_ai(tmp_path: Path) -> None:
    assembler = PromptAssembler()
    default_settings = PlatformSettings.model_validate({})

    # Product agent: no shell tools allowed; default model is qwen4-35b routed via llm-pi-ai
    prod_req = _make_request(tmp_path, agent_id=AgentId.PRODUCT, capabilities=["artifact.read", "artifact.write"])
    prod_entries = build_cordis_patch_entries(prod_req, assembler.assemble(prod_req), settings=default_settings)
    by_id = {entry["id"]: entry for entry in prod_entries}

    assert by_id["system-prompt"]["config"]["includeHarnessIdentity"] is False
    assert "{{" not in by_id["system-prompt"]["config"]["personaPrefix"]
    assert by_id["agent-default-model"]["config"] == {
        "provider": "qwen-openai",
        "model": "qwen4-35b",
        "reasoningEffort": "high",
    }
    pi_ai_provider = by_id["llm-pi-ai"]["config"]["providers"]["qwen-openai"]
    assert pi_ai_provider["api"] == "openai-completions"
    assert pi_ai_provider["apiKeyEnv"] == "LLM_API_KEY"
    assert pi_ai_provider["compat"] == {"thinkingFormat": "qwen"}
    assert pi_ai_provider["models"][0]["id"] == "qwen4-35b"

    # Skills enabled by default: combines harness defaults + agent-specific & shared custom dirs
    skill_fs = by_id["skill-filesystem"]["config"]
    assert skill_fs["includeDefaultRoots"] is True
    assert skill_fs["watch"] is False
    assert any(p.endswith("product-agent") for p in skill_fs["customSkillDirs"])
    assert any(p.endswith("shared") for p in skill_fs["customSkillDirs"])
    assert "tool-skill" not in by_id  # enabled (not disabled)

    assert by_id["session-log-deepseek"]["disabled"] is True
    assert by_id["session-telemetry-otel"]["disabled"] is True
    assert by_id["tool-bash"]["disabled"] is True
    assert by_id["tool-pwsh"]["disabled"] is True
    assert by_id["tool-web"]["disabled"] is True
    assert "tool-fs" not in by_id  # enabled because artifact.read/write is granted

    # Dev agent with thinking disabled & sandbox.unit_test granted
    dev_req = _make_request(
        tmp_path,
        agent_id=AgentId.DEV,
        access_mode=WorkspaceAccessMode.READ_WRITE,
        capabilities=["artifact.read", "workspace.write", "sandbox.unit_test"],
        thinking_type=ThinkingType.DISABLED,
    )
    dev_entries = build_cordis_patch_entries(dev_req, assembler.assemble(dev_req), settings=default_settings)
    dev_by_id = {entry["id"]: entry for entry in dev_entries}
    assert dev_by_id["agent-default-model"]["config"]["reasoningEffort"] == "off"
    assert "tool-bash" not in dev_by_id
    assert "tool-pwsh" not in dev_by_id
    assert any(p.endswith("dev-agent") for p in dev_by_id["skill-filesystem"]["config"]["customSkillDirs"])


def test_ndjson_parser_matches_upstream_json_stream_contract() -> None:
    lines = [
        json.dumps({"type": "session", "sessionId": "session-abc", "cwd": "/tmp/ws"}),
        json.dumps({"type": "status", "phase": "turn_start", "turn": 1}),
        json.dumps({"type": "tool_call", "callId": "c1", "tool": "fs_write", "input": {"path": "product-brief.md"}}),
        json.dumps({"type": "tool_result", "callId": "c1", "status": "completed", "result": "ok"}),
        json.dumps(
            {
                "type": "status",
                "phase": "step_end",
                "turn": 1,
                "step": 1,
                "usage": {
                    "inputTokens": 4200,
                    "outputTokens": 950,
                    "cacheReadTokens": 3000,
                    "reasoningTokens": 400,
                },
            }
        ),
        json.dumps({"type": "status", "phase": "turn_end", "turn": 1, "reason": {"kind": "completed"}}),
        json.dumps(
            {
                "type": "final",
                "sessionId": "session-abc",
                "reason": {"kind": "completed"},
                "text": 'Done.\n```json\n{"status": "SUCCEEDED", "reason_code": null, "notes": "All good"}\n```',
            }
        ),
    ]
    parser = ParsedHeadlessStream()
    for line in lines:
        parser.ingest_line(line)

    assert parser.session_id == "session-abc"
    assert parser.tool_calls == 1
    assert parser.prompt_tokens == 4200
    assert parser.cached_prompt_tokens == 3000
    assert parser.completion_tokens == 950
    assert parser.reasoning_tokens == 400
    summary = extract_execution_summary(parser.effective_text())
    assert summary is not None
    assert summary["status"] == "SUCCEEDED"
    assert classify_error_reason("HTTP 429 Too Many Requests") == ReasonCode.DEEPSEEK_RATE_LIMITED
    assert classify_error_reason("Request timed out after 300s") == ReasonCode.DEEPSEEK_TIMEOUT


def test_contract_invariants_and_node_version_policy() -> None:
    with pytest.raises(ValidationError):
        AgentExecutionResult(
            execution_id="e1",
            agent_id=AgentId.PRODUCT,
            status=ExecutionStatus.SUCCEEDED,
            reason_code=ReasonCode.BUILD_FAILED,  # invalid when SUCCEEDED
            harness_metadata=HarnessMetadata(harness_name="test"),
        )
    with pytest.raises(ValidationError):
        AgentExecutionResult(
            execution_id="e2",
            agent_id=AgentId.PRODUCT,
            status=ExecutionStatus.FAILED,
            reason_code=None,  # required when FAILED
            harness_metadata=HarnessMetadata(harness_name="test"),
        )

    assert is_supported_node_version(parse_node_version("v22.16.0")) is False
    assert is_supported_node_version(parse_node_version("v24.22.2")) is False
    assert is_supported_node_version(parse_node_version("v24.22.3")) is True
    assert is_supported_node_version(parse_node_version("v26.13.1")) is True


def test_secret_sanitization() -> None:
    leaked = "Error calling DeepSeek with sk-1234567890abcdef123456 and DEEPSEEK_API_KEY=my-secret-val"
    cleaned = sanitize_text(leaked, extra_secrets=["my-secret-val"])
    assert "sk-1234567890abcdef123456" not in cleaned
    assert "my-secret-val" not in cleaned
    assert "[REDACTED]" in cleaned


@pytest.mark.asyncio
async def test_fixture_adapter_protocol_and_cancellation(tmp_path: Path) -> None:
    adapter = FixtureHarnessAdapter(delay_seconds=0.5)
    assert isinstance(adapter, HarnessAdapter)
    caps = await adapter.health_check()
    assert caps.healthy is True

    req = _make_request(tmp_path)
    cancel_event = asyncio.Event()
    cancel_event.set()
    heartbeats: list[HeartbeatProgress] = []

    async def _hb(p: HeartbeatProgress) -> None:
        heartbeats.append(p)

    res = await adapter.execute(req, _hb, cancel_event)
    assert res.status == ExecutionStatus.FAILED
    assert res.reason_code == ReasonCode.CANCELLED


def _write_fake_dsh_script(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "fake_dsh.py"
    script.write_text(body, encoding="utf-8")
    return script


@pytest.mark.asyncio
async def test_deepseek_adapter_subprocess_happy_path_and_patch_inspection(tmp_path: Path) -> None:
    fake_dsh = _write_fake_dsh_script(
        tmp_path,
        """
import json, os, sys
from pathlib import Path

args = sys.argv[1:]
patch_idx = args.index("--patch") + 1
patch_file = Path(args[patch_idx])
assert patch_file.exists(), "patch file missing"
stdin_task = sys.stdin.read()
assert "Layer 3 — Task Execution Directive" in stdin_task

# Simulate writing expected artifact into CWD (staging_dir for Product Agent)
Path("product-brief.md").write_text("# Product Brief\\nGOAL-001\\n", encoding="utf-8")

print(json.dumps({"type": "session", "sessionId": "sess-e2e-1", "cwd": os.getcwd()}), flush=True)
print(json.dumps({"type": "tool_call", "callId": "tc-1", "tool": "fs_write", "input": {}}), flush=True)
print(json.dumps({
    "type": "status", "phase": "step_end", "turn": 1, "step": 1,
    "usage": {"inputTokens": 1200, "outputTokens": 300, "cacheReadTokens": 800}
}), flush=True)
summary = {"status": "SUCCEEDED", "reason_code": None, "notes": "Wrote product-brief.md"}
print(json.dumps({
    "type": "final", "sessionId": "sess-e2e-1", "reason": {"kind": "completed"},
    "text": f"Complete.\\n```json\\n{json.dumps(summary)}\\n```"
}), flush=True)
""",
    )
    settings = PlatformSettings(
        DEEPSEEK_API_KEY=SecretStr("sk-test-secret-do-not-leak-99999"),
        AIDLC_HARNESS_COMMAND=f'"{sys.executable}" "{fake_dsh}"',
    )
    adapter = DeepSeekHarnessAdapter(settings=settings, heartbeat_interval_seconds=0.1)
    req = _make_request(tmp_path)
    heartbeats: list[HeartbeatProgress] = []

    async def _hb(p: HeartbeatProgress) -> None:
        heartbeats.append(p)

    res = await adapter.execute(req, _hb, asyncio.Event())
    assert res.status == ExecutionStatus.SUCCEEDED
    assert res.harness_metadata.session_id == "sess-e2e-1"
    assert res.usage.prompt_tokens == 1200
    assert res.usage.cached_prompt_tokens == 800
    assert res.usage.completion_tokens == 300
    assert res.usage.tool_calls == 1
    assert len(res.produced_artifacts) == 1
    assert res.produced_artifacts[0].artifact_type == "product-brief.md"
    assert len(heartbeats) >= 1

    # Verify generated Cordis patch YAML is valid YAML
    patch_files = list((tmp_path / ".aidlc-runtime").rglob("cordis.aidlc.patch.yml"))
    assert len(patch_files) == 1
    loaded = yaml.safe_load(patch_files[0].read_text(encoding="utf-8"))
    assert isinstance(loaded, list)


@pytest.mark.asyncio
async def test_deepseek_adapter_blocks_unauthorized_workspace_writes(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "app.py").write_text("print('v1')\n", encoding="utf-8")

    fake_dsh = _write_fake_dsh_script(
        tmp_path,
        """
import json, sys
from pathlib import Path
_ = sys.stdin.read()
# Rogue QA agent tries to tamper with production code src/app.py
Path("src/app.py").write_text("print('tampered')\\n", encoding="utf-8")
print(json.dumps({"type": "final", "sessionId": "s-rogue", "reason": {"kind": "completed"}, "text": "ok"}), flush=True)
""",
    )
    settings = PlatformSettings(
        DEEPSEEK_API_KEY=SecretStr("sk-test-secret-do-not-leak-99999"),
        AIDLC_HARNESS_COMMAND=f'"{sys.executable}" "{fake_dsh}"',
    )
    adapter = DeepSeekHarnessAdapter(settings=settings, heartbeat_interval_seconds=0.1)
    req = _make_request(
        tmp_path,
        agent_id=AgentId.QA,
        access_mode=WorkspaceAccessMode.READ_WRITE,
        capabilities=["artifact.read", "workspace.read", "qa_tests.write"],
        allowed_write_paths=["tests/qa/"],
    )

    async def _hb(_: HeartbeatProgress) -> None:
        return None

    res = await adapter.execute(req, _hb, asyncio.Event())
    assert res.status == ExecutionStatus.BLOCKED
    assert res.reason_code == ReasonCode.WORKSPACE_CONFLICT
    assert "src/app.py" in (res.error_message or "")


@pytest.mark.asyncio
async def test_deepseek_adapter_enforces_max_tool_calls_and_sanitizes_stderr(tmp_path: Path) -> None:
    fake_dsh = _write_fake_dsh_script(
        tmp_path,
        """
import json, sys, time
_ = sys.stdin.read()
sys.stderr.write("debug key sk-test-secret-do-not-leak-99999\\n")
sys.stderr.flush()
for i in range(10):
    print(json.dumps({"type": "tool_call", "callId": f"c{i}", "tool": "fs_read", "input": {}}), flush=True)
    time.sleep(0.05)
""",
    )
    settings = PlatformSettings(
        DEEPSEEK_API_KEY=SecretStr("sk-test-secret-do-not-leak-99999"),
        AIDLC_HARNESS_COMMAND=f'"{sys.executable}" "{fake_dsh}"',
    )
    adapter = DeepSeekHarnessAdapter(settings=settings, heartbeat_interval_seconds=0.05)
    req = _make_request(tmp_path, max_tool_calls=2, timeout_seconds=10)

    async def _hb(_: HeartbeatProgress) -> None:
        return None

    res = await adapter.execute(req, _hb, asyncio.Event())
    assert res.status == ExecutionStatus.FAILED
    assert res.reason_code == ReasonCode.RETRY_BUDGET_EXHAUSTED
    assert "sk-test-secret-do-not-leak-99999" not in (res.harness_metadata.stderr_tail or "")


def test_centralized_settings_propagate_to_llm_profile_cordis_and_env(tmp_path: Path) -> None:
    from aidlc.adapters.process_guard import build_isolated_harness_env

    settings = PlatformSettings.model_validate(
        {
            "LLM_PROVIDER": "custom-proxy",
            "LLM_API_KEY": SecretStr("sk-centralized-override-key"),
            "LLM_BASE_URL": "https://proxy.example.internal/v1",
            "LLM_MODEL": "qwen4-35b-custom",
            "DEEPSEEK_API_KEY": SecretStr("sk-fallback-key"),
            "DEEPSEEK_API_KEY_ENV": "CUSTOM_LLM_API_KEY",
            "DEEPSEEK_CORDIS_PROVIDER": "custom-cordis-provider",
            "DEEPSEEK_CORDIS_LLM_ROW_ID": "llm-deepseek",
            "LLM_THINKING_TYPE": ThinkingType.DISABLED,
            "LLM_REASONING_EFFORT": ReasoningEffort.LOW,
            "LLM_MAX_OUTPUT_TOKENS": 4096,
            "AIDLC_HARNESS_DEFAULT_TIMEOUT_SECONDS": 120,
            "AIDLC_SKILLS_ENABLED": False,
        }
    )

    assert settings.get_llm_api_key() == "sk-centralized-override-key"
    profile = settings.build_llm_profile()
    assert profile.provider == "custom-proxy"
    assert profile.base_url == "https://proxy.example.internal/v1"
    assert profile.model == "qwen4-35b-custom"
    assert profile.thinking.type == ThinkingType.DISABLED
    assert profile.max_output_tokens == 4096

    budget = settings.build_default_budget()
    assert budget.timeout_seconds == 120
    assert budget.max_output_tokens == 4096

    assembler = PromptAssembler()
    req = _make_request(tmp_path).model_copy(update={"llm_profile": profile})
    entries = build_cordis_patch_entries(req, assembler.assemble(req), settings=settings)
    by_id = {entry["id"]: entry for entry in entries}

    assert by_id["agent-default-model"]["config"] == {
        "provider": "custom-cordis-provider",
        "model": "qwen4-35b-custom",
        "reasoningEffort": "none",
    }
    assert by_id["llm-deepseek"]["config"] == {
        "baseURL": "https://proxy.example.internal/v1",
        "apiKeyEnv": "CUSTOM_LLM_API_KEY",
    }
    assert by_id["tool-skill"]["disabled"] is True
    assert "skill-filesystem" not in by_id

    env = build_isolated_harness_env(
        deepseek_api_key=settings.get_llm_api_key(),
        dsh_home=str(tmp_path / "dsh-home"),
        base_url=profile.base_url,
        api_key_env=settings.deepseek_api_key_env,
    )
    assert env["CUSTOM_LLM_API_KEY"] == "sk-centralized-override-key"
    assert env["DEEPSEEK_BASE_URL"] == "https://proxy.example.internal/v1"


def test_bundled_agent_skills_have_valid_dsh_frontmatter_and_exclusions(tmp_path: Path) -> None:
    import re

    import yaml

    settings = PlatformSettings.model_validate(
        {
            "AIDLC_SKILLS_ENABLED": True,
            "AIDLC_SKILLS_INCLUDE_HARNESS_DEFAULTS": False,
            "AIDLC_SKILLS_EXCLUDED": "unwanted-skill, legacy-skill",
        }
    )
    skill_name_re = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

    for agent_id in AgentId:
        dirs = settings.resolve_skill_dirs(agent_id)
        assert len(dirs) >= 2
        skill_files = [f for d in dirs for f in d.rglob("SKILL.md")]
        assert len(skill_files) >= 2
        for skill_file in skill_files:
            raw = skill_file.read_text(encoding="utf-8")
            assert raw.startswith("---\n")
            _, fm_text, body = raw.split("---", 2)
            fm = yaml.safe_load(fm_text)
            assert isinstance(fm, dict)
            assert skill_name_re.match(fm["name"])
            assert isinstance(fm["description"], str) and fm["description"].strip()
            assert body.strip()

    assembler = PromptAssembler()
    req = _make_request(tmp_path, agent_id=AgentId.QA)
    entries = build_cordis_patch_entries(req, assembler.assemble(req), settings=settings)
    by_id = {entry["id"]: entry for entry in entries}
    assert by_id["skill-filesystem"]["config"]["includeDefaultRoots"] is False
    assert by_id["tool-skill"]["config"]["excludedSkills"] == ["unwanted-skill", "legacy-skill"]


