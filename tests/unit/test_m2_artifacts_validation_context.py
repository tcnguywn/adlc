"""M2 tests: ArtifactStore, STALE propagation, 3-Tier Validators, and ContextBuilder fail-closed budget."""

from __future__ import annotations

from pathlib import Path

import pytest

from aidlc.artifacts import ArtifactStore, DependencyPin, LocalFSBlobStorage
from aidlc.context import ContextBuilder, ContextInputSpec
from aidlc.contracts.enums import LoadingPolicy, ReasonCode
from aidlc.db import (
    ProjectModel,
    UserModel,
    WorkflowRunModel,
    create_engine_for_url,
    create_session_factory,
    init_db_schema,
)
from aidlc.definitions import DefinitionRegistry
from aidlc.validation import (
    ArtifactValidationPipeline,
    validate_json_against_schema,
    validate_openapi_yaml,
)


def _valid_product_brief() -> str:
    return (
        "---\n"
        "artifact_key: product-brief.md\n"
        "schema: aidlc.product-brief@1.0.0\n"
        "version: 1\n"
        "created_by: product-agent\n"
        "dependencies: []\n"
        "---\n\n"
        "## Problem Statement\nUsers need a simple task tracker.\n\n"
        "## Business Objectives\n- GOAL-001: Deliver MVP task tracking.\n\n"
        "## Target Users\n- Developers\n\n"
        "## MVP Scope (In Scope)\n- CRUD tasks\n\n"
        "## Out of Scope\n- Mobile apps\n\n"
        "## Feature Priorities\n- P0: CRUD\n\n"
        "## Open Assumptions & Risks\n- [ASSUMPTION] Single tenant\n"
    )


def _valid_requirements() -> str:
    return (
        "---\n"
        "artifact_key: requirements.md\n"
        "schema: aidlc.requirements@1.0.0\n"
        "version: 1\n"
        "created_by: product-agent\n"
        "dependencies: [product-brief.md]\n"
        "---\n\n"
        "## Functional Requirements\n- FR-001: Create and list tasks (GOAL-001).\n\n"
        "## Non-Functional Requirements\n- NFR-001: Response under 200ms p95.\n\n"
        "## Constraints & Dependencies\n- Python 3.12\n"
    )


def _valid_user_stories() -> str:
    return (
        "---\n"
        "artifact_key: user-stories.md\n"
        "schema: aidlc.user-stories@1.0.0\n"
        "version: 1\n"
        "created_by: product-agent\n"
        "dependencies: [requirements.md]\n"
        "---\n\n"
        "## User Roles\n- Member\n\n"
        "## User Stories\n- US-001: As a Member I want to create tasks (FR-001, P0).\n"
    )


def _valid_acceptance_criteria() -> str:
    return (
        "---\n"
        "artifact_key: acceptance-criteria.md\n"
        "schema: aidlc.acceptance-criteria@1.0.0\n"
        "version: 1\n"
        "created_by: product-agent\n"
        "dependencies: [user-stories.md, requirements.md]\n"
        "---\n\n"
        "## Acceptance Criteria\n- AC-001: Given valid payload for US-001 (FR-001), returns 201.\n\n"
        "## UI & Interaction Expectations\n- Simple form with title validation.\n"
    )


def test_validation_pipeline_happy_path_and_orphan_detection() -> None:
    registry = DefinitionRegistry.load()
    pipeline = ArtifactValidationPipeline(registry)

    batch = {
        "product-brief.md": ("product-agent", _valid_product_brief()),
        "requirements.md": ("product-agent", _valid_requirements()),
        "user-stories.md": ("product-agent", _valid_user_stories()),
        "acceptance-criteria.md": ("product-agent", _valid_acceptance_criteria()),
    }
    report = pipeline.validate_batch(batch)
    assert report.valid, report.errors

    # Orphan FR-999 reference should be caught by cross-ref validator
    bad_us = _valid_user_stories().replace("FR-001", "FR-999")
    bad_report = pipeline.validate_batch({**batch, "user-stories.md": ("product-agent", bad_us)})
    assert not bad_report.valid
    assert any("FR-999" in e for e in bad_report.errors)


def test_json_and_openapi_strict_validators() -> None:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["status"],
        "properties": {"status": {"type": "string"}},
    }
    assert validate_json_against_schema('{"status": "ok"}', schema) == []
    assert validate_json_against_schema('{"status": "ok", "status": "dup"}', schema)
    assert validate_json_against_schema('{"status": "ok", "extra": 1}', schema)

    valid_oa = (
        "openapi: '3.1.0'\n"
        "info:\n  title: Tasks API\n  version: '1.0.0'\n"
        "paths:\n  /tasks:\n    get:\n      x-requirement-ids: [FR-001]\n"
        "      responses:\n        '200':\n          description: OK\n"
    )
    oa_res = validate_openapi_yaml(valid_oa)
    assert oa_res.valid, oa_res.errors
    assert "FR-001" in oa_res.referenced_ids

    dup_oa = "openapi: '3.1.0'\nopenapi: '3.0.0'\n"
    assert not validate_openapi_yaml(dup_oa).valid


