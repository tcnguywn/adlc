"""M1 tests: YAML Definitions + INT-* rules, Cross-Platform BlobStorage, 9-table DB, Security, FastAPI /health."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from sqlalchemy import inspect

from aidlc.api.main import create_app
from aidlc.artifacts import BlobStorage, LocalFSBlobStorage
from aidlc.contracts.enums import AgentId, PhaseId
from aidlc.core.config import PlatformSettings
from aidlc.core.exceptions import BlobIntegrityError, DefinitionIntegrityError
from aidlc.core.security import create_access_token, decode_access_token, hash_password, verify_password
from aidlc.db import create_engine_for_url, init_db_schema
from aidlc.definitions import DefinitionRegistry, DuplicateKeyError, load_yaml_strict
from aidlc.definitions.integrity import validate_definitions_integrity


def test_definitions_registry_loads_and_passes_all_integrity_rules() -> None:
    registry = DefinitionRegistry.load()
    assert len(registry.agents) == 4
    assert len(registry.phases) == 4
    assert len(registry.artifacts) == 22
    assert len(registry.definition_revision) == 64
    assert registry.get_phase(PhaseId.DISCOVERY).human_approval_gate is True
    assert registry.get_phase(PhaseId.ARCHITECTURE).human_approval_gate is False
    assert registry.get_phase(PhaseId.CONSTRUCTION).human_approval_gate is False
    assert registry.get_phase(PhaseId.DELIVERY).human_approval_gate is False


def test_strict_yaml_loader_rejects_duplicate_keys() -> None:
    with pytest.raises(DuplicateKeyError):
        load_yaml_strict("a: 1\na: 2\n", source="dup.yaml")


def test_integrity_validator_catches_illegal_human_gate_and_reserved_authority() -> None:
    registry = DefinitionRegistry.load()
    bad_phases = [
        p.model_copy(update={"human_approval_gate": True}) if p.phase_id == PhaseId.ARCHITECTURE else p
        for p in registry.phases.values()
    ]
    bad_agents = dict(registry.agents)
    bad_agents[AgentId.DEV] = bad_agents[AgentId.DEV].model_copy(
        update={"capabilities": [*bad_agents[AgentId.DEV].capabilities, "git_final_commit"]}
    )
    violations = validate_definitions_integrity(
        global_def=registry.global_def,
        phases=bad_phases,
        agents=bad_agents,
        artifacts=registry.artifacts,
        prompts_dir=registry.data_dir / "prompts",
    )
    assert any("INT-002" in v for v in violations)
    assert any("INT-003" in v for v in violations)
    assert isinstance(DefinitionIntegrityError(violations), Exception)


def test_local_fs_blob_storage_cross_platform_atomic_and_tamper_detection(tmp_path: Path) -> None:
    store = LocalFSBlobStorage(tmp_path / "blobs")
    assert isinstance(store, BlobStorage)

    payload = b"AI-DLC immutable artifact content \xc3\xa9"
    digest1, uri1 = store.put_if_absent(payload)
    digest2, uri2 = store.put_if_absent(payload)
    assert digest1 == digest2
    assert uri1 == uri2
    assert store.exists(digest1)
    assert store.get_verified(uri1, digest1) == payload

    # Simulate bit-rot / tampering on disk
    blob_file = tmp_path / "blobs" / digest1[:2] / digest1
    blob_file.write_bytes(b"corrupted!")
    with pytest.raises(BlobIntegrityError):
        store.get_verified(uri1, digest1)


def test_password_hashing_and_jwt_roundtrip() -> None:
    settings = PlatformSettings()
    hashed = hash_password("s3cr3t-pass!")
    assert verify_password("s3cr3t-pass!", hashed) is True
    assert verify_password("wrong", hashed) is False

    token = create_access_token("user-123", settings, email="dev@example.com")
    claims = decode_access_token(token, settings)
    assert claims["sub"] == "user-123"
    assert claims["email"] == "dev@example.com"


@pytest.mark.asyncio
async def test_nine_domain_tables_created_and_api_health_endpoint(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'test_m1.db').as_posix()}"
    engine = create_engine_for_url(db_url)
    await init_db_schema(engine)

    async with engine.connect() as conn:
        table_names = set(await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names()))
    await engine.dispose()

    expected_tables = {
        "users",
        "projects",
        "workflow_runs",
        "artifacts",
        "artifact_dependencies",
        "approval_records",
        "collaboration_records",
        "execution_attempts",
        "workspace_leases",
    }
    assert expected_tables.issubset(table_names)

    settings = PlatformSettings(DATABASE_URL=db_url, AIDLC_BLOBS_ROOT=tmp_path / "blobs")
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert body["agents_count"] == 4
    assert body["artifacts_count"] == 22
    assert body["phases_count"] == 4
