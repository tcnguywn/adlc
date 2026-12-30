"""AI-DLC Platform CLI (`aidlc`)."""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

import typer

from aidlc.adapters import (
    DeepSeekHarnessAdapter,
    DirectLLMHarnessAdapter,
    FixtureHarnessAdapter,
    HarnessAdapter,
    HeartbeatProgress,
    PromptAssembler,
)
from aidlc.contracts import (
    AgentExecutionRequest,
    AgentId,
    ExecutionBudget,
    ExpectedOutput,
    PhaseId,
    WorkspaceAccessMode,
    WorkspaceSpec,
)
from aidlc.core.config import PlatformSettings
from aidlc.definitions import DefinitionRegistry

app = typer.Typer(help="AI-DLC Platform CLI — Harness PoC, Prompt Inspection & Workflow Tools")
harness_app = typer.Typer(help="DeepSeek Harness adapter health & PoC commands")
prompts_app = typer.Typer(help="System Prompt bundle inspection commands")
definitions_app = typer.Typer(help="YAML Source-of-Truth definitions validation commands")
app.add_typer(harness_app, name="harness")
app.add_typer(prompts_app, name="prompts")
app.add_typer(definitions_app, name="definitions")


@definitions_app.command("validate")
def validate_definitions() -> None:
    """Validate all YAML definitions against strict schemas and INT-* integrity rules."""
    registry = DefinitionRegistry.load()
    typer.echo(
        json.dumps(
            {
                "valid": True,
                "definition_revision": registry.definition_revision,
                "phases": [p.value for p in registry.phases],
                "agents": [a.value for a in registry.agents],
                "artifacts_count": len(registry.artifacts),
            },
            indent=2,
        )
    )


@prompts_app.command("inspect")
def inspect_prompts() -> None:
    """Print SHA-256 prompt_bundle_revision and sizes for all 4 specialized Agents."""
    assembler = PromptAssembler()
    rows = []
    for agent_id in AgentId:
        prefix, rev = assembler.load_stable_prefix(agent_id)
        rows.append(
            {
                "agent_id": agent_id.value,
                "prompt_bundle_revision": rev,
                "chars": len(prefix),
                "lines": prefix.count("\n") + 1,
            }
        )
    typer.echo(json.dumps(rows, indent=2))


@harness_app.command("health")
def harness_health(
    mode: str | None = typer.Option(None, help="Adapter mode: 'direct' (in-process LLM), 'live' (dsh), or 'fixture'."),
) -> None:
    """Verify local runtime prerequisites for the configured HarnessAdapter."""
    settings = PlatformSettings()
    active_mode = (mode or settings.harness_mode).strip().lower()
    adapter: HarnessAdapter = (
        DirectLLMHarnessAdapter(settings)
        if active_mode == "direct"
        else (FixtureHarnessAdapter() if active_mode == "fixture" else DeepSeekHarnessAdapter(settings))
    )
    caps = asyncio.run(adapter.health_check())
    typer.echo(caps.model_dump_json(indent=2))
    if not caps.healthy:
        raise typer.Exit(code=1)


@harness_app.command("poc")
def harness_poc(
    mode: str = typer.Option(
        "fixture",
        help="Execution mode: 'direct' (in-process Gemini/Qwen/OpenAI API), 'fixture' (offline), or 'live' (dsh CLI).",
    ),
    idea: str = typer.Option(
        "Build a minimal Todo REST API with user login.",
        help="Sample MVP idea for Product Agent.",
    ),
    timeout: int = typer.Option(180, help="Execution timeout in seconds."),
) -> None:
    """Run the M0 single-task Product Agent PoC through HarnessAdapter."""
    settings = PlatformSettings()
    assembler = PromptAssembler()
    _, prompt_rev = assembler.load_stable_prefix(AgentId.PRODUCT)

    with tempfile.TemporaryDirectory(prefix="aidlc-m0-poc-") as tmp:
        tmp_path = Path(tmp)
        req = AgentExecutionRequest(
            execution_id="poc-m0:phase01:product:attempt-1",
            idempotency_key="0" * 64,
            project_id="proj-poc-m0",
            workflow_id="wf-poc-m0",
            phase=PhaseId.DISCOVERY,
            task_type="DISCOVER_PRODUCT",
            attempt=1,
            agent_id=AgentId.PRODUCT,
            definition_revision="m0-poc",
            prompt_bundle_revision=prompt_rev,
            project_language="vi",
            task_directive=f"Produce a concise MVP product-brief.md for this idea: {idea}",
            llm_profile=settings.build_llm_profile(),
            budget=ExecutionBudget(max_tool_calls=15, timeout_seconds=timeout),
            capabilities=["artifact.read", "artifact.write"],
            workspace=WorkspaceSpec(
                workspace_id="ws-poc-m0",
                root_path=str(tmp_path / "repo"),
                staging_path=str(tmp_path / "artifacts-stage"),
                access_mode=WorkspaceAccessMode.NONE,
                allowed_write_paths=[],
            ),
            expected_outputs=[
                ExpectedOutput(artifact_type="product-brief.md", schema_id="aidlc.product-brief", required=True)
            ],
        )

        normalized_mode = mode.strip().lower()
        adapter: HarnessAdapter = (
            DirectLLMHarnessAdapter(settings)
            if normalized_mode == "direct"
            else (DeepSeekHarnessAdapter(settings) if normalized_mode == "live" else FixtureHarnessAdapter())
        )
        heartbeats: list[dict[str, object]] = []

        async def _on_hb(progress: HeartbeatProgress) -> None:
            heartbeats.append(progress.model_dump())

        result = asyncio.run(adapter.execute(req, _on_hb, asyncio.Event()))
        typer.echo(
            json.dumps(
                {
                    "mode": mode,
                    "heartbeats_count": len(heartbeats),
                    "result": result.model_dump(mode="json"),
                },
                indent=2,
            )
        )
        if result.status.value != "SUCCEEDED":
            raise typer.Exit(code=1)


@app.command("phase1-ui")
def phase1_ui(
    host: str = typer.Option("127.0.0.1", help="Bind host for the Phase 1 BA Workbench web UI."),
    port: int = typer.Option(8765, help="Bind port for the Phase 1 BA Workbench web UI."),
) -> None:
    """Launch the lightweight interactive Phase 1 Product Agent (BA + HITL) Web UI."""
    import uvicorn

    from aidlc.phase1.app import create_phase1_app

    typer.echo(f"Starting AI-DLC Phase 1 BA Workbench at http://{host}:{port}")
    uvicorn.run(create_phase1_app(), host=host, port=port, log_level="info")


if __name__ == "__main__":
    app()