@pytest.mark.asyncio
async def test_artifact_store_idempotency_transitive_stale_and_context_builder(tmp_path: Path) -> None:
    registry = DefinitionRegistry.load()
    blobs = LocalFSBlobStorage(tmp_path / "blobs")
    store = ArtifactStore(registry, blobs)
    builder = ContextBuilder(registry, store)

    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'test_m2.db').as_posix()}"
    engine = create_engine_for_url(db_url)
    await init_db_schema(engine)
    session_factory = create_session_factory(engine)

    async with session_factory() as session:
        user = UserModel(email="u@test.com", hashed_password="x", full_name="Test")
        session.add(user)
        await session.flush()
        proj = ProjectModel(owner_id=user.id, name="Demo", description="d", initial_input={})
        session.add(proj)
        await session.flush()
        wf = WorkflowRunModel(workflow_id="wf-m2-1", project_id=proj.id)
        session.add(wf)
        await session.flush()

        # Publish requirements v1 (idempotent retry check)
        out1 = await store.publish_artifact(
            session,
            project_id=proj.id,
            workflow_id=wf.workflow_id,
            artifact_key="requirements.md",
            content=_valid_requirements().encode(),
            created_by="product-agent",
            idempotency_key="idem-req-v1",
            status="APPROVED",
        )
        out1_retry = await store.publish_artifact(
            session,
            project_id=proj.id,
            workflow_id=wf.workflow_id,
            artifact_key="requirements.md",
            content=_valid_requirements().encode(),
            created_by="product-agent",
            idempotency_key="idem-req-v1",
            status="APPROVED",
        )
        assert out1.created is True
        assert out1_retry.created is False
        assert out1.artifact.artifact_id == out1_retry.artifact.artifact_id

        # Publish architecture v1 depending on requirements v1
        arch_out = await store.publish_artifact(
            session,
            project_id=proj.id,
            workflow_id=wf.workflow_id,
            artifact_key="architecture.md",
            content=b"## Architectural Overview\nUses FR-001.\n",
            created_by="architecture-agent",
            idempotency_key="idem-arch-v1",
            status="VALIDATED",
            dependencies=[
                DependencyPin(
                    artifact_id=out1.artifact.artifact_id,
                    artifact_key="requirements.md",
                    version=1,
                )
            ],
        )
        # Publish module-design v1 depending on architecture v1 (transitive!)
        mod_out = await store.publish_artifact(
            session,
            project_id=proj.id,
            workflow_id=wf.workflow_id,
            artifact_key="module-design.md",
            content=b"## Modules\n- MOD-001\n",
            created_by="architecture-agent",
            idempotency_key="idem-mod-v1",
            status="VALIDATED",
            dependencies=[
                DependencyPin(
                    artifact_id=arch_out.artifact.artifact_id,
                    artifact_key="architecture.md",
                    version=1,
                )
            ],
        )

        # ContextBuilder works before stale & honors LoadingPolicy + fail-closed budget
        ctx_ok = await builder.build(
            session,
            workflow_id=wf.workflow_id,
            inputs=[
                ContextInputSpec("requirements.md", LoadingPolicy.EAGER),
                ContextInputSpec("architecture.md", LoadingPolicy.SUMMARY),
                ContextInputSpec("module-design.md", LoadingPolicy.METADATA_ONLY),
            ],
            max_input_tokens=5000,
        )
        assert ctx_ok.ok is True
        assert ctx_ok.items[1].rendered_text.startswith("### Summary Projection")
        assert ctx_ok.items[2].rendered_text.startswith("[METADATA_ONLY]")

        ctx_over = await builder.build(
            session,
            workflow_id=wf.workflow_id,
            inputs=[ContextInputSpec("requirements.md", LoadingPolicy.EAGER)],
            max_input_tokens=5,
        )
        assert ctx_over.ok is False
        assert ctx_over.reason_code == ReasonCode.CONTEXT_BUDGET_EXCEEDED

        # Now publish requirements v2 -> MUST mark BOTH architecture.md AND module-design.md STALE!
        out2 = await store.publish_artifact(
            session,
            project_id=proj.id,
            workflow_id=wf.workflow_id,
            artifact_key="requirements.md",
            content=(_valid_requirements() + "\n- FR-002: Export CSV.\n").encode(),
            created_by="product-agent",
            idempotency_key="idem-req-v2",
            status="APPROVED",
        )
        assert out2.artifact.version == 2
        assert arch_out.artifact.artifact_id in out2.marked_stale_ids
        assert mod_out.artifact.artifact_id in out2.marked_stale_ids

        # ContextBuilder MUST reject STALE downstream input
        ctx_stale = await builder.build(
            session,
            workflow_id=wf.workflow_id,
            inputs=[ContextInputSpec("module-design.md", LoadingPolicy.EAGER)],
            max_input_tokens=5000,
        )
        assert ctx_stale.ok is False
        assert ctx_stale.reason_code == ReasonCode.STALE_ARTIFACT

    await engine.dispose()
