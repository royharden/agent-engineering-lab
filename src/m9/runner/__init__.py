"""Sequential public-only SAMPLE policies; final-only scoring is external."""

from __future__ import annotations

import hashlib
import random
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from m9.contracts import (BoundaryError, CONDITIONS, SAMPLE_LABEL, STRATA,
                         ScheduledRun, canonical_json, content_hash, opaque_id,
                         public_task_dict)
from m9.validator import bounded_feedback, validate_public


class SampleLedger(Protocol):
    def reserve(self, attempt_id: str, **kwargs: Any) -> Mapping: ...
    def begin_attempt(self, attempt_id: str) -> Mapping: ...
    def settle(self, attempt_id: str, **kwargs: Any) -> Mapping: ...
    def snapshot(self) -> Mapping: ...


class SampleAdapter(Protocol):
    def generate(self, request: Mapping[str, object]) -> Mapping[str, object]: ...


def mock_token_count(text: str) -> int:
    """One UTF-8 byte per simulated token; not a live-model tokenizer."""
    return len(text.encode("utf-8", errors="strict"))


def _schedule(tasks: list[dict], seed: int) -> list[dict]:
    study_id = "sample-" + content_hash({"tasks": tasks, "seed": seed})[:24]
    rng = random.Random(seed)
    blocks = [(task, repeat) for task in tasks for repeat in range(3)]
    rng.shuffle(blocks)
    rows: list[dict] = []
    for index, (task, repeat) in enumerate(blocks):
        conditions = CONDITIONS if index % 2 == 0 else tuple(reversed(CONDITIONS))
        for condition in conditions:
            run_id = "run-" + content_hash([study_id, task["task_id"], condition, repeat])[:24]
            rows.append({"run_id": run_id, "study_id": study_id, "task_id": task["task_id"],
                         "stratum": task["stratum"], "condition": condition, "repeat": repeat,
                         "order": len(rows), "mode": "sample", "state": "not_executed",
                         "final_artifact_hash": None})
    return rows


def _checked_schedule(rows: Sequence[Mapping[str, object]], tasks: dict[str, dict]) -> list[dict]:
    normalized = [ScheduledRun.model_validate(dict(row)).model_dump() for row in rows]
    expected = {(task_id, condition, repeat) for task_id in tasks
                for condition in CONDITIONS for repeat in range(3)}
    tuples: set[tuple] = set()
    ids: set[str] = set()
    studies: set[str] = set()
    for row in normalized:
        opaque_id(row["run_id"])
        opaque_id(row["study_id"])
        key = (row["task_id"], row["condition"], row["repeat"])
        if (row["mode"] != "sample" or row["state"] != "not_executed" or
                row["final_artifact_hash"] is not None or key not in expected or key in tuples or
                row["run_id"] in ids or row["stratum"] != tasks[row["task_id"]]["stratum"]):
            raise BoundaryError("invalid_sample_schedule")
        tuples.add(key)
        ids.add(row["run_id"])
        studies.add(row["study_id"])
    if tuples != expected or len(studies) != 1 or sorted(r["order"] for r in normalized) != list(range(len(normalized))):
        raise BoundaryError("invalid_sample_schedule")
    return sorted(normalized, key=lambda row: row["order"])


def _request(task: dict, row: dict, stage: str, *, draft: str | None = None,
             feedback: str | None = None) -> dict:
    # Only the allowlisted public task is serialized. No diagnostics or timings
    # are available to B0 except the same constant withheld string.
    payload: dict = {"public_task": task}
    if stage == "revise":
        payload.update(draft=draft, validation_feedback=feedback)
    messages = [
        {"role": "system", "content": SAMPLE_LABEL + ". Return only the transformed JSON document."},
        {"role": "user", "content": canonical_json(payload)},
    ]
    return {"run_id": row["run_id"], "mode": "sample", "stage": stage,
            "messages": messages, "requested_model": "mock-v1", "max_output_tokens": 2000}


