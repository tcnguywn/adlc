"""Workspace & Git management package."""

from aidlc.workspace.git_ops import (
    GitDeliveryOutcome,
    SecretFinding,
    compute_tree_sha256,
    init_git_repo,
    scan_repo_for_secrets,
    validate_and_commit_git,
)
from aidlc.workspace.manager import WorkflowWorkspacePaths, WorkspaceManager

__all__ = [
    "GitDeliveryOutcome",
    "SecretFinding",
    "WorkflowWorkspacePaths",
    "WorkspaceManager",
    "compute_tree_sha256",
    "init_git_repo",
    "scan_repo_for_secrets",
    "validate_and_commit_git",
]
