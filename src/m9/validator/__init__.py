"""Public shape checks only; no oracle or expected-answer access."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from m9.contracts import BoundaryError, canonical_json, strict_json_loads, validate_document

_KEYS = {"type", "properties", "required", "additionalProperties", "items",
         "minItems", "maxItems", "enum", "minimum", "maximum"}
_TYPES = {"object": dict, "array": list, "string": str, "integer": int,
          "boolean": bool, "null": type(None)}


def _equal(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return left.keys() == right.keys() and all(_equal(left[k], right[k]) for k in left)
    if type(left) is list:
        return len(left) == len(right) and all(_equal(a, b) for a, b in zip(left, right))
    return left == right


def _schema(schema: Any, depth: int = 0) -> None:
    if depth > 12 or type(schema) is not dict or set(schema) - _KEYS:
        raise BoundaryError("invalid_public_constraints")
    if "type" in schema and (type(schema["type"]) is not str or schema["type"] not in _TYPES):
        raise BoundaryError("invalid_public_constraints")
    for key in ("minItems", "maxItems", "minimum", "maximum"):
        if key in schema and (type(schema[key]) is not int or
                              (key.endswith("Items") and schema[key] < 0)):
            raise BoundaryError("invalid_public_constraints")
    for low, high in (("minItems", "maxItems"), ("minimum", "maximum")):
        if low in schema and high in schema and schema[low] > schema[high]:
            raise BoundaryError("invalid_public_constraints")
    if "additionalProperties" in schema and type(schema["additionalProperties"]) is not bool:
        raise BoundaryError("invalid_public_constraints")
    if "required" in schema:
        required = schema["required"]
        if type(required) is not list or any(type(k) is not str for k in required):
            raise BoundaryError("invalid_public_constraints")
        if len(required) != len(set(required)):
            raise BoundaryError("invalid_public_constraints")
    if "enum" in schema:
        if type(schema["enum"]) is not list or not schema["enum"]:
            raise BoundaryError("invalid_public_constraints")
        validate_document(schema["enum"])
    if "properties" in schema:
        if type(schema["properties"]) is not dict:
            raise BoundaryError("invalid_public_constraints")
        for key, child in schema["properties"].items():
            if type(key) is not str:
                raise BoundaryError("invalid_public_constraints")
            _schema(child, depth + 1)
    if "items" in schema:
        _schema(schema["items"], depth + 1)


def _pointer(path: str, key: str) -> str:
    return path + "/" + key.replace("~", "~0").replace("/", "~1")


def _check(value: Any, schema: dict, path: str, errors: list[dict[str, str]]) -> None:
    def fail(code: str, where: str = path) -> None:
        errors.append({"code": code, "path": where})

    if "type" in schema and type(value) is not _TYPES[schema["type"]]:
        fail("type_mismatch")
        return
    if "enum" in schema and not any(_equal(value, item) for item in schema["enum"]):
        fail("enum_mismatch")
    if type(value) is dict:
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                fail("required_missing", _pointer(path, key))
        for key in sorted(value):
            if key in properties:
                _check(value[key], properties[key], _pointer(path, key), errors)
            elif schema.get("additionalProperties", True) is False:
                fail("additional_property", _pointer(path, key))
    if type(value) is list:
        if "minItems" in schema and len(value) < schema["minItems"]:
            fail("min_items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            fail("max_items")
        if "items" in schema:
            for index, item in enumerate(value):
                _check(item, schema["items"], _pointer(path, str(index)), errors)
    if type(value) is int:
        if "minimum" in schema and value < schema["minimum"]:
            fail("below_minimum")
        if "maximum" in schema and value > schema["maximum"]:
            fail("above_maximum")


def validate_public(text: str, public_constraints: Mapping[str, object]) -> list[dict[str, str]]:
    """Reject unsupported schema configuration rather than silently ignoring it."""
    schema = dict(public_constraints)
    _schema(schema)
    try:
        value = strict_json_loads(text)
    except BoundaryError as exc:
        return [{"code": exc.code, "path": ""}]
    errors: list[dict[str, str]] = []
    _check(value, schema, "", errors)
    return [{"code": code, "path": path} for path, code in
            sorted({(row["path"], row["code"]) for row in errors})]


def bounded_feedback(diagnostics: Sequence[Mapping[str, str]], *,
                     tokenizer: Callable[[str], int], max_tokens: int = 256) -> str:
    """Count the exact serialized feedback, including its truncation marker."""
    if not diagnostics:
        result = "public_checks_passed"
        if tokenizer(result) > max_tokens:
            raise BoundaryError("feedback_budget_exceeded")
        return result
    rows = [{"code": c, "path": p} for p, c in
            sorted({(row["path"], row["code"]) for row in diagnostics})]
    result = canonical_json({"diagnostics": rows, "truncated": False})
    if tokenizer(result) <= max_tokens:
        return result
    kept: list[dict[str, str]] = []
    for row in rows:
        candidate = canonical_json({"diagnostics": kept + [row], "truncated": True})
        if tokenizer(candidate) > max_tokens:
            break
        kept.append(row)
    result = canonical_json({"diagnostics": kept, "truncated": True})
    if tokenizer(result) > max_tokens:
        raise BoundaryError("feedback_budget_exceeded")
    return result
