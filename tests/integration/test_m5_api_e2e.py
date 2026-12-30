"""M5 End-to-End Integration Test: FastAPI REST API + JWT Auth + DB + Real Temporal Worker + FixtureHarnessAdapter."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from aidlc.adapters import FixtureHarnessAdapter
from aidlc.api.deps import TemporalWorkflowBridge
from aidlc.api.main import create_app
from aidlc.core.config import PlatformSettings
from aidlc.db import init_db_schema
from aidlc.workflows import AiDlcCycleWorkflow
from aidlc.workflows.activities import AiDlcActivities


@pytest.mark.asyncio
async def test_m5_full_api_to_temporal_end_to_end_lifecycle(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'test_m5_e2e.db').as_posix()}"
    settings = PlatformSettings(
        DATABASE_URL=db_url,
        AIDLC_BLOBS_ROOT=tmp_path / "blobs",
        AIDLC_WORKSPACES_ROOT=tmp_path / "workspaces",
        TEMPORAL_TASK_QUEUE="aidlc-m5-e2e-q",
    )
    activities = AiDlcActivities(adapter=FixtureHarnessAdapter(), workspaces_root=settings.workspaces_root)

    async with await WorkflowEnvironment.start_time_skipping() as env, Worker(
        env.client,
        task_queue=settings.temporal_task_queue,
        workflows=[AiDlcCycleWorkflow],
        activities=[
            activities.init_workspace,
            activities.run_agent_phase_task,
            activities.run_collaboration_response,
            activities.run_docker_build_and_unit_tests,
            activities.run_qa_verification,
            activities.run_delivery_and_git_commit,
        ],
    ):
        bridge = TemporalWorkflowBridge(settings, client=env.client)
        app = create_app(settings, workflow_bridge=bridge)
        await init_db_schema(app.state.engine)

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Register & Login -> JWT
            reg = await client.post(
                "/api/v1/auth/register",
                json={"email": "founder@aidlc.dev", "password": "strong-password-123", "full_name": "Founder"},
            )
            assert reg.status_code == 201

            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "founder@aidlc.dev", "password": "strong-password-123"},
            )
            assert login.status_code == 200
            token = login.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            me = await client.get("/api/v1/users/me", headers=headers)
            assert me.status_code == 200
            assert me.json()["email"] == "founder@aidlc.dev"

            # 2. Create Project
            proj_res = await client.post(
                "/api/v1/projects",
                headers=headers,
                json={"name": "TaskManagerMVP", "idea": "Simple CRUD task manager API"},
            )
            assert proj_res.status_code == 201
            project_id = proj_res.json()["id"]

            # 3. Start Temporal Workflow (202 Accepted)
            wf_res = await client.post(f"/api/v1/projects/{project_id}/workflows", headers=headers)
            assert wf_res.status_code == 202
            workflow_id = wf_res.json()["workflow_id"]

            # 4. Poll GET /workflows/{id} until AWAITING_REQUIREMENTS_APPROVAL
            manifest_sha: str | None = None
            for _ in range(100):
                st = await client.get(f"/api/v1/workflows/{workflow_id}", headers=headers)
                assert st.status_code == 200
                body = st.json()
                if body["status"] == "AWAITING_REQUIREMENTS_APPROVAL":
                    manifest_sha = body["pending_manifest_sha256"]
                    break
                await asyncio.sleep(0.05)
            assert manifest_sha is not None

            # 5. Stale SHA approval MUST return 409 Conflict with unified error envelope
            stale_res = await client.post(
                f"/api/v1/workflows/{workflow_id}/approval",
                headers=headers,
                json={
                    "manifest_sha256": "0" * 64,
                    "decision": "APPROVED",
                    "reviewer": "founder@aidlc.dev",
                },
            )
            assert stale_res.status_code == 409
            assert stale_res.json()["error"]["code"] == "STALE_APPROVAL"

            # 6. Valid SHA approval -> 200 OK -> Phases 02, 03, 04 complete automatically
            ok_res = await client.post(
                f"/api/v1/workflows/{workflow_id}/approval",
                headers=headers,
                json={
                    "manifest_sha256": manifest_sha,
                    "decision": "APPROVED",
                    "reviewer": "founder@aidlc.dev",
                },
            )
            assert ok_res.status_code == 200
            assert ok_res.json()["accepted"] is True

            # 7. Poll until COMPLETED
            final_state: dict[str, object] = {}
            for _ in range(100):
                st = await client.get(f"/api/v1/workflows/{workflow_id}", headers=headers)
                final_state = st.json()
                if final_state["status"] == "COMPLETED":
                    break
                await asyncio.sleep(0.05)
            assert final_state["status"] == "COMPLETED"

            # 8. Verify /delivery, /artifacts, /artifacts/{id}/content, /collaborations
            deliv = await client.get(f"/api/v1/workflows/{workflow_id}/delivery", headers=headers)
            assert deliv.status_code == 200
            assert deliv.json()["final_commit_sha"] is not None
            assert deliv.json()["verified_tree_sha"] is not None

            arts = await client.get(f"/api/v1/workflows/{workflow_id}/artifacts", headers=headers)
            assert arts.status_code == 200
            assert len(arts.json()) >= 1
            art_id = arts.json()[0]["artifact_id"]

            content = await client.get(
                f"/api/v1/workflows/{workflow_id}/artifacts/{art_id}/content", headers=headers
            )
            assert content.status_code == 200
            assert manifest_sha in content.text

            collabs = await client.get(f"/api/v1/workflows/{workflow_id}/collaborations", headers=headers)
            assert collabs.status_code == 200

        await app.state.engine.dispose()
