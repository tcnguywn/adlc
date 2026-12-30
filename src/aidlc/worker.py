"""Temporal Worker process entry point (`python -m aidlc.worker`)."""

from __future__ import annotations

import asyncio
import logging

from temporalio.client import Client
from temporalio.worker import Worker

from aidlc.adapters import (
    DeepSeekHarnessAdapter,
    DirectLLMHarnessAdapter,
    FixtureHarnessAdapter,
    HarnessAdapter,
)
from aidlc.core.config import PlatformSettings
from aidlc.core.logging import configure_logging
from aidlc.definitions import DefinitionRegistry
from aidlc.workflows import AiDlcCycleWorkflow
from aidlc.workflows.activities import AiDlcActivities

logger = logging.getLogger(__name__)


def build_harness_adapter(settings: PlatformSettings) -> HarnessAdapter:
    mode = settings.harness_mode.strip().lower()
    if mode == "fixture":
        return FixtureHarnessAdapter()
    if mode == "direct":
        return DirectLLMHarnessAdapter(settings)
    return DeepSeekHarnessAdapter(settings)


async def run_worker(settings: PlatformSettings | None = None) -> None:
    cfg = settings or PlatformSettings()
    configure_logging()
    registry = DefinitionRegistry.load()
    adapter = build_harness_adapter(cfg)
    activities = AiDlcActivities(
        adapter=adapter,
        registry=registry,
        workspaces_root=cfg.workspaces_root,
        settings=cfg,
    )

    client = await Client.connect(cfg.temporal_address, namespace=cfg.temporal_namespace)
    logger.info(
        "Starting AI-DLC Temporal Worker (revision=%s, temporal=%s, queue=%s, adapter=%s)",
        registry.definition_revision[:12],
        cfg.temporal_address,
        cfg.temporal_task_queue,
        type(adapter).__name__,
    )
    worker = Worker(
        client,
        task_queue=cfg.temporal_task_queue,
        workflows=[AiDlcCycleWorkflow],
        activities=[
            activities.init_workspace,
            activities.run_agent_phase_task,
            activities.run_collaboration_response,
            activities.run_docker_build_and_unit_tests,
            activities.run_qa_verification,
            activities.run_delivery_and_git_commit,
        ],
    )
    await worker.run()


def main() -> None:
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
