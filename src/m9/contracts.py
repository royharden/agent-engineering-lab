"""Neutral wire boundaries; no validator/oracle semantics or provider access.

Source-only construction: runtime and independent common-mode checks deferred.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SAMPLE_LABEL = "SAMPLE / SIMULATED — not measured research"
MAX_DOCUMENT_BYTES = 4096
MAX_DEPTH = 12
MAX_INTEGER = 2**53 - 1
MAX_INPUT_TOKENS = 4000
MAX_OUTPUT_TOKENS = 2000
MAX_FEEDBACK_TOKENS = 256
MAX_GOLD_TOKENS = 1500
CONDITIONS = ("B0", "B1")
STRATA = ("nested_updates", "conditional_changes", "interacting_constraints")
FAILURE_PRECEDENCE = (
    "input_budget_exceeded", "provider_failure", "truncated_output", "refusal",
    "oversize_output", "duplicate_keys", "malformed_json", "schema_invalid",
    "validator_passed_oracle_failed", "oracle_failed",
)
Mode = Literal["sample", "live"]


class BoundaryError(ValueError):
    """A bounded, safe machine code rather than raw parser/provider text."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise BoundaryError("duplicate_keys")
        result[key] = value
    return result


def _no_float(_: str) -> Any:
    raise BoundaryError("schema_invalid")


def validate_document(value: Any, depth: int = 0) -> Any:
    """Validate JSON wire types, without imposing task schema or correctness."""
    if depth > MAX_DEPTH:
        raise BoundaryError("schema_invalid")
    if value is None or type(value) is bool:
        return value
    if type(value) is int:
        if abs(value) > MAX_INTEGER:
            raise BoundaryError("schema_invalid")
        return value
    if type(value) is str:
        try:
            value.encode("utf-8", errors="strict")
        except UnicodeError:
            raise BoundaryError("malformed_json") from None
        return value
    if type(value) is list:
        for item in value:
            validate_document(item, depth + 1)
        return value
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise BoundaryError("schema_invalid")
            validate_document(key, depth + 1)
            validate_document(item, depth + 1)
        return value
    raise BoundaryError("schema_invalid")


def strict_json_loads(raw: str | bytes, *, max_bytes: int = MAX_DOCUMENT_BYTES) -> Any:
    """Reject oversized input before decoding and preserve exact scalar types."""
    try:
        encoded = raw.encode("utf-8", errors="strict") if isinstance(raw, str) else raw
        if not isinstance(encoded, bytes):
            raise BoundaryError("malformed_json")
        if len(encoded) > max_bytes:
            raise BoundaryError("oversize_output")
        text = encoded.decode("utf-8", errors="strict")
        value = json.loads(text, object_pairs_hook=_pairs, parse_float=_no_float,
                           parse_constant=_no_float)
        return validate_document(value)
    except BoundaryError:
        raise
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError):
        raise BoundaryError("malformed_json") from None


def canonical_json(value: Any) -> str:
    """Stable metadata/report serialization; rejects nonfinite JSON numbers."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def metadata_json_loads(raw: bytes, *, max_bytes: int = 32 * 1024 * 1024) -> Any:
    """Bounded evidence metadata, allowing finite metric floats, never task JSON.

    Transformation documents MUST use strict_json_loads instead. Decimal money
    remains strings and is validated by its owning accounting/analysis boundary.
    """
    def finite_float(text: str) -> float:
        value = float(text)
        if not math.isfinite(value):
            raise BoundaryError("invalid_metadata")
        return value

    if len(raw) > max_bytes:
        raise BoundaryError("metadata_too_large")
    try:
        return json.loads(raw.decode("utf-8", errors="strict"),
                          object_pairs_hook=_pairs, parse_float=finite_float,
                          parse_constant=_no_float)
    except BoundaryError:
        raise
    except (UnicodeError, ValueError, RecursionError):
        raise BoundaryError("invalid_metadata") from None


def content_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def artifact_hash(text: str | None) -> str:
    return hashlib.sha256((text if text is not None else "").encode("utf-8")).hexdigest()


def opaque_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", value):
        raise BoundaryError("invalid_id")
    return value


def bounded_local_path(root: Path, relative: str) -> Path:
    """Resolve a relative input without traversal or any existing symlink hop."""
    candidate = Path(relative)
    if candidate.is_absolute() or candidate.drive or any(p in ("..", ".") for p in candidate.parts):
        raise BoundaryError("unsafe_path")
    if not candidate.parts or ":" in relative or "\\" in relative:
        raise BoundaryError("unsafe_path")
    absolute_root = root.absolute()
    # Inspect root and its ancestors too; resolve() alone would conceal symlinks.
    for existing in (absolute_root, *absolute_root.parents):
        if existing.is_symlink() or existing.is_junction():
            raise BoundaryError("unsafe_path")
    target = absolute_root.joinpath(candidate)
    current = absolute_root
    for part in candidate.parts:
        current = current / part
        if current.is_symlink() or current.is_junction():
            raise BoundaryError("unsafe_path")
    if not target.resolve().is_relative_to(absolute_root.resolve()):
        raise BoundaryError("unsafe_path")
    return target


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class PublicTask(WireModel):
    task_id: str
    stratum: str
    input: Any
    instructions: str = Field(max_length=4096)
    public_constraints: dict[str, Any]


def public_task_dict(task: dict[str, Any] | PublicTask) -> dict[str, Any]:
    """An allowlisted request copy; rejects private/extra fields at the boundary."""
    parsed = task if isinstance(task, PublicTask) else PublicTask.model_validate(task)
    opaque_id(parsed.task_id)
    if parsed.stratum not in STRATA:
        raise BoundaryError("invalid_stratum")
    validate_document(parsed.input)
    if len(canonical_json(parsed.input).encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise BoundaryError("input_budget_exceeded")
    validate_document(parsed.public_constraints)
    return parsed.model_dump()


class ScheduledRun(WireModel):
    run_id: str
    study_id: str
    task_id: str
    stratum: str
    condition: Literal["B0", "B1"]
    repeat: int = Field(ge=0, le=2)
    order: int = Field(ge=0)
    mode: Mode
    state: Literal["completed", "model_failed", "not_executed", "unscorable", "integrity_invalid"]
    final_artifact_hash: str | None = None


class FinalArtifact(WireModel):
    run_id: str
    mode: Mode
    draft_text: str | None
    final_text: str | None
    termination_code: str | None = None


class Verdict(WireModel):
    run_id: str
    mode: Mode
    artifact_hash: str
    scorer_hash: str
    status: Literal["pass", "fail", "unscorable"]
    primary_code: str | None
    diagnostics: list[dict[str, Any]] = Field(default_factory=list)


class AttemptRecord(WireModel):
    attempt_id: str
    run_id: str
    campaign_id: str
    stage: str
    mode: Mode
    state: str
    reservation_usd: str
    known_cost_usd: str | None
    lower_bound_usd: str
    upper_bound_usd: str | None
    usage_state: str
    requested_model: str
    returned_model: str | None
