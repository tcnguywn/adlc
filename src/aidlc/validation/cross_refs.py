"""Cross-reference traceability validator (`validate_cross_references`)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_ID_TOKEN_RE = re.compile(r"\b([A-Z]{2,5}-\d{3})\b")


@dataclass(frozen=True)
class ArtifactIdSummary:
    artifact_key: str
    defined_ids: list[str] = field(default_factory=list)
    referenced_ids: set[str] = field(default_factory=set)
    raw_text: str = ""


def validate_cross_references(summaries: dict[str, ArtifactIdSummary]) -> list[str]:
    """Check traceability links and detect orphan/invented upstream IDs across artifacts."""
    errors: list[str] = []

    all_defined: set[str] = set()
    for summary in summaries.values():
        all_defined.update(summary.defined_ids)

    # 1. No orphan upstream references (within the prefixes whose owning artifact is present)
    prefix_owners = {
        "GOAL": "product-brief.md",
        "FR": "requirements.md",
        "NFR": "requirements.md",
        "US": "user-stories.md",
        "AC": "acceptance-criteria.md",
        "BR": "business-rules.md",
        "ADR": "architecture-decisions.md",
        "MOD": "module-design.md",
        "API": "api-contracts.yaml",
        "DB": "database-design.md",
        "CON": "technical-constraints.md",
        "TASK": "task-status.md",
        "TC": "test-cases.md",
        "DEF": "defect-report.md",
    }

    for key, summary in summaries.items():
        for ref_id in sorted(summary.referenced_ids):
            prefix = ref_id.split("-", 1)[0]
            owner_key = prefix_owners.get(prefix)
            if owner_key and owner_key in summaries and ref_id not in all_defined:
                errors.append(
                    f"Cross-ref orphan ID in '{key}': references '{ref_id}' which is not defined in '{owner_key}'."
                )

    # 2. Phase 01: Every US-NNN must be covered by at least one AC-NNN in acceptance-criteria.md
    if "user-stories.md" in summaries and "acceptance-criteria.md" in summaries:
        us_ids = [i for i in summaries["user-stories.md"].defined_ids if i.startswith("US-")]
        ac_refs = summaries["acceptance-criteria.md"].referenced_ids
        for us_id in us_ids:
            if us_id not in ac_refs:
                errors.append(
                    f"Cross-ref coverage gap: '{us_id}' in user-stories.md is not referenced in acceptance-criteria.md."
                )

    # 3. Phase 03 QA: test-cases.md must cover 100% of approved AC-NNN
    if "acceptance-criteria.md" in summaries and "test-cases.md" in summaries:
        ac_ids = [i for i in summaries["acceptance-criteria.md"].defined_ids if i.startswith("AC-")]
        tc_tokens = set(_ID_TOKEN_RE.findall(summaries["test-cases.md"].raw_text))
        for ac_id in ac_ids:
            if ac_id not in tc_tokens:
                errors.append(
                    f"Cross-ref QA coverage gap: approved '{ac_id}' is not covered in test-cases.md."
                )

    return errors
