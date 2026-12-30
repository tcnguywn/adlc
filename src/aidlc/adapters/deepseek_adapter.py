"""DeepSeekHarnessAdapter — invokes forked `deepseek-ai/deepseek-harness` (`dsh --profile headless --json`)."""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path, PurePosixPath
from typing import Any

from aidlc.adapters.cordis_patch import resolve_dsh_permission_mode, write_cordis_patch
from aidlc.adapters.ndjson_parser import (
    ParsedHeadlessStream,
    classify_error_reason,
    extract_execution_summary,
    parse_summary_status,
)
from aidlc.adapters.process_guard import (
    build_isolated_harness_env,
    sanitize_text,
    spawn_kwargs_for_process_group,
    terminate_process_tree,
)
from aidlc.adapters.prompt_assembler import PromptAssembler
from aidlc.adapters.protocol import HarnessCapabilities, HeartbeatCallback, HeartbeatProgress
from aidlc.contracts import (
    AgentExecutionRequest,
    AgentExecutionResult,
    CollaborationRequest,
    CollaborationResponse,
    ConflictRecord,
    ExecutionStatus,
    HarnessMetadata,
    ProducedArtifact,
    ReasonCode,
    WorkspaceAccessMode,
)
from aidlc.core.config import PlatformSettings

MIN_NODE_VERSION = (24, 22, 3)
_NODE_VER_RE = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")


def parse_node_version(raw: str) -> tuple[int, int, int] | None:
    match = _NODE_VER_RE.search(raw)
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def is_supported_node_version(version: tuple[int, int, int] | None) -> bool:
    if version is None:
        return False
    major, minor, patch = version
    if major == 24:
        return (major, minor, patch) >= MIN_NODE_VERSION
    return major >= 26


def _snapshot_tree_hashes(root: Path) -> dict[str, str]:
    """Capture relative POSIX file paths -> sha256 for post-run write-scope verification."""
    if not root.exists():
        return {}
    result: dict[str, str] = {}
    for item in root.rglob("*"):
        if not item.is_file():
            continue
        rel = item.relative_to(root).as_posix()
        if rel.startswith(".git/") or rel == ".git":
            continue
        try:
            result[rel] = hashlib.sha256(item.read_bytes()).hexdigest()
        except OSError:
            continue
    return result


def _is_path_allowed(rel_posix_path: str, allowed_patterns: list[str]) -> bool:
    if not allowed_patterns:
        return False
    candidate = PurePosixPath(rel_posix_path)
    for raw_pattern in allowed_patterns:
        norm = raw_pattern.strip().replace("\\", "/").lstrip("./")
        if not norm:
            continue
        if norm.endswith("/"):
            prefix = norm.rstrip("/")
            if rel_posix_path == prefix or rel_posix_path.startswith(f"{prefix}/"):
                return True
        elif "*" in norm:
            if candidate.match(norm):
                return True
        elif rel_posix_path == norm or rel_posix_path.startswith(f"{norm}/"):
            return True
    return False


def _detect_write_violations(
    before: dict[str, str],
    after: dict[str, str],
    access_mode: WorkspaceAccessMode,
    allowed_write_paths: list[str],
) -> tuple[list[str], list[str]]:
    """Return `(modified_files, unauthorized_files)` comparing pre/post workspace snapshots."""
    changed: list[str] = []
    all_keys = sorted(set(before) | set(after))
    for rel in all_keys:
        if before.get(rel) != after.get(rel):
            changed.append(rel)

    if access_mode != WorkspaceAccessMode.READ_WRITE:
        return changed, list(changed)

    unauthorized = [p for p in changed if not _is_path_allowed(p, allowed_write_paths)]
    return changed, unauthorized


def _collect_staged_artifacts(staging_dir: Path, request: AgentExecutionRequest) -> list[ProducedArtifact]:
    if not staging_dir.exists():
        return []
    expected_map = {item.artifact_type: item.schema_id for item in request.expected_outputs}
    produced: list[ProducedArtifact] = []
    for file_path in sorted(staging_dir.rglob("*")):
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(staging_dir).as_posix()
        data = file_path.read_bytes()
        produced.append(
            ProducedArtifact(
                artifact_type=rel,
                version=1,
                sha256=hashlib.sha256(data).hexdigest(),
                schema_id=expected_map.get(rel),
                content_uri=str(file_path.resolve()),
            )
        )
    return produced


