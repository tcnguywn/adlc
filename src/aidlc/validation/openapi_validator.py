"""OpenAPI 3.0 / 3.1 YAML validator for `api-contracts.yaml`."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from aidlc.definitions.loader import load_yaml_strict

_HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete", "head", "options"})
_ID_TOKEN_RE = re.compile(r"\b([A-Z]{2,5}-\d{3})\b")


@dataclass(frozen=True)
class OpenApiValidationResult:
    errors: list[str] = field(default_factory=list)
    defined_ids: list[str] = field(default_factory=list)
    referenced_ids: set[str] = field(default_factory=set)

    @property
    def valid(self) -> bool:
        return not self.errors


def validate_openapi_yaml(text: str, *, source: str = "api-contracts.yaml") -> OpenApiValidationResult:
    errors: list[str] = []
    try:
        doc = load_yaml_strict(text, source=source)
    except ValueError as exc:
        return OpenApiValidationResult(errors=[f"{source}: {exc}"])

    if not isinstance(doc, dict):
        return OpenApiValidationResult(errors=[f"{source}: root must be a YAML mapping."])

    version = doc.get("openapi")
    if not isinstance(version, str) or not (version.startswith("3.0") or version.startswith("3.1")):
        errors.append(f"{source}: 'openapi' must be a 3.0.x or 3.1.x string (got {version!r}).")

    info = doc.get("info")
    if not isinstance(info, dict) or not info.get("title") or not info.get("version"):
        errors.append(f"{source}: 'info' must include non-empty 'title' and 'version'.")

    paths = doc.get("paths")
    if not isinstance(paths, dict) or not paths:
        errors.append(f"{source}: 'paths' must be a non-empty mapping of endpoints.")
    else:
        for path_key, path_item in paths.items():
            if not isinstance(path_key, str) or not path_key.startswith("/"):
                errors.append(f"{source}: path key '{path_key}' must start with '/'.")
                continue
            if not isinstance(path_item, dict):
                errors.append(f"{source}: path '{path_key}' must map to an object.")
                continue
            ops = {k.lower(): v for k, v in path_item.items() if k.lower() in _HTTP_METHODS}
            if not ops:
                errors.append(f"{source}: path '{path_key}' defines no HTTP operations.")
            for method, op in ops.items():
                if not isinstance(op, dict) or not isinstance(op.get("responses"), dict) or not op["responses"]:
                    errors.append(f"{source}: {method.upper()} {path_key} must define non-empty 'responses'.")

    all_tokens = _ID_TOKEN_RE.findall(text)
    defined_ids = sorted({t for t in all_tokens if t.startswith("API-")})
    referenced_ids = {t for t in all_tokens if not t.startswith("API-")}

    return OpenApiValidationResult(errors=errors, defined_ids=defined_ids, referenced_ids=referenced_ids)
