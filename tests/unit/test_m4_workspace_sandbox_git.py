"""M4 tests: Workspace fencing lease, Git tree_sha256, SecretScanner, Delivery commit, and Docker Sandbox args."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from aidlc.contracts.enums import ReasonCode
from aidlc.core.exceptions import ConflictError
from aidlc.db import (
    ProjectModel,
    UserModel,
    WorkflowRunModel,
    create_engine_for_url,
    create_session_factory,
    init_db_schema,
)
from aidlc.sandbox import DockerSandboxRunner, SandboxRunSpec
from aidlc.workspace import (
    WorkspaceManager,
    compute_tree_sha256,
    init_git_repo,
    validate_and_commit_git,
)


def test_git_delivery_conventional_commit_secret_blocking_and_tree_sha_gate(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    init_git_repo(repo)
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")

    tree_sha = compute_tree_sha256(repo)
    assert len(tree_sha) == 64

    # 1. Mismatched tree_sha256 MUST block commit
    mismatch = validate_and_commit_git(
        repo_dir=repo,
        project_name="DemoMVP",
        workflow_id="wf-m4-1",
        approval_manifest_sha256="a" * 64,
        expected_tree_sha256="0" * 64,
        qa_report_version=1,
    )
    assert mismatch.succeeded is False
    assert mismatch.reason_code == ReasonCode.GIT_COMMIT_FAILED

    # 2. Hardcoded secret MUST block commit with SECRET_LEAK_DETECTED
    (repo / "src" / "leak.py").write_text('API_KEY = "sk-1234567890abcdef123456"\n', encoding="utf-8")
    leak_sha = compute_tree_sha256(repo)
    leaked = validate_and_commit_git(
        repo_dir=repo,
        project_name="DemoMVP",
        workflow_id="wf-m4-1",
        approval_manifest_sha256="a" * 64,
        expected_tree_sha256=leak_sha,
        qa_report_version=1,
    )
    assert leaked.succeeded is False
    assert leaked.reason_code == ReasonCode.SECRET_LEAK_DETECTED
    (repo / "src" / "leak.py").unlink()

    # 3. Clean repo + matching tree_sha256 succeeds and creates Conventional Commit with trailers
    clean_sha = compute_tree_sha256(repo)
    assert clean_sha == tree_sha
    ok = validate_and_commit_git(
        repo_dir=repo,
        project_name="DemoMVP",
        workflow_id="wf-m4-1",
        approval_manifest_sha256="a" * 64,
        expected_tree_sha256=clean_sha,
        qa_report_version=2,
    )
    assert ok.succeeded is True
    assert ok.commit_sha is not None and len(ok.commit_sha) == 40

    log = subprocess.run(["git", "-C", str(repo), "log", "-1", "--pretty=%B"], capture_output=True, text=True)
    assert "feat(aidlc): deliver verified MVP for DemoMVP" in log.stdout
    assert "Workflow-Id: wf-m4-1" in log.stdout
    assert f"Verified-Tree-SHA: {clean_sha}" in log.stdout
    assert "QA-Report-Version: v2" in log.stdout


@pytest.mark.asyncio
async def test_workspace_fencing_lease_prevents_concurrent_and_stale_holders(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'test_m4.db').as_posix()}"
    engine = create_engine_for_url(db_url)
    await init_db_schema(engine)
    session_factory = create_session_factory(engine)
    ws_mgr = WorkspaceManager(tmp_path / "workspaces")

    async with session_factory() as session:
        user = UserModel(email="m4@test.com", hashed_password="x", full_name="M4")
        session.add(user)
        await session.flush()
        proj = ProjectModel(owner_id=user.id, name="P", description="", initial_input={})
        session.add(proj)
        await session.flush()
        wf = WorkflowRunModel(workflow_id="wf-m4-lease", project_id=proj.id)
        session.add(wf)
        await session.flush()

        tok1 = await ws_mgr.acquire_lease(
            session, project_id=proj.id, workflow_id=wf.workflow_id, holder_activity_id="act-dev-1"
        )
        assert tok1 == 1

        # Concurrent different activity is rejected
        with pytest.raises(ConflictError) as exc_info:
            await ws_mgr.acquire_lease(
                session, project_id=proj.id, workflow_id=wf.workflow_id, holder_activity_id="act-qa-1"
            )
        assert exc_info.value.code == "WORKSPACE_CONFLICT"

        # Release -> next activity acquires token=2 -> old token=1 rejected
        await ws_mgr.release_lease(session, workflow_id=wf.workflow_id, fencing_token=tok1)
        tok2 = await ws_mgr.acquire_lease(
            session, project_id=proj.id, workflow_id=wf.workflow_id, holder_activity_id="act-qa-1"
        )
        assert tok2 == 2
        with pytest.raises(ConflictError):
            await ws_mgr.assert_valid_lease(session, workflow_id=wf.workflow_id, fencing_token=tok1)

    await engine.dispose()


def test_docker_sandbox_runner_enforces_hardened_flags_and_agent_mount_isolation(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests" / "qa").mkdir(parents=True)
    runner = DockerSandboxRunner()

    # QA sandbox: network disabled, repo read-only, tests/qa read-write, sensitive env stripped
    qa_args = runner.build_docker_args(
        SandboxRunSpec(
            image="python:3.12-slim",
            command=["pytest", "tests/qa"],
            repo_dir=repo,
            role="qa",
            allow_network=False,
            env={"APP_ENV": "test", "DEEPSEEK_API_KEY": "sk-must-not-appear"},
        )
    )
    assert "--cap-drop=ALL" in qa_args
    assert "--network=none" in qa_args
    assert "--read-only" in qa_args
    assert any(a.endswith(":/workspace:ro") for a in qa_args)
    assert any(a.endswith(":/workspace/tests/qa:rw") for a in qa_args)
    assert not any("DEEPSEEK_API_KEY" in a for a in qa_args)
    assert "APP_ENV=test" in qa_args

    # Dev sandbox: repo rw, tests/qa masked read-only
    dev_args = runner.build_docker_args(
        SandboxRunSpec(
            image="python:3.12-slim",
            command=["pytest", "tests/unit"],
            repo_dir=repo,
            role="dev",
            allow_network=False,
        )
    )
    assert any(a.endswith(":/workspace:rw") for a in dev_args)
    assert any(a.endswith(":/workspace/tests/qa:ro") for a in dev_args)
