"""Deterministic Git operations, `tree_sha256`, SecretScanner, and Phase 04 Delivery commit."""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from aidlc.contracts.enums import ReasonCode

DEFAULT_GITIGNORE = """# AI-DLC standard ignores
.env
.env.*
!.env.example
.venv/
__pycache__/
*.py[cod]
node_modules/
.pytest_cache/
.mypy_cache/
.ruff_cache/
dist/
build/
"""

_IGNORED_DIR_NAMES = frozenset({".git", ".venv", "__pycache__", "node_modules", ".pytest_cache", ".mypy_cache"})

_FORBIDDEN_FILENAMES = frozenset({".env", ".env.local", ".env.production", "id_rsa", "id_ed25519"})
_FORBIDDEN_SUFFIXES = (".pem", ".key", ".p12")

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("api_key_sk", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github_pat", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("deepseek_env_assign", re.compile(r"(?i)DEEPSEEK_API_KEY\s*=\s*(?!your-)[A-Za-z0-9_-]{12,}")),
)


@dataclass(frozen=True)
class SecretFinding:
    path: str
    rule: str


@dataclass(frozen=True)
class GitDeliveryOutcome:
    succeeded: bool
    commit_sha: str | None = None
    tree_sha256: str | None = None
    reason_code: ReasonCode | None = None
    error_message: str | None = None
    secret_findings: list[SecretFinding] = field(default_factory=list)


def _run_git(repo_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def init_git_repo(repo_dir: Path, *, default_branch: str = "main") -> None:
    """Initialize a clean Git repository with standard .gitignore and local author config."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    if not (repo_dir / ".git").exists():
        res = _run_git(repo_dir, "init", "-b", default_branch)
        if res.returncode != 0:
            _run_git(repo_dir, "init")
            _run_git(repo_dir, "checkout", "-B", default_branch)
    _run_git(repo_dir, "config", "user.name", "AI-DLC Delivery Bot")
    _run_git(repo_dir, "config", "user.email", "aidlc-bot@local")
    gitignore = repo_dir / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text(DEFAULT_GITIGNORE, encoding="utf-8")


def _iter_repo_files(repo_dir: Path) -> list[Path]:
    files: list[Path] = []
    if not repo_dir.exists():
        return files
    for path in sorted(repo_dir.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(repo_dir).parts
        if any(part in _IGNORED_DIR_NAMES for part in rel_parts):
            continue
        files.append(path)
    return files


def compute_tree_sha256(repo_dir: Path) -> str:
    """Compute a deterministic SHA-256 over all project source/test/doc files in `repo_dir`."""
    hasher = hashlib.sha256()
    for file_path in _iter_repo_files(repo_dir):
        rel = file_path.relative_to(repo_dir).as_posix()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(file_path.read_bytes())
        hasher.update(b"\x00")
    return hasher.hexdigest()


def scan_repo_for_secrets(repo_dir: Path) -> list[SecretFinding]:
    """Scan repo files for forbidden credential files or hardcoded secret patterns."""
    findings: list[SecretFinding] = []
    for file_path in _iter_repo_files(repo_dir):
        rel = file_path.relative_to(repo_dir).as_posix()
        name = file_path.name
        if name in _FORBIDDEN_FILENAMES or (name.startswith(".env.") and name != ".env.example"):
            findings.append(SecretFinding(path=rel, rule="forbidden_env_or_key_file"))
            continue
        if name.endswith(_FORBIDDEN_SUFFIXES):
            findings.append(SecretFinding(path=rel, rule="forbidden_key_extension"))
            continue
        try:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for rule_name, pattern in _SECRET_PATTERNS:
            if pattern.search(text):
                findings.append(SecretFinding(path=rel, rule=rule_name))
    return findings


def validate_and_commit_git(
    *,
    repo_dir: Path,
    project_name: str,
    workflow_id: str,
    approval_manifest_sha256: str,
    expected_tree_sha256: str,
    qa_report_version: int,
) -> GitDeliveryOutcome:
    """Phase 04 deterministic Git delivery gate: verify tree SHA, scan secrets, create Conventional Commit."""
    if not (repo_dir / ".git").exists():
        return GitDeliveryOutcome(
            succeeded=False,
            reason_code=ReasonCode.GIT_COMMIT_FAILED,
            error_message=f"Directory '{repo_dir}' is not a Git repository.",
        )

    actual_tree_sha = compute_tree_sha256(repo_dir)
    if actual_tree_sha != expected_tree_sha256:
        return GitDeliveryOutcome(
            succeeded=False,
            tree_sha256=actual_tree_sha,
            reason_code=ReasonCode.GIT_COMMIT_FAILED,
            error_message=(
                f"Verified tree_sha256 mismatch: expected '{expected_tree_sha256}', got '{actual_tree_sha}'."
            ),
        )

    findings = scan_repo_for_secrets(repo_dir)
    if findings:
        summary = ", ".join(f"{f.path}({f.rule})" for f in findings)
        return GitDeliveryOutcome(
            succeeded=False,
            tree_sha256=actual_tree_sha,
            reason_code=ReasonCode.SECRET_LEAK_DETECTED,
            error_message=f"Secret leak(s) blocked Git commit: {summary}",
            secret_findings=findings,
        )

    add_res = _run_git(repo_dir, "add", "-A")
    if add_res.returncode != 0:
        _run_git(repo_dir, "reset")
        return GitDeliveryOutcome(
            succeeded=False,
            tree_sha256=actual_tree_sha,
            reason_code=ReasonCode.GIT_COMMIT_FAILED,
            error_message=f"git add failed: {add_res.stderr.strip()}",
        )

    commit_msg = (
        f"feat(aidlc): deliver verified MVP for {project_name}\n\n"
        f"Workflow-Id: {workflow_id}\n"
        f"Requirements-Approval-SHA: {approval_manifest_sha256}\n"
        f"Verified-Tree-SHA: {actual_tree_sha}\n"
        f"QA-Report-Version: v{qa_report_version}\n"
    )
    commit_res = _run_git(repo_dir, "commit", "-m", commit_msg)
    if commit_res.returncode != 0:
        _run_git(repo_dir, "reset")
        return GitDeliveryOutcome(
            succeeded=False,
            tree_sha256=actual_tree_sha,
            reason_code=ReasonCode.GIT_COMMIT_FAILED,
            error_message=f"git commit failed: {(commit_res.stderr or commit_res.stdout).strip()}",
        )

    rev_res = _run_git(repo_dir, "rev-parse", "HEAD")
    commit_sha = rev_res.stdout.strip() if rev_res.returncode == 0 else None
    return GitDeliveryOutcome(
        succeeded=True,
        commit_sha=commit_sha,
        tree_sha256=actual_tree_sha,
    )