class DeepSeekHarnessAdapter:
    """Adapter bridging AI-DLC `AgentExecutionRequest` to `dsh --profile headless --json`."""

    def __init__(
        self,
        settings: PlatformSettings | None = None,
        prompt_assembler: PromptAssembler | None = None,
        heartbeat_interval_seconds: float = 5.0,
    ) -> None:
        self._settings = settings or PlatformSettings()
        self._assembler = prompt_assembler or PromptAssembler()
        self._heartbeat_interval = heartbeat_interval_seconds
        self._cached_node_resolution: tuple[str, str | None, tuple[int, int, int] | None] | None = None

    def _git_commit(self) -> str | None:
        harness_dir = self._settings.harness_dir
        if (harness_dir / ".git").exists():
            try:
                proc = subprocess.run(
                    ["git", "-C", str(harness_dir), "rev-parse", "HEAD"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                if proc.returncode == 0:
                    return proc.stdout.strip()
            except OSError:
                pass
        marker = harness_dir / ".aidlc-upstream-commit"
        if marker.exists():
            content = marker.read_text(encoding="utf-8").strip()
            if content:
                return content
        return None

    def _probe_node_binary(self, candidate: str) -> tuple[str | None, tuple[int, int, int] | None]:
        try:
            proc = subprocess.run(
                [candidate, "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if proc.returncode == 0:
                raw = proc.stdout.strip()
                return raw, parse_node_version(raw)
        except OSError:
            return None, None
        return None, None

    def _resolve_node_binary(self) -> tuple[str, str | None, tuple[int, int, int] | None]:
        if self._cached_node_resolution is not None:
            return self._cached_node_resolution
        configured = self._settings.harness_node_bin
        raw, parsed = self._probe_node_binary(configured)
        if is_supported_node_version(parsed):
            self._cached_node_resolution = (configured, raw, parsed)
            return self._cached_node_resolution

        # If default `node` is older (e.g. v22), auto-discover Node 24+/26+ installed in nvm4w
        if configured == "node" and sys.platform == "win32":
            nvm_roots = [
                Path(p)
                for p in (
                    os.environ.get("NVM_HOME"),
                    str(Path.home() / "AppData" / "Local" / "nvm"),
                    r"C:\nvm4w",
                )
                if p
            ]
            best: tuple[tuple[int, int, int], str, str] | None = None
            for root in nvm_roots:
                if not root.exists():
                    continue
                for child in root.iterdir():
                    exe = child / "node.exe"
                    if not exe.is_file():
                        continue
                    c_raw, c_parsed = self._probe_node_binary(str(exe))
                    if (
                        is_supported_node_version(c_parsed)
                        and c_parsed is not None
                        and c_raw is not None
                        and (best is None or c_parsed > best[0])
                    ):
                        best = (c_parsed, str(exe), c_raw)
            if best is not None:
                self._cached_node_resolution = (best[1], best[2], best[0])
                return self._cached_node_resolution

        self._cached_node_resolution = (configured, raw, parsed)
        return self._cached_node_resolution

    def build_base_command(self) -> list[str]:
        """Resolve the command prefix used to invoke local forked `deepseek-harness`."""
        if self._settings.harness_command:
            return [tok.strip('"').strip("'") for tok in shlex.split(self._settings.harness_command, posix=False)]
        node_bin, _, _ = self._resolve_node_binary()
        harness_dir = self._settings.harness_dir.resolve()
        bin_js = harness_dir / "apps" / "cli" / "lib" / "bin.js"
        if bin_js.exists():
            return [
                node_bin,
                "--heapsnapshot-near-heap-limit=1",
                str(bin_js),
            ]
        bin_ts = harness_dir / "apps" / "cli" / "src" / "bin.ts"
        tsx_esm = harness_dir / "node_modules" / "tsx" / "dist" / "esm" / "index.mjs"
        if bin_ts.exists() and tsx_esm.exists():
            return [
                node_bin,
                "--heapsnapshot-near-heap-limit=1",
                "--import",
                tsx_esm.as_uri(),
                str(bin_ts),
            ]
        return ["npx", "--yes", "@deepseek-ai/dsh"]

    async def health_check(self) -> HarnessCapabilities:
        node_bin, raw_ver, parsed_ver = self._resolve_node_binary()
        node_ok = is_supported_node_version(parsed_ver)
        commit = self._git_commit()
        has_key = self._settings.has_deepseek_api_key()
        harness_dir = self._settings.harness_dir.resolve()
        bin_js_built = (harness_dir / "apps" / "cli" / "lib" / "bin.js").exists()
        harness_present = bin_js_built or (harness_dir / "apps" / "cli" / "src" / "bin.ts").exists()
        deps_installed = (harness_dir / "node_modules").exists()
        base_cmd = self.build_base_command()

        details = {
            "node_bin": node_bin,
            "node_version": raw_ver or "missing",
            "node_requirement": "^24.22.3 || >=26.13.1",
            "harness_dir": str(harness_dir),
            "harness_source_present": str(harness_present),
            "harness_built": str(bin_js_built),
            "harness_deps_installed": str(deps_installed),
            "deepseek_api_key_configured": str(has_key),
            "api_key_env": self._settings.deepseek_api_key_env,
            "cordis_llm_row_id": self._settings.deepseek_cordis_llm_row_id,
            "cordis_provider": self._settings.deepseek_cordis_provider,
            "skills_enabled": str(self._settings.skills_enabled),
            "skills_include_harness_defaults": str(self._settings.skills_include_harness_defaults),
            "skills_root": str(self._settings.get_skills_root()),
            "resolved_command": " ".join(base_cmd),
            "model": self._settings.get_llm_model(),
            "base_url": self._settings.get_llm_base_url(),
        }

        healthy = node_ok and harness_present and bin_js_built and deps_installed and has_key
        return HarnessCapabilities(
            harness_name="deepseek-harness",
            harness_commit=commit,
            healthy=healthy,
            supports_headless=True,
            supports_tool_allowlist=True,
            supports_usage_reporting=True,
            supports_turn_limit=True,  # Enforced by adapter stream guard (`max_tool_calls`)
            details=details,
        )

    async def execute(
        self,
        request: AgentExecutionRequest,
        on_heartbeat: HeartbeatCallback,
        cancel_event: asyncio.Event,
    ) -> AgentExecutionResult:
        started = time.monotonic()
        commit = self._git_commit()
        api_key = self._settings.get_llm_api_key()
        secret_values = [api_key] if api_key else []

        # 1. Assemble 5-layer prompt and write per-execution Cordis overlay
        assembled = self._assembler.assemble(request)
        staging_dir = Path(request.workspace.staging_path).resolve()
        staging_dir.mkdir(parents=True, exist_ok=True)
        workspace_root = Path(request.workspace.root_path).resolve()
        workspace_root.mkdir(parents=True, exist_ok=True)

        runtime_dir = staging_dir.parent / ".aidlc-runtime" / "harness" / request.execution_id.replace(":", "_")
        runtime_dir.mkdir(parents=True, exist_ok=True)
        dsh_home = runtime_dir / "dsh-home"
        dsh_home.mkdir(parents=True, exist_ok=True)
        patch_path = write_cordis_patch(
            runtime_dir / "cordis.aidlc.patch.yml",
            request,
            assembled,
            settings=self._settings,
        )

        # 2. Build CLI invocation (`dsh --profile headless --json ... -`)
        permission_mode = resolve_dsh_permission_mode(request.workspace.access_mode)
        cmd: list[str] = [
            *self.build_base_command(),
            "--profile",
            "headless",
            "--patch",
            str(patch_path),
            "--json",
            "--permission-mode",
            permission_mode,
            "--approval-policy",
            "never",
        ]
        if request.workspace.access_mode == WorkspaceAccessMode.READ_WRITE:
            cmd.extend(["--add-dir", str(staging_dir)])
            run_cwd = str(workspace_root)
        else:
            run_cwd = str(staging_dir)
        if self._settings.skills_enabled:
            for skill_dir in self._settings.resolve_skill_dirs(request.agent_id):
                cmd.extend(["--add-dir", str(skill_dir)])
        cmd.append("-")

        extra_env: dict[str, str] = {}
        if not self._settings.harness_command:
            node_bin, _, _ = self._resolve_node_binary()
            node_dir = Path(node_bin).parent
            if node_dir.exists() and node_bin != "node":
                extra_env["PATH"] = f"{node_dir}{os.pathsep}{os.environ.get('PATH', '')}"

        env = build_isolated_harness_env(
            deepseek_api_key=api_key,
            dsh_home=str(dsh_home),
            base_url=request.llm_profile.base_url,
            api_key_env=self._settings.deepseek_api_key_env,
            extra_env=extra_env,
        )

        # 3. Pre-run snapshot of repo workspace to enforce hard write boundaries post-run
        before_snapshot = _snapshot_tree_hashes(workspace_root)

        await on_heartbeat(
            HeartbeatProgress(execution_id=request.execution_id, elapsed_ms=0, stage="spawning")
        )

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=run_cwd,
                env=env,
                **spawn_kwargs_for_process_group(),  # type: ignore[arg-type]
            )
        except OSError as exc:
            return AgentExecutionResult(
                execution_id=request.execution_id,
                agent_id=request.agent_id,
                status=ExecutionStatus.FAILED,
                reason_code=ReasonCode.HARNESS_EXECUTION_FAILED,
                error_message=sanitize_text(f"Failed to spawn deepseek-harness: {exc}", secret_values),
                harness_metadata=HarnessMetadata(harness_name="deepseek-harness", harness_commit=commit),
            )

        assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
        proc.stdin.write(assembled.task_message.encode("utf-8"))
        await proc.stdin.drain()
        proc.stdin.close()

        parsed = ParsedHeadlessStream()
        stderr_chunks: list[str] = []
        abort_reason: tuple[ReasonCode, str] | None = None

        async def _read_stdout() -> None:
            nonlocal abort_reason
            assert proc.stdout is not None
            while True:
                raw_line = await proc.stdout.readline()
                if not raw_line:
                    break
                text_line = raw_line.decode("utf-8", errors="replace")
                parsed.ingest_line(text_line)
                if parsed.tool_calls > request.budget.max_tool_calls:
                    abort_reason = (
                        ReasonCode.RETRY_BUDGET_EXHAUSTED,
                        f"Exceeded max_tool_calls budget ({request.budget.max_tool_calls})",
                    )
                    await terminate_process_tree(proc)
                    break

        async def _read_stderr() -> None:
            assert proc.stderr is not None
            while True:
                raw_line = await proc.stderr.readline()
                if not raw_line:
                    break
                stderr_chunks.append(raw_line.decode("utf-8", errors="replace"))

        async def _monitor_and_heartbeat() -> None:
            nonlocal abort_reason
            deadline = time.monotonic() + request.budget.timeout_seconds
            while proc.returncode is None and abort_reason is None:
                now = time.monotonic()
                if cancel_event.is_set():
                    if abort_reason is None:
                        abort_reason = (ReasonCode.CANCELLED, "Execution cancelled by caller")
                    await terminate_process_tree(proc)
                    return
                if now >= deadline:
                    if abort_reason is None:
                        abort_reason = (
                            ReasonCode.DEEPSEEK_TIMEOUT,
                            f"Harness execution exceeded timeout ({request.budget.timeout_seconds}s)",
                        )
                    await terminate_process_tree(proc)
                    return
                await on_heartbeat(
                    HeartbeatProgress(
                        execution_id=request.execution_id,
                        elapsed_ms=int((now - started) * 1000),
                        tool_calls_observed=parsed.tool_calls,
                        stage="running",
                    )
                )
                try:
                    await asyncio.wait_for(cancel_event.wait(), timeout=self._heartbeat_interval)
                except TimeoutError:
                    continue

        monitor_task = asyncio.create_task(_monitor_and_heartbeat())
        try:
            await asyncio.gather(_read_stdout(), _read_stderr(), proc.wait())
        finally:
            monitor_task.cancel()
            await asyncio.gather(monitor_task, return_exceptions=True)

        duration_ms = int((time.monotonic() - started) * 1000)
        stderr_tail = sanitize_text("".join(stderr_chunks)[-4000:], secret_values) or None
        usage = parsed.to_usage_metrics(duration_ms)
        metadata = HarnessMetadata(
            harness_name="deepseek-harness",
            harness_commit=commit,
            session_id=parsed.session_id,
            exit_code=proc.returncode,
            stderr_tail=stderr_tail,
        )

        # 4. Enforce post-run workspace write boundary (independent of Harness trust)
        after_snapshot = _snapshot_tree_hashes(workspace_root)
        modified_files, unauthorized_files = _detect_write_violations(
            before_snapshot,
            after_snapshot,
            request.workspace.access_mode,
            request.workspace.allowed_write_paths,
        )
        if unauthorized_files:
            return AgentExecutionResult(
                execution_id=request.execution_id,
                agent_id=request.agent_id,
                status=ExecutionStatus.BLOCKED,
                reason_code=ReasonCode.WORKSPACE_CONFLICT,
                error_message=f"Unauthorized workspace writes detected: {', '.join(unauthorized_files)}",
                usage=usage,
                harness_metadata=metadata,
            )

        if abort_reason is not None:
            code, msg = abort_reason
            return AgentExecutionResult(
                execution_id=request.execution_id,
                agent_id=request.agent_id,
                status=ExecutionStatus.FAILED,
                reason_code=code,
                error_message=msg,
                usage=usage,
                harness_metadata=metadata,
            )

        # 5. Evaluate process exit and parse ExecutionSummary
        final_text = sanitize_text(parsed.effective_text(), secret_values)
        produced = _collect_staged_artifacts(staging_dir, request)

        if proc.returncode != 0 or parsed.error_messages:
            err_msg = "; ".join(parsed.error_messages) or (stderr_tail or f"dsh exited with code {proc.returncode}")
            err_msg = sanitize_text(err_msg, secret_values)
            return AgentExecutionResult(
                execution_id=request.execution_id,
                agent_id=request.agent_id,
                status=ExecutionStatus.FAILED,
                reason_code=classify_error_reason(err_msg, proc.returncode),
                error_message=err_msg,
                produced_artifacts=produced,
                usage=usage,
                harness_metadata=metadata,
                raw_output=final_text or None,
            )

        return self._build_result_from_summary(
            request=request,
            final_text=final_text,
            produced=produced,
            modified_files=modified_files,
            usage=usage,
            metadata=metadata,
        )

    def _build_result_from_summary(
        self,
        *,
        request: AgentExecutionRequest,
        final_text: str,
        produced: list[ProducedArtifact],
        modified_files: list[str],
        usage: Any,
        metadata: HarnessMetadata,
    ) -> AgentExecutionResult:
        summary = extract_execution_summary(final_text)
        if summary is None:
            return AgentExecutionResult(
                execution_id=request.execution_id,
                agent_id=request.agent_id,
                status=ExecutionStatus.SUCCEEDED,
                produced_artifacts=produced,
                usage=usage,
                harness_metadata=metadata,
                raw_output=final_text or None,
                notes="Completed without explicit ExecutionSummary JSON envelope.",
            )

        status = parse_summary_status(summary.get("status")) or ExecutionStatus.SUCCEEDED
        reason_code: ReasonCode | None = None
        if summary.get("reason_code"):
            try:
                reason_code = ReasonCode(str(summary["reason_code"]))
            except ValueError:
                reason_code = ReasonCode.INVALID_AGENT_OUTPUT

        collab_requests = [
            CollaborationRequest.model_validate(item) for item in summary.get("collaboration_requests", []) or []
        ]
        collab_response = (
            CollaborationResponse.model_validate(summary["collaboration_response"])
            if summary.get("collaboration_response")
            else None
        )
        conflicts = [ConflictRecord.model_validate(item) for item in summary.get("conflicts_detected", []) or []]
        notes = str(summary["notes"]) if summary.get("notes") is not None else None
        error_message = (
            str(summary["error_message"])
            if summary.get("error_message")
            else (notes if status in {ExecutionStatus.BLOCKED, ExecutionStatus.FAILED} else None)
        )
        if status in {ExecutionStatus.BLOCKED, ExecutionStatus.FAILED}:
            reason_code = reason_code or ReasonCode.HARNESS_EXECUTION_FAILED
            error_message = error_message or f"Agent returned {status.value} without error_message"

        from aidlc.contracts import WorkspaceChanges

        return AgentExecutionResult(
            execution_id=request.execution_id,
            agent_id=request.agent_id,
            status=status,
            reason_code=reason_code if status != ExecutionStatus.SUCCEEDED else None,
            error_message=error_message,
            produced_artifacts=produced,
            collaboration_requests=collab_requests,
            collaboration_response=collab_response,
            conflicts_detected=conflicts,
            workspace_changes=WorkspaceChanges(modified_files=modified_files),
            usage=usage,
            harness_metadata=metadata,
            raw_output=final_text or None,
            notes=notes,
        )
