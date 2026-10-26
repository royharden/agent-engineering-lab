"""Independent exact semantic oracle for authored synthetic examples only."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Mapping

from m9 import contracts as wire_contracts
from m9.contracts import (
    BoundaryError, FAILURE_PRECEDENCE, artifact_hash, bounded_local_path,
    content_hash, opaque_id, strict_json_loads,
)

from .tasks import pointer, validate_pair

_ROOT = Path(__file__).absolute().parent.parent
_MODEL_TERMINATIONS = frozenset(FAILURE_PRECEDENCE[:5])
_ADMIN_STATES = {"not_executed", "unscorable", "integrity_invalid"}


def _equal(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return left.keys() == right.keys() and all(_equal(left[k], right[k]) for k in left)
    if type(left) is list:
        return len(left) == len(right) and all(_equal(a, b) for a, b in zip(left, right))
    return left == right


def _identity(private: Mapping[str, Any]) -> str:
    sources = {}
    for name in ("scorer/__init__.py", "scorer/oracle.py", "scorer/tasks.py", "src/m9/contracts.py"):
        if name == "src/m9/contracts.py":
            # Hash the module actually used by this scorer. Wheels install m9
            # directly, while source checkouts keep it beneath src/. Retain the
            # logical source key so layout alone does not change identity.
            module_path = Path(wire_contracts.__file__).absolute()
            path = bounded_local_path(module_path.parent, module_path.name)
        else:
            path = bounded_local_path(_ROOT, name)
        sources[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return content_hash({"identity_version": "sample-scorer-v1", "sources": sources,
                         "private_task": dict(private)})


def _diagnostic(code: str, **metadata: Any) -> dict[str, Any]:
    return {"code": code, **metadata}


def score_artifact(public_task: Mapping[str, Any], private_task: Mapping[str, Any],
                   artifact: Mapping[str, Any]) -> dict[str, Any]:
    """Score the final text only. No validator, network, draft fallback or execution."""
    verdict: dict[str, Any] = {
        "run_id": "invalid-run", "mode": "sample",
        "artifact_hash": artifact_hash(None), "scorer_hash": "unavailable",
        "status": "unscorable", "primary_code": None, "diagnostics": [],
    }
    try:
        # The fallback is response metadata only, never an admitted join identity.
        if type(artifact.get("run_id")) is not str:
            raise BoundaryError("invalid_id")
        opaque_id(artifact["run_id"])
        verdict["run_id"] = artifact["run_id"]
        if artifact.get("mode") != "sample":
            raise BoundaryError("mode_mismatch")
        final = artifact.get("final_text")
        if final is not None and type(final) is not str:
            raise BoundaryError("invalid_artifact")
        final_hash = artifact_hash(final)
        if "artifact_hash" in artifact and artifact["artifact_hash"] != (
                None if final is None else final_hash):
            raise BoundaryError("artifact_hash_mismatch")
        # Admit only a validated envelope, before corpus or identity faults can
        # suppress scoring. Their unscorable verdict still binds the real text.
        verdict["artifact_hash"] = final_hash
        if final is None:
            verdict["diagnostics"].append(_diagnostic("final_artifact_absent"))
        validate_pair(public_task, private_task)
        verdict["scorer_hash"] = _identity(private_task)
        state = artifact.get("state")
        if state in _ADMIN_STATES:
            verdict["diagnostics"].append(_diagnostic("administrative_unscorable"))
            return verdict
        if state is not None and state not in ("completed", "model_failed"):
            raise BoundaryError("invalid_run_state")
        termination = artifact.get("termination_code")
        if termination is not None and termination not in _MODEL_TERMINATIONS:
            raise BoundaryError("unknown_termination")
        if termination is not None:
            verdict.update(status="fail", primary_code=termination)
            return verdict
        if state == "model_failed":
            raise BoundaryError("missing_termination_code")
        if final is None:
            return verdict
        try:
            output = strict_json_loads(final)
        except BoundaryError as error:
            verdict.update(status="fail", primary_code=error.code)
            verdict["diagnostics"].append(_diagnostic(error.code, path=""))
            return verdict
        failures = []
        for row in private_task["assertions"]:
            expected = pointer(private_task["expected"], row["path"])
            try:
                actual = pointer(output, row["path"])
                if row["kind"] == "type":
                    passed = type(actual) is type(expected)
                elif row["kind"] == "keys":
                    passed = type(actual) is dict and actual.keys() == expected.keys()
                else:
                    passed = _equal(actual, expected)
            except BoundaryError:
                passed = False
            if not passed:
                failures.append(_diagnostic(
                    "assertion_failed", path=row["path"], assertion_id=row["assertion_id"],
                    validator_catchable=row["validator_catchable"],
                ))
        # Mandatory complete equality cannot be bypassed by incomplete annotations.
        if not _equal(output, private_task["expected"]) and not failures:
            raise BoundaryError("invalid_private_task")
        verdict.update(status="fail" if failures else "pass",
                       primary_code="oracle_failed" if failures else None)
        verdict["diagnostics"].extend(failures)
        if failures:
            verdict["diagnostics"].append(_diagnostic(
                "assertion_counts", failed=len(failures),
                validator_catchable_failed=sum(row["validator_catchable"] for row in failures),
                total=len(private_task["assertions"]),
            ))
        return verdict
    except Exception as error:
        # Corpus, identity and scorer faults suppress inference; never model failures.
        code = error.code if isinstance(error, BoundaryError) else "scorer_exception"
        verdict.update(status="unscorable", primary_code=None)
        verdict["diagnostics"].append(_diagnostic(code))
        return verdict