def run_sample(public_tasks: Sequence[Mapping[str, object]], ledger: SampleLedger,
               mock_adapter: SampleAdapter, *, seed: int = 0,
               schedule: Sequence[Mapping[str, object]] | None = None,
               tokenizer: Callable[[str], int] | None = None,
               tokenizer_identity: str | None = None) -> dict[str, object]:
    """Construct sample rows only. Caller owns ledger lifecycle and scoring.

    Infrastructure/unknown-effect failures stop dispatch; every planned row is
    retained. No exception text is persisted and no retry exists here.
    """
    if type(seed) is not int:
        raise BoundaryError("invalid_seed")
    tasks = [public_task_dict(dict(task)) for task in public_tasks]
    by_id = {task["task_id"]: task for task in tasks}
    if not tasks or len(by_id) != len(tasks):
        raise BoundaryError("invalid_task_membership")
    counter = tokenizer or mock_token_count
    identity = tokenizer_identity or ("mock_utf8_bytes_v1" if tokenizer is None else "injected_sample_counter")

    def count(text: str) -> int:
        value = counter(text)
        if type(value) is not int or value < 0:
            raise BoundaryError("invalid_token_count")
        return value

    # Check every schema before any accounting or model call, even if the
    # first model response is malformed. This does not judge task semantics.
    for task in tasks:
        validate_public("null", task["public_constraints"])
    planned = _checked_schedule(_schedule(tasks, seed) if schedule is None else schedule, by_id)
    initial = ledger.snapshot()
    if initial.get("mode") not in (None, "sample") or initial.get("attempts"):
        raise BoundaryError("sample_requires_fresh_ledger")
    runs = [dict(row) for row in planned]
    artifacts: list[dict] = []
    stopped = bool(initial.get("halted"))
    for row in runs:
        artifact = {"run_id": row["run_id"], "mode": "sample", "draft_text": None,
                    "final_text": None, "termination_code": None}
        artifacts.append(artifact)
        if stopped:
            continue
        task = by_id[row["task_id"]]
        feedback: str | None = None
        for stage in ("draft", "revise"):
            try:
                request = _request(task, row, stage, draft=artifact["draft_text"], feedback=feedback)
                if count(canonical_json(request)) > 4000:
                    artifact["termination_code"] = "input_budget_exceeded"
                    row["state"] = "model_failed"
                    break
                attempt_id = row["run_id"] + "-" + stage
                ledger.reserve(attempt_id, run_id=row["run_id"], stage=stage, mode="sample",
                               reservation_usd="0", requested_model="mock-v1",
                               price_policy_id="sample-zero-v1")
                ledger.begin_attempt(attempt_id)
            except Exception:
                # No new dispatch: any existing durable hold remains untouched.
                stopped = True
                row["state"] = "unscorable"
                break
            try:
                response = mock_adapter.generate(request)
                if (response.get("requested_model") != "mock-v1" or
                        response.get("returned_model") != "mock-v1"):
                    row["state"] = "integrity_invalid"
                    stopped = True
                    break
                text = response.get("text")
                if type(text) is not str:
                    raise BoundaryError("invalid_mock_response")
                # Confirmed zero describes this explicit in-process mock only.
                ledger.settle(attempt_id, known_cost_usd="0", usage_state="confirmed_zero",
                              returned_model="mock-v1", lower_bound_usd="0", upper_bound_usd="0")
            except Exception:
                artifact["termination_code"] = "provider_failure"
                row["state"] = "model_failed"
                stopped = True
                break
            try:
                size = len(text.encode("utf-8", errors="strict"))
                if size > 4096:
                    artifact["termination_code"] = "oversize_output"
                    row["state"] = "model_failed"
                    break
                artifact["draft_text" if stage == "draft" else "final_text"] = text
                if count(text) > 2000:
                    artifact["termination_code"] = "truncated_output"
                    row["state"] = "model_failed"
                    break
                if not text.strip():
                    artifact["termination_code"] = "provider_failure"
                    row["state"] = "model_failed"
                    break
                if stage == "draft":
                    diagnostics = validate_public(text, task["public_constraints"])
                    feedback = ("withheld" if row["condition"] == "B0" else
                                bounded_feedback(diagnostics, tokenizer=count))
                else:
                    row["state"] = "completed"
            except (BoundaryError, UnicodeError):
                artifact["termination_code"] = "input_budget_exceeded"
                row["state"] = "model_failed"
                break
        final = artifact["final_text"]
        row["final_artifact_hash"] = (hashlib.sha256(final.encode("utf-8")).hexdigest()
                                      if final is not None else None)
    snapshot = ledger.snapshot()
    return {"mode": "sample", "label": SAMPLE_LABEL, "schedule": planned, "runs": runs,
            "artifacts": artifacts, "attempts": snapshot["attempts"],
            "tokenizer_identity": identity}
