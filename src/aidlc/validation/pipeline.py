"""3-Tier Artifact Validation Pipeline (Ownership + Schema/Profile + Cross-Reference)."""

from __future__ import annotations

from dataclasses import dataclass, field

from aidlc.definitions import DefinitionRegistry
from aidlc.validation.cross_refs import ArtifactIdSummary, validate_cross_references
from aidlc.validation.json_validator import parse_json_strict
from aidlc.validation.markdown_profile import validate_markdown_artifact
from aidlc.validation.openapi_validator import validate_openapi_yaml


@dataclass(frozen=True)
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    summaries: dict[str, ArtifactIdSummary] = field(default_factory=dict)

    @property
    def valid(self) -> bool:
        return not self.errors


class ArtifactValidationPipeline:
    """Runs deterministic validation over a batch of artifacts."""

    def __init__(self, registry: DefinitionRegistry) -> None:
        self._registry = registry

    def validate_batch(
        self,
        artifacts: dict[str, tuple[str, str]],
        *,
        existing_upstream: dict[str, str] | None = None,
    ) -> ValidationReport:
        """Validate `artifacts`: mapping `artifact_key -> (created_by, text_content)`."""
        errors: list[str] = []
        summaries: dict[str, ArtifactIdSummary] = {}

        # Include upstream artifacts in summary index for cross-reference checks
        for up_key, up_text in (existing_upstream or {}).items():
            if up_key in self._registry.artifacts:
                summaries[up_key] = self._summarize_single(up_key, up_text, collect_errors=None)

        for key, (created_by, content) in artifacts.items():
            if key not in self._registry.artifacts:
                errors.append(f"Unknown artifact_key: '{key}'.")
                continue
            art_def = self._registry.get_artifact(key)
            # Tier 1: Ownership
            if created_by != art_def.owner_agent and not (created_by == "human" and art_def.owner_agent == "system"):
                errors.append(
                    f"Ownership violation for '{key}': created_by='{created_by}', expected '{art_def.owner_agent}'."
                )
            # Tier 2: Structural schema / profile
            summaries[key] = self._summarize_single(key, content, collect_errors=errors)

        # Tier 3: Cross-reference integrity
        errors.extend(validate_cross_references(summaries))
        return ValidationReport(errors=errors, summaries=summaries)

    def _summarize_single(
        self,
        key: str,
        content: str,
        *,
        collect_errors: list[str] | None,
    ) -> ArtifactIdSummary:
        art_def = self._registry.get_artifact(key)
        if art_def.format == "markdown":
            res = validate_markdown_artifact(content, art_def)
            if collect_errors is not None:
                collect_errors.extend(res.errors)
            return ArtifactIdSummary(
                artifact_key=key,
                defined_ids=res.defined_ids,
                referenced_ids=res.referenced_ids,
                raw_text=content,
            )
        if art_def.format == "openapi_yaml":
            oa = validate_openapi_yaml(content, source=key)
            if collect_errors is not None:
                collect_errors.extend(oa.errors)
            return ArtifactIdSummary(
                artifact_key=key,
                defined_ids=oa.defined_ids,
                referenced_ids=oa.referenced_ids,
                raw_text=content,
            )
        # JSON format
        try:
            parse_json_strict(content)
        except ValueError as exc:
            if collect_errors is not None:
                collect_errors.append(f"{key}: invalid JSON: {exc}")
        return ArtifactIdSummary(artifact_key=key, raw_text=content)
