"""Deterministic self-healing tool-call parser and JSON Schema validator."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any

from aidlc.adapters.runtime.canonical import (
    CanonicalMessage,
    CanonicalRole,
    CanonicalToolCall,
    CanonicalToolDefinition,
    CanonicalToolError,
    SchemaValidationIssue,
)

_XML_WRAPPER_RE = re.compile(r"^<(tool_call|arguments)\b[^>]*>([\s\S]*?)</\1>$", re.IGNORECASE)
_FENCE_FULL_RE = re.compile(r"^```(?:[a-zA-Z0-9_-]+)?\s*\r?\n?([\s\S]*?)\r?\n?```$")
_FENCE_INNER_RE = re.compile(r"```(?:json|json5|javascript|js)?\s*\r?\n?([\s\S]*?)\r?\n?```", re.IGNORECASE)
_XML_FUNC_RE = re.compile(r"^<function=([A-Za-z0-9_.-]+)>([\s\S]*?)(?:</function>|$)", re.IGNORECASE)
_XML_PARAM_RE = re.compile(
    r"<parameter=([A-Za-z0-9_.-]+)>([\s\S]*?)(?:</parameter>|(?=<parameter=)|$)",
    re.IGNORECASE,
)
_XML_TOOL_BLOCK_RE = re.compile(r"<tool_call\b[^>]*>([\s\S]*?)(?:</tool_call>|$)", re.IGNORECASE)
_INT_RE = re.compile(r"^-?\d+$")
_NUM_RE = re.compile(r"^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")


@dataclass(frozen=True)
class ToolValidationOutcome:
    ok: bool
    tool_call: CanonicalToolCall | None = None
    error: CanonicalToolError | None = None
    tool_message: CanonicalMessage | None = None


@dataclass(frozen=True)
class ExtractedXmlToolCall:
    name: str
    raw_arguments: str
    repair_steps: tuple[str, ...]


def _describe_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _strip_wrappers(raw: str, steps: list[str]) -> str:
    current = raw.strip()

    xml_match = _XML_WRAPPER_RE.match(current)
    if xml_match:
        current = xml_match.group(2).strip()
        steps.append("strip_xml_wrapper")

    fence_match = _FENCE_FULL_RE.match(current)
    if fence_match:
        current = fence_match.group(1).strip()
        steps.append("strip_markdown_fences")
    elif "```" in current:
        inner = _FENCE_INNER_RE.search(current)
        if inner:
            current = inner.group(1).strip()
            steps.append("extract_fenced_block")
        elif current.startswith("```"):
            current = re.sub(r"^```(?:[a-zA-Z0-9_-]+)?\s*\r?\n?", "", current).strip()
            steps.append("strip_unclosed_markdown_fence")

    if not current.startswith("{") and "{" in current:
        first = current.find("{")
        last = current.rfind("}")
        if last > first:
            current = current[first : last + 1]
            steps.append("extract_outer_object")
        else:
            current = current[first:]
            steps.append("strip_leading_prose")

    return current


def _normalize_json_syntax(text: str, steps: list[str]) -> str:
    out: list[str] = []
    n = len(text)
    i = 0

    converted_single_quotes = False
    escaped_controls = False
    stripped_comments = False
    quoted_keys = False
    normalized_literals = False

    def _last_non_ws() -> str:
        for chunk in reversed(out):
            for ch in reversed(chunk):
                if not ch.isspace():
                    return ch
        return ""

    while i < n:
        ch = text[i]

        if ch == '"':
            out.append('"')
            i += 1
            while i < n:
                c = text[i]
                if c == "\\":
                    if i + 1 < n:
                        out.append(c)
                        out.append(text[i + 1])
                        i += 2
                    else:
                        out.append("\\\\")
                        i += 1
                    continue
                if c == '"':
                    out.append('"')
                    i += 1
                    break
                if c == "\n":
                    out.append("\\n")
                    escaped_controls = True
                elif c == "\r":
                    out.append("\\r")
                    escaped_controls = True
                elif c == "\t":
                    out.append("\\t")
                    escaped_controls = True
                elif ord(c) < 0x20:
                    out.append(f"\\u{ord(c):04x}")
                    escaped_controls = True
                else:
                    out.append(c)
                i += 1
            continue

        if ch == "'":
            converted_single_quotes = True
            out.append('"')
            i += 1
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    if nxt == "'":
                        out.append("'")
                    elif nxt == '"':
                        out.append('\\"')
                    else:
                        out.append("\\" + nxt)
                    i += 2
                    continue
                if c == "'":
                    out.append('"')
                    i += 1
                    break
                if c == '"':
                    out.append('\\"')
                elif c == "\n":
                    out.append("\\n")
                    escaped_controls = True
                elif c == "\r":
                    out.append("\\r")
                    escaped_controls = True
                elif c == "\t":
                    out.append("\\t")
                    escaped_controls = True
                else:
                    out.append(c)
                i += 1
            continue

        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            stripped_comments = True
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue

        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            stripped_comments = True
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue

        if ch.isalpha() or ch in {"_", "$"}:
            start = i
            i += 1
            while i < n and (text[i].isalnum() or text[i] in {"_", "$", "-"}):
                i += 1
            word = text[start:i]

            look = i
            while look < n and text[look].isspace():
                look += 1
            prev = _last_non_ws()

            if look < n and text[look] == ":" and prev in {"{", ","}:
                out.append(f'"{word}"')
                quoted_keys = True
            elif word == "True":
                out.append("true")
                normalized_literals = True
            elif word == "False":
                out.append("false")
                normalized_literals = True
            elif word in {"None", "undefined"}:
                out.append("null")
                normalized_literals = True
            else:
                out.append(word)
            continue

        out.append(ch)
        i += 1

    if converted_single_quotes:
        steps.append("convert_single_quotes")
    if escaped_controls:
        steps.append("escape_control_chars")
    if stripped_comments:
        steps.append("strip_comments")
    if quoted_keys:
        steps.append("quote_unquoted_keys")
    if normalized_literals:
        steps.append("normalize_literals")
    return "".join(out)


def _remove_trailing_commas(text: str, steps: list[str]) -> str:
    out: list[str] = []
    in_string = False
    escaped = False
    removed = False
    n = len(text)

    for i, ch in enumerate(text):
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            continue
        if ch == ",":
            j = i + 1
            while j < n and text[j].isspace():
                j += 1
            if j < n and text[j] in {"}", "]"}:
                removed = True
                continue
        out.append(ch)

    if removed:
        steps.append("remove_trailing_commas")
    return "".join(out)


def _balance_quotes_and_delimiters(text: str, steps: list[str]) -> str:
    result = text.strip()
    stack: list[str] = []
    in_string = False
    escaped = False

    for ch in result:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in {"{", "["}:
            stack.append(ch)
        elif (ch == "}" and stack and stack[-1] == "{") or (ch == "]" and stack and stack[-1] == "["):
            stack.pop()

    if in_string:
        if escaped:
            result = result[:-1]
        result += '"'
        steps.append("close_unclosed_quote")

    result = result.rstrip()
    if result.endswith(","):
        result = result[:-1].rstrip()
        steps.append("strip_dangling_comma")
    elif result.endswith(":"):
        result += " null"
        steps.append("fill_dangling_colon")

    if stack:
        result += "".join("}" if op == "{" else "]" for op in reversed(stack))
        steps.append("balance_delimiters")

    return result


def repair_and_parse_json_object(raw_input: str) -> tuple[dict[str, Any] | None, list[str], str | None]:
    """Return `(parsed_dict, repair_steps, error_message)`."""
    trimmed = raw_input.strip()
    if not trimmed:
        return {}, [], None

    try:
        direct = json.loads(trimmed)
        if isinstance(direct, dict):
            return direct, [], None
        if isinstance(direct, str) and direct.strip().startswith("{"):
            unwrapped = json.loads(direct)
            if isinstance(unwrapped, dict):
                return unwrapped, ["unwrap_double_encoded_json"], None
    except json.JSONDecodeError:
        pass

    steps: list[str] = []
    candidate = _strip_wrappers(raw_input, steps)
    candidate = _normalize_json_syntax(candidate, steps)
    candidate = _remove_trailing_commas(candidate, steps)
    candidate = _balance_quotes_and_delimiters(candidate, steps)
    candidate = _remove_trailing_commas(candidate, steps)

    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, str) and parsed.strip().startswith("{"):
            parsed = json.loads(parsed)
            steps.append("unwrap_double_encoded_json")
        if not isinstance(parsed, dict):
            return None, steps, f"Tool arguments must decode to a JSON object, got {_describe_type(parsed)}"
        return parsed, steps, None
    except json.JSONDecodeError as exc:
        applied = ", ".join(steps) or "none"
        return None, steps, f"Unable to parse tool arguments after repair ({applied}): {exc}"


def _allowed_types(schema: dict[str, Any]) -> list[str]:
    raw_type = schema.get("type")
    if raw_type is None:
        return []
    if isinstance(raw_type, list):
        return [str(t) for t in raw_type]
    return [str(raw_type)]


def _matches_type(value: Any, target: str) -> bool:
    if target == "null":
        return value is None
    if target == "boolean":
        return isinstance(value, bool)
    if target == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if target == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if target == "string":
        return isinstance(value, str)
    if target == "array":
        return isinstance(value, list)
    if target == "object":
        return isinstance(value, dict)
    return True


def _try_coerce(value: Any, types: list[str], path: str, steps: list[str]) -> Any:
    if not types or any(_matches_type(value, t) for t in types):
        return value

    if isinstance(value, str):
        trimmed = value.strip()
        if "integer" in types and _INT_RE.match(trimmed):
            steps.append(f"coerce_integer:{path}")
            return int(trimmed)
        if "number" in types and _NUM_RE.match(trimmed):
            parsed_f = float(trimmed)
            if math.isfinite(parsed_f):
                steps.append(f"coerce_number:{path}")
                return parsed_f
        if "boolean" in types:
            lower = trimmed.lower()
            if lower in {"true", "1"}:
                steps.append(f"coerce_boolean:{path}")
                return True
            if lower in {"false", "0"}:
                steps.append(f"coerce_boolean:{path}")
                return False
        if "null" in types and trimmed.lower() in {"", "null", "none"}:
            steps.append(f"coerce_null:{path}")
            return None
        if "array" in types and trimmed.startswith("["):
            try:
                arr = json.loads(trimmed)
                if isinstance(arr, list):
                    steps.append(f"coerce_json_array:{path}")
                    return arr
            except json.JSONDecodeError:
                pass
        if "object" in types and trimmed.startswith("{"):
            obj, _, err = repair_and_parse_json_object(trimmed)
            if obj is not None and err is None:
                steps.append(f"coerce_json_object:{path}")
                return obj

    if "string" in types and isinstance(value, (int, float, bool)):
        steps.append(f"coerce_string:{path}")
        return "true" if value is True else ("false" if value is False else str(value))

    if "array" in types and value is not None and not isinstance(value, list):
        steps.append(f"coerce_scalar_to_array:{path}")
        return [value]

    return value


def _coerce_and_validate(
    raw_value: Any,
    schema: dict[str, Any],
    path: str,
    issues: list[SchemaValidationIssue],
    steps: list[str],
) -> Any:
    variants = schema.get("anyOf") or schema.get("oneOf")
    if isinstance(variants, list) and variants and "type" not in schema:
        for variant in variants:
            if not isinstance(variant, dict):
                continue
            sub_issues: list[SchemaValidationIssue] = []
            sub_steps: list[str] = []
            coerced = _coerce_and_validate(raw_value, variant, path, sub_issues, sub_steps)
            if not sub_issues:
                steps.extend(sub_steps)
                return coerced
        issues.append(
            SchemaValidationIssue(
                path=path,
                code="TYPE_MISMATCH",
                expected=" | ".join(str(v.get("type", "schema")) for v in variants if isinstance(v, dict)),
                actual=_describe_type(raw_value),
                message=f"Value at '{path}' does not satisfy any allowed schema variant.",
            )
        )
        return raw_value

    types = _allowed_types(schema)
    value = _try_coerce(raw_value, types, path, steps)

    if types and not any(_matches_type(value, t) for t in types):
        issues.append(
            SchemaValidationIssue(
                path=path,
                code="TYPE_MISMATCH",
                expected=" | ".join(types),
                actual=_describe_type(value),
                message=f"Expected type {' | '.join(types)} at '{path}', received {_describe_type(value)}.",
            )
        )
        return value

    enum_values = schema.get("enum")
    if isinstance(enum_values, list) and enum_values and not any(
        value == allowed and type(value) is type(allowed) for allowed in enum_values
    ):
        issues.append(
            SchemaValidationIssue(
                path=path,
                code="ENUM_MISMATCH",
                expected=", ".join(json.dumps(e) for e in enum_values),
                actual=json.dumps(value),
                message=f"Value {json.dumps(value)} at '{path}' is not in enum {enum_values}.",
            )
        )

    if isinstance(value, str):
        min_len = schema.get("minLength")
        max_len = schema.get("maxLength")
        if isinstance(min_len, int) and len(value) < min_len:
            issues.append(
                SchemaValidationIssue(
                    path=path,
                    code="LENGTH_ERROR",
                    expected=f"minLength >= {min_len}",
                    actual=f"length {len(value)}",
                    message=f"String at '{path}' has length {len(value)}, minimum is {min_len}.",
                )
            )
        if isinstance(max_len, int) and len(value) > max_len:
            issues.append(
                SchemaValidationIssue(
                    path=path,
                    code="LENGTH_ERROR",
                    expected=f"maxLength <= {max_len}",
                    actual=f"length {len(value)}",
                    message=f"String at '{path}' has length {len(value)}, maximum is {max_len}.",
                )
            )

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if isinstance(minimum, (int, float)) and value < minimum:
            issues.append(
                SchemaValidationIssue(
                    path=path,
                    code="RANGE_ERROR",
                    expected=f">= {minimum}",
                    actual=str(value),
                    message=f"Number at '{path}' is {value}, minimum is {minimum}.",
                )
            )
        if isinstance(maximum, (int, float)) and value > maximum:
            issues.append(
                SchemaValidationIssue(
                    path=path,
                    code="RANGE_ERROR",
                    expected=f"<= {maximum}",
                    actual=str(value),
                    message=f"Number at '{path}' is {value}, maximum is {maximum}.",
                )
            )

    if isinstance(value, list):
        min_items = schema.get("minItems")
        max_items = schema.get("maxItems")
        if isinstance(min_items, int) and len(value) < min_items:
            issues.append(
                SchemaValidationIssue(
                    path=path,
                    code="LENGTH_ERROR",
                    expected=f"minItems >= {min_items}",
                    actual=f"{len(value)} items",
                    message=f"Array at '{path}' has {len(value)} items, minimum is {min_items}.",
                )
            )
        if isinstance(max_items, int) and len(value) > max_items:
            issues.append(
                SchemaValidationIssue(
                    path=path,
                    code="LENGTH_ERROR",
                    expected=f"maxItems <= {max_items}",
                    actual=f"{len(value)} items",
                    message=f"Array at '{path}' has {len(value)} items, maximum is {max_items}.",
                )
            )
        items_schema = schema.get("items")
        if isinstance(items_schema, dict):
            value = [
                _coerce_and_validate(item, items_schema, f"{path}[{idx}]", issues, steps)
                for idx, item in enumerate(value)
            ]

    if isinstance(value, dict):
        out_obj = dict(value)
        properties: dict[str, Any] = schema.get("properties") or {}
        required: list[str] = schema.get("required") or []

        for req_key in required:
            if req_key not in out_obj or out_obj[req_key] is None:
                prop_schema = properties.get(req_key)
                if isinstance(prop_schema, dict) and "default" in prop_schema:
                    out_obj[req_key] = prop_schema["default"]
                    steps.append(f"apply_default:{path}.{req_key}")
                else:
                    expected_type = prop_schema.get("type", "defined value") if isinstance(prop_schema, dict) else "any"
                    issues.append(
                        SchemaValidationIssue(
                            path=f"{path}.{req_key}",
                            code="REQUIRED_PROPERTY",
                            expected=str(expected_type),
                            actual="missing",
                            message=f"Missing required property '{req_key}' at '{path}'.",
                        )
                    )

        additional = schema.get("additionalProperties", True)
        for key, prop_val in list(out_obj.items()):
            child_path = f"{path}.{key}"
            if key in properties and isinstance(properties[key], dict):
                out_obj[key] = _coerce_and_validate(prop_val, properties[key], child_path, issues, steps)
            elif additional is False:
                issues.append(
                    SchemaValidationIssue(
                        path=child_path,
                        code="ADDITIONAL_PROPERTY",
                        expected=f"one of [{', '.join(sorted(properties))}]",
                        actual=key,
                        message=f"Unexpected property '{key}' at '{path}' (additionalProperties is false).",
                    )
                )
            elif isinstance(additional, dict):
                out_obj[key] = _coerce_and_validate(prop_val, additional, child_path, issues, steps)
        return out_obj

    return value


def build_tool_error_message(error: CanonicalToolError) -> CanonicalMessage:
    payload = {
        "error_type": "tool_call_validation_error",
        "tool_name": error.tool_name,
        "tool_call_id": error.tool_call_id,
        "message": error.message,
        "diagnostics": [d.model_dump() for d in error.diagnostics],
        "instruction": "Fix the invalid or missing arguments according to the diagnostics and re-invoke the tool.",
    }
    return CanonicalMessage(
        role=CanonicalRole.TOOL,
        tool_call_id=error.tool_call_id,
        tool_name=error.tool_name,
        is_error=True,
        content=json.dumps(payload, ensure_ascii=False),
    )


def repair_and_validate_tool_call(
    *,
    call_id: str,
    name: str,
    raw_arguments: str,
    tool_definitions: tuple[CanonicalToolDefinition, ...] | list[CanonicalToolDefinition],
    initial_repair_steps: tuple[str, ...] = (),
    extra_content: dict[str, Any] | None = None,
) -> ToolValidationOutcome:
    tool_def = next((t for t in tool_definitions if t.name == name), None)
    steps = list(initial_repair_steps)

    if tool_def is None:
        issue = SchemaValidationIssue(
            path="$",
            code="UNKNOWN_TOOL",
            expected=", ".join(sorted(t.name for t in tool_definitions)) or "(none)",
            actual=name,
            message=f"Tool '{name}' is not registered in available tool definitions.",
        )
        err = CanonicalToolError(
            tool_call_id=call_id,
            tool_name=name,
            raw_arguments=raw_arguments,
            diagnostics=(issue,),
            message=issue.message,
        )
        return ToolValidationOutcome(ok=False, error=err, tool_message=build_tool_error_message(err))

    parsed, parse_steps, parse_err = repair_and_parse_json_object(raw_arguments)
    steps.extend(parse_steps)

    if parsed is None or parse_err is not None:
        msg = parse_err or "Invalid JSON tool arguments."
        issue = SchemaValidationIssue(
            path="$",
            code="INVALID_JSON",
            expected="valid JSON object matching tool schema",
            actual=raw_arguments[:200],
            message=msg,
        )
        err = CanonicalToolError(
            tool_call_id=call_id,
            tool_name=name,
            raw_arguments=raw_arguments,
            diagnostics=(issue,),
            message=msg,
        )
        return ToolValidationOutcome(ok=False, error=err, tool_message=build_tool_error_message(err))

    issues: list[SchemaValidationIssue] = []
    validated = _coerce_and_validate(parsed, tool_def.parameters, "$", issues, steps)

    if issues or not isinstance(validated, dict):
        err = CanonicalToolError(
            tool_call_id=call_id,
            tool_name=name,
            raw_arguments=raw_arguments,
            diagnostics=tuple(issues),
            message=f"Tool '{name}' failed schema validation with {len(issues)} issue(s): "
            + " ".join(i.message for i in issues),
        )
        return ToolValidationOutcome(ok=False, error=err, tool_message=build_tool_error_message(err))

    return ToolValidationOutcome(
        ok=True,
        tool_call=CanonicalToolCall(
            id=call_id,
            name=name,
            arguments=validated,
            raw_arguments=raw_arguments,
            repaired=bool(steps),
            repair_steps=tuple(steps),
            extra_content=extra_content,
        ),
    )


def parse_qwen_xml_tool_body(body: str) -> ExtractedXmlToolCall | None:
    """Parse either JSON-in-XML or `<function=name><parameter=k>v</parameter></function>`."""
    trimmed = body.strip()
    if not trimmed:
        return None

    func_match = _XML_FUNC_RE.match(trimmed)
    if func_match:
        tool_name = func_match.group(1).strip()
        inner = func_match.group(2)
        args: dict[str, Any] = {}
        for match in _XML_PARAM_RE.finditer(inner):
            key = match.group(1).strip()
            val = re.sub(r"^\r?\n", "", match.group(2))
            val = re.sub(r"\r?\n$", "", val)
            args[key] = val
        return ExtractedXmlToolCall(
            name=tool_name,
            raw_arguments=json.dumps(args, ensure_ascii=False),
            repair_steps=("parse_qwen_xml_function_tag",),
        )

    parsed, parse_steps, err = repair_and_parse_json_object(trimmed)
    if parsed is None or err is not None:
        return None

    name_val = parsed.get("name") or parsed.get("function") or parsed.get("tool")
    if not isinstance(name_val, str) or not name_val.strip():
        return None

    raw_args = parsed.get("arguments")
    if raw_args is None:
        raw_args = parsed.get("parameters", parsed.get("args", {}))
    raw_args_str = raw_args if isinstance(raw_args, str) else json.dumps(raw_args, ensure_ascii=False)
    return ExtractedXmlToolCall(
        name=name_val.strip(),
        raw_arguments=raw_args_str,
        repair_steps=("parse_qwen_xml_json_tag", *parse_steps),
    )


def extract_qwen_xml_tool_calls(text: str) -> tuple[str, list[ExtractedXmlToolCall]]:
    extracted: list[ExtractedXmlToolCall] = []

    def _replace(match: re.Match[str]) -> str:
        parsed = parse_qwen_xml_tool_body(match.group(1))
        if parsed is not None:
            extracted.append(parsed)
            return ""
        return match.group(0)

    cleaned = _XML_TOOL_BLOCK_RE.sub(_replace, text).strip()
    return cleaned, extracted
