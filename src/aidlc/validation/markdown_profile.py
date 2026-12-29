"""Markdown Profile validator: YAML front-matter, exact H2 section order, and PREFIX-NNN IDs."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from aidlc.definitions.loader import load_yaml_strict
from aidlc.definitions.models import ArtifactDefinition

_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|\Z)", re.DOTALL)
_H2_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_ID_TOKEN_RE = re.compile(r"\b([A-Z]{2,5}-\d{3})\b")
_DEFINED_ID_LINE_RE = re.compile(r"^\s*(?:[-*]|\d+\.|#{3,4})\s*(?:\*\*)?([A-Z]{2,5}-\d{3})(?:\*\*)?\b")

REQUIRED_FRONTMATTER_KEYS: tuple[str, ...] = (
    "artifact_key",
    "schema",
    "version",
    "created_by",
    "dependencies",
)


@dataclass(frozen=True)
class MarkdownValidationResult:
    errors: list[str] = field(default_factory=list)
    frontmatter: dict[str, Any] = field(default_factory=dict)
    h2_sections: list[str] = field(default_factory=list)
    defined_ids: list[str] = field(default_factory=list)
    referenced_ids: set[str] = field(default_factory=set)

    @property
    def valid(self) -> bool:
        return not self.errors


def validate_markdown_artifact(text: str, definition: ArtifactDefinition) -> MarkdownValidationResult:
    errors: list[str] = []
    frontmatter: dict[str, Any] = {}

    match = _FRONTMATTER_RE.match(text)
    if not match:
        errors.append(f"{definition.artifact_key}: missing required YAML front-matter block (`--- ... ---`).")
        body = text
    else:
        raw_fm = match.group(1)
        body = text[match.end() :]
        try:
            parsed_fm = load_yaml_strict(raw_fm, source=f"{definition.artifact_key}#frontmatter")
        except ValueError as exc:
            errors.append(f"{definition.artifact_key}: invalid YAML front-matter: {exc}")
            parsed_fm = None

        if isinstance(parsed_fm, dict):
            frontmatter = parsed_fm
            for req_key in REQUIRED_FRONTMATTER_KEYS:
                if req_key not in frontmatter:
                    errors.append(f"{definition.artifact_key}: front-matter missing required key '{req_key}'.")
            if frontmatter.get("artifact_key") != definition.artifact_key:
                errors.append(
                    f"{definition.artifact_key}: front-matter artifact_key={frontmatter.get('artifact_key')!r} "
                    f"does not match expected '{definition.artifact_key}'."
                )
            expected_schema = f"{definition.schema_id}@{definition.schema_version}"
            if frontmatter.get("schema") not in {expected_schema, definition.schema_id}:
                errors.append(
                    f"{definition.artifact_key}: front-matter schema={frontmatter.get('schema')!r} "
                    f"expected '{expected_schema}'."
                )
        else:
            errors.append(f"{definition.artifact_key}: YAML front-matter must be a mapping.")

    h2_sections = [m.group(1).strip() for m in _H2_RE.finditer(body)]

    # Verify required H2 sections appear in exact schema order
    if definition.required_sections:
        cursor = 0
        for req_sec in definition.required_sections:
            found_idx: int | None = None
            for idx in range(cursor, len(h2_sections)):
                if h2_sections[idx].lower() == req_sec.lower():
                    found_idx = idx
                    break
            if found_idx is None:
                errors.append(
                    f"{definition.artifact_key}: missing or out-of-order required H2 section '## {req_sec}'."
                )
            else:
                cursor = found_idx + 1

    # Extract defined IDs (for owned prefixes) & all referenced IDs
    owned_prefixes = set(definition.id_prefixes)
    defined_ids: list[str] = []
    seen_defined: set[str] = set()
    referenced_ids: set[str] = set()

    for line in body.splitlines():
        def_match = _DEFINED_ID_LINE_RE.match(line)
        if def_match:
            token = def_match.group(1)
            prefix = token.split("-", 1)[0]
            if prefix in owned_prefixes:
                if token in seen_defined:
                    errors.append(f"{definition.artifact_key}: duplicate ID definition '{token}'.")
                else:
                    seen_defined.add(token)
                    defined_ids.append(token)

        for tok in _ID_TOKEN_RE.findall(line):
            referenced_ids.add(tok)

    # Also treat any occurrence of owned prefix as defined if no bullet/heading form was used
    if owned_prefixes and not defined_ids:
        for tok in _ID_TOKEN_RE.findall(body):
            prefix = tok.split("-", 1)[0]
            if prefix in owned_prefixes and tok not in seen_defined:
                seen_defined.add(tok)
                defined_ids.append(tok)

    # Referenced IDs exclude self-defined IDs
    external_refs = referenced_ids - seen_defined

    return MarkdownValidationResult(
        errors=errors,
        frontmatter=frontmatter,
        h2_sections=h2_sections,
        defined_ids=defined_ids,
        referenced_ids=external_refs,
    )
