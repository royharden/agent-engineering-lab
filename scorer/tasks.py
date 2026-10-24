"""Fixed, separate authored public/private fixture collections (not custody)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, Mapping

from m9.contracts import (
    BoundaryError, MAX_DOCUMENT_BYTES, SAMPLE_LABEL, STRATA, bounded_local_path,
    canonical_json, opaque_id, public_task_dict, strict_json_loads, validate_document,
)

_ROOT = Path(__file__).absolute().parent.parent
_MAX_CORPUS_BYTES = 262144
_KINDS = {"value", "type", "keys", "array_order", "preservation"}
_KEYWORDS = {
    "type", "properties", "required", "additionalProperties", "items",
    "minItems", "maxItems", "enum", "minimum", "maximum",
}
_TYPES = {"object", "array", "string", "integer", "boolean", "null"}


def pointer(document: Any, path: str) -> Any:
    """Resolve an exact RFC6901 pointer; missing is never equivalent to null."""
    if type(path) is not str or (path and not path.startswith("/")):
        raise BoundaryError("invalid_private_task")
    value = document
    if not path:
        return value
    for raw in path[1:].split("/"):
        # Reject invalid escape sequences instead of accepting a second spelling.
        cursor = 0
        while cursor < len(raw):
            if raw[cursor] == "~":
                if cursor + 1 == len(raw) or raw[cursor + 1] not in "01":
                    raise BoundaryError("invalid_private_task")
                cursor += 2
            else:
                cursor += 1
        key = raw.replace("~1", "/").replace("~0", "~")
        if type(value) is dict and key in value:
            value = value[key]
        elif type(value) is list and key.isascii() and key.isdecimal():
            if (len(key) > 1 and key.startswith("0")) or len(key) > 8:
                raise BoundaryError("invalid_private_task")
            index = int(key)
            if index >= len(value):
                raise BoundaryError("invalid_private_task")
            value = value[index]
        else:
            raise BoundaryError("invalid_private_task")
    return value


def _schema(schema: Any) -> None:
    """Validate vocabulary only; public predicate execution belongs to W1."""
    if type(schema) is not dict or not set(schema) <= _KEYWORDS:
        raise BoundaryError("invalid_public_constraints")
    if schema.get("type") not in _TYPES:
        raise BoundaryError("invalid_public_constraints")
    if "properties" in schema:
        if type(schema["properties"]) is not dict:
            raise BoundaryError("invalid_public_constraints")
        for nested in schema["properties"].values():
            _schema(nested)
    if "items" in schema:
        _schema(schema["items"])
    if "required" in schema:
        required = schema["required"]
        if (type(required) is not list or any(type(k) is not str for k in required)
                or len(set(required)) != len(required)
                or not set(required) <= set(schema.get("properties", {}))):
            raise BoundaryError("invalid_public_constraints")
    if "additionalProperties" in schema and type(schema["additionalProperties"]) is not bool:
        raise BoundaryError("invalid_public_constraints")
    for key in ("minItems", "maxItems", "minimum", "maximum"):
        if key in schema and type(schema[key]) is not int:
            raise BoundaryError("invalid_public_constraints")
    for key in ("minItems", "maxItems"):
        if key in schema and schema[key] < 0:
            raise BoundaryError("invalid_public_constraints")
    for lower, upper in (("minItems", "maxItems"), ("minimum", "maximum")):
        if lower in schema and upper in schema and schema[lower] > schema[upper]:
            raise BoundaryError("invalid_public_constraints")
    if "enum" in schema and (type(schema["enum"]) is not list or not schema["enum"]):
        raise BoundaryError("invalid_public_constraints")


def validate_pair(public_task: Mapping[str, Any], private_task: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the authored specification without executing a transformation."""
    public = public_task_dict(dict(public_task))
    _schema(public["public_constraints"])
    if set(private_task) != {"task_id", "stratum", "mode", "expected", "assertions", "provenance"}:
        raise BoundaryError("invalid_private_task")
    if (private_task["task_id"] != public["task_id"]
            or private_task["stratum"] != public["stratum"]
            or private_task["mode"] != "sample"):
        raise BoundaryError("private_task_mismatch")
    expected = validate_document(private_task["expected"])
    if len(canonical_json(expected).encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise BoundaryError("invalid_private_task")
    provenance = private_task["provenance"]
    if (type(provenance) is not dict or set(provenance) != {
            "source", "split", "author_app_callsign", "independent_review", "custody", "label"}
            or provenance["source"] != "authored_synthetic"
            or provenance["split"] not in ("dev", "sample")
            or provenance["independent_review"] != "pending"
            or provenance["custody"] != "not_held_out"
            or provenance["label"] != SAMPLE_LABEL
            or type(provenance["author_app_callsign"]) is not str):
        raise BoundaryError("invalid_private_task")
    assertions = private_task["assertions"]
    if type(assertions) is not list or not 1 <= len(assertions) <= 64:
        raise BoundaryError("invalid_private_task")
    ids: set[str] = set()
    root = False
    for row in assertions:
        if type(row) is not dict or set(row) != {"assertion_id", "path", "kind", "validator_catchable"}:
            raise BoundaryError("invalid_private_task")
        opaque_id(row["assertion_id"])
        if (row["assertion_id"] in ids or row["kind"] not in _KINDS
                or type(row["validator_catchable"]) is not bool):
            raise BoundaryError("invalid_private_task")
        ids.add(row["assertion_id"])
        target = pointer(expected, row["path"])
        if row["kind"] == "keys" and type(target) is not dict:
            raise BoundaryError("invalid_private_task")
        if row["kind"] == "array_order" and type(target) is not list:
            raise BoundaryError("invalid_private_task")
        if row["kind"] == "preservation":
            # Equality via canonical bytes keeps Boolean/integer types distinct.
            if canonical_json(pointer(public["input"], row["path"])) != canonical_json(target):
                raise BoundaryError("invalid_private_task")
        if row["kind"] == "value" and row["path"] == "":
            if row["validator_catchable"]:
                raise BoundaryError("invalid_private_task")
            root = True
    if not root:
        raise BoundaryError("invalid_private_task")
    return public


def _load_sample_tasks(split: str) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Load only fixed authored examples; caller must keep the two returns separate."""
    if split not in ("dev", "sample"):
        raise BoundaryError("invalid_split")
    collections = []
    for name in ("public", "private"):
        path = bounded_local_path(_ROOT, f"fixtures/{split}/{name}.json")
        with path.open("rb") as stream:
            raw = stream.read(_MAX_CORPUS_BYTES + 1)
        rows = strict_json_loads(raw, max_bytes=_MAX_CORPUS_BYTES)
        if type(rows) is not list:
            raise BoundaryError("invalid_corpus")
        collections.append(rows)
    publics, privates = collections
    count = 12 if split == "dev" else 6
    if len(publics) != count or len(privates) != count:
        raise BoundaryError("invalid_corpus")
    private_map: dict[str, dict[str, Any]] = {}
    for private in privates:
        if type(private) is not dict or type(private.get("task_id")) is not str:
            raise BoundaryError("invalid_corpus")
        task_id = opaque_id(private["task_id"])
        if task_id in private_map:
            raise BoundaryError("invalid_corpus")
        private_map[task_id] = private
    public_rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for public in publics:
        if type(public) is not dict or type(public.get("task_id")) is not str:
            raise BoundaryError("invalid_corpus")
        task_id = public["task_id"]
        if task_id in seen or task_id not in private_map:
            raise BoundaryError("invalid_corpus")
        seen.add(task_id)
        paired = private_map[task_id]
        provenance = paired.get("provenance")
        if type(provenance) is not dict or provenance.get("split") != split:
            raise BoundaryError("invalid_corpus")
        public_rows.append(validate_pair(public, paired))
    if set(private_map) != seen or Counter(row["stratum"] for row in public_rows) != {
            stratum: count // 3 for stratum in STRATA}:
        raise BoundaryError("invalid_corpus")
    return public_rows, private_map


def load_sample_tasks(split: str = "sample") -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Expose only safe error codes, never validation input or raw filesystem errors."""
    try:
        return _load_sample_tasks(split)
    except BoundaryError as error:
        raise BoundaryError(error.code) from None
    except Exception:
        # Validation libraries include offending values in their exception text;
        # private fixture content must not escape through this public boundary.
        raise BoundaryError("invalid_corpus") from None
