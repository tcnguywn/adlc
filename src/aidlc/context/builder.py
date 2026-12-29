"""ContextBuilder: effective_loading() across 5 LoadingPolicies + STALE checks + fail-closed token budget."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from aidlc.artifacts.store import ArtifactStore
from aidlc.contracts.enums import LoadingPolicy, ReasonCode
from aidlc.definitions import DefinitionRegistry

_H2_SPLIT_RE = re.compile(r"(?m)^(?=##\s+)")
_H2_TITLE_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_ID_TOKEN_RE = re.compile(r"\b([A-Z]{2,5}-\d{3})\b")


@dataclass(frozen=True)
class ContextInputSpec:
    artifact_key: str
    loading_policy: LoadingPolicy | None = None
    required: bool = True
    section_filter_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ResolvedContextItem:
    artifact_id: str
    artifact_key: str
    version: int
    sha256: str
    status: str
    effective_policy: LoadingPolicy
    rendered_text: str
    estimated_tokens: int


@dataclass(frozen=True)
class BuiltContextPayload:
    ok: bool
    reason_code: ReasonCode | None = None
    error_message: str | None = None
    items: list[ResolvedContextItem] = field(default_factory=list)
    total_estimated_tokens: int = 0


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return math.ceil(len(text.encode("utf-8")) / 4)


def _render_filtered(text: str, filter_ids: list[str]) -> str:
    if not filter_ids:
        return text
    blocks = _H2_SPLIT_RE.split(text)
    kept: list[str] = []
    targets = [t.upper() for t in filter_ids]
    for idx, block in enumerate(blocks):
        if idx == 0 and block.startswith("---"):
            kept.append(block.strip())
            continue
        upper = block.upper()
        if any(t in upper for t in targets):
            kept.append(block.strip())
    return "\n\n".join(kept) if kept else f"(No sections matched filter IDs: {', '.join(filter_ids)})"


def _render_summary(text: str) -> str:
    headings = [m.group(1).strip() for m in _H2_TITLE_RE.finditer(text)]
    ids = sorted(set(_ID_TOKEN_RE.findall(text)))
    lines = ["### Summary Projection"]
    if headings:
        lines.append("Sections: " + ", ".join(headings))
    if ids:
        lines.append("Defined/Referenced IDs: " + ", ".join(ids[:40]))
    return "\n".join(lines)


class ContextBuilder:
    """Resolves versioned artifacts deterministically with fail-closed token budgets."""

    def __init__(self, registry: DefinitionRegistry, store: ArtifactStore) -> None:
        self._registry = registry
        self._store = store

    async def build(
        self,
        session: AsyncSession,
        *,
        workflow_id: str,
        inputs: list[ContextInputSpec],
        max_input_tokens: int,
    ) -> BuiltContextPayload:
        resolved: list[ResolvedContextItem] = []
        total_tokens = 0

        for spec in inputs:
            artifact = await self._store.get_latest(
                session,
                workflow_id=workflow_id,
                artifact_key=spec.artifact_key,
            )
            if artifact is None:
                if spec.required:
                    return BuiltContextPayload(
                        ok=False,
                        reason_code=ReasonCode.MISSING_CONTEXT,
                        error_message=f"Required input artifact '{spec.artifact_key}' is missing.",
                    )
                continue

            if artifact.status == "STALE":
                return BuiltContextPayload(
                    ok=False,
                    reason_code=ReasonCode.STALE_ARTIFACT,
                    error_message=f"Input artifact '{spec.artifact_key}' v{artifact.version} is STALE.",
                )

            art_def = self._registry.get_artifact(spec.artifact_key)
            policy = spec.loading_policy or art_def.default_loading_policy

            if policy == LoadingPolicy.METADATA_ONLY:
                rendered = (
                    f"[METADATA_ONLY] artifact_id={artifact.artifact_id} key={artifact.artifact_key} "
                    f"v{artifact.version} status={artifact.status} sha256={artifact.sha256}"
                )
            elif policy == LoadingPolicy.ON_DEMAND:
                rendered = (
                    f"[ON_DEMAND] key={artifact.artifact_key} v{artifact.version} "
                    f"uri={artifact.content_uri} sha256={artifact.sha256[:12]}"
                )
            else:
                raw_text = self._store.read_verified_text(artifact)
                if policy == LoadingPolicy.EAGER:
                    rendered = raw_text
                elif policy == LoadingPolicy.FILTERED:
                    rendered = _render_filtered(raw_text, spec.section_filter_ids)
                else:  # SUMMARY
                    rendered = _render_summary(raw_text)

            tokens = estimate_tokens(rendered)
            total_tokens += tokens
            resolved.append(
                ResolvedContextItem(
                    artifact_id=artifact.artifact_id,
                    artifact_key=artifact.artifact_key,
                    version=artifact.version,
                    sha256=artifact.sha256,
                    status=artifact.status,
                    effective_policy=policy,
                    rendered_text=rendered,
                    estimated_tokens=tokens,
                )
            )

        # Fail-closed budget enforcement — never silently truncate required context
        if total_tokens > max_input_tokens:
            return BuiltContextPayload(
                ok=False,
                reason_code=ReasonCode.CONTEXT_BUDGET_EXCEEDED,
                error_message=(
                    f"Resolved context requires ~{total_tokens} tokens, exceeding budget {max_input_tokens}."
                ),
                items=resolved,
                total_estimated_tokens=total_tokens,
            )

        return BuiltContextPayload(ok=True, items=resolved, total_estimated_tokens=total_tokens)
