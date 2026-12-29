"""Strict JSON parser & JSON Schema Draft 2020-12 validator."""

from __future__ import annotations

import json
import math
from typing import Any

from jsonschema import Draft202012Validator


def _no_duplicate_object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key detected: {key!r}")
        obj[key] = value
    return obj


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant forbidden: {token!r}")


def parse_json_strict(text: str) -> Any:
    """Parse JSON rejecting duplicate keys, NaN, and Infinity."""
    data = json.loads(
        text,
        object_pairs_hook=_no_duplicate_object_pairs,
        parse_constant=_reject_non_finite_constant,
    )
    _assert_finite(data)
    return data


def _assert_finite(value: Any) -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"Non-finite float forbidden: {value!r}")
    if isinstance(value, dict):
        for v in value.values():
            _assert_finite(v)
    elif isinstance(value, list):
        for v in value:
            _assert_finite(v)


def _check_no_external_refs(schema: Any) -> None:
    if isinstance(schema, dict):
        ref = schema.get("$ref")
        if isinstance(ref, str) and not ref.startswith("#"):
            raise ValueError(f"External $ref is forbidden in JSON Schema: {ref!r}")
        for v in schema.values():
            _check_no_external_refs(v)
    elif isinstance(schema, list):
        for item in schema:
            _check_no_external_refs(item)


def validate_json_against_schema(text: str, schema: dict[str, Any]) -> list[str]:
    """Return list of validation errors (empty when valid)."""
    errors: list[str] = []
    try:
        _check_no_external_refs(schema)
        payload = parse_json_strict(text)
    except (ValueError, json.JSONDecodeError) as exc:
        return [f"JSON parse error: {exc}"]

    validator = Draft202012Validator(schema)
    for err in sorted(validator.iter_errors(payload), key=lambda e: list(e.path)):
        path = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"JSON Schema violation at '{path}': {err.message}")
    return errors
