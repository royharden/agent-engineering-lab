"""Offline sample identities and a permanently closed live construction gate.

Sample seals are engineering metadata, not custody or research approvals.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import re

from m9.contracts import (BoundaryError, CONDITIONS, SAMPLE_LABEL, STRATA,
                         ScheduledRun, content_hash, public_task_dict)

TOKENIZER_IDENTITY = "mock_utf8_bytes_v1"
ALGORITHM = "sha256-counterbalance-v1"
_PROTOCOL_KEYS = frozenset(("mode", "schedule_seed", "policy_hash", "scorer_hash",
                            "tokenizer_identity"))
_LIVE_GATES = (
    "conservative_bound_and_spend_approval",
    "exact_protocol_approval",
    "exact_schedule_and_source_pins",
    "exact_tokenizer_and_eligibility",
    "immutable_model_and_controls",
    "independent_custody_and_exposure",
    "independent_scorer_and_statistics",
    "provider_transport_and_no_retry_proof",
    "separate_product_research_acceptance",
    "tariff_and_all_billable_dimensions",
)


def seal_sample(protocol: Mapping[str, object],
                public_tasks: Sequence[Mapping[str, object]],
                ) -> tuple[dict[str, object], list[dict[str, object]]]:
    """Return fresh (manifest, schedule) data for exactly six public samples.

    Missing policy/scorer source annotations remain null. Neither supplied
    hashes nor this deterministic seal establish independently accepted pins.
    No clock, filesystem, environment, provider or private task is consulted.
    """
    if not isinstance(protocol, Mapping) or set(protocol) - _PROTOCOL_KEYS:
        raise BoundaryError("invalid_sample_protocol")
    if protocol.get("mode", "sample") != "sample":
        raise BoundaryError("sample_mode_required")
    seed = protocol.get("schedule_seed", 0)
    if type(seed) is not int:
        raise BoundaryError("invalid_seed")
    if protocol.get("tokenizer_identity", TOKENIZER_IDENTITY) != TOKENIZER_IDENTITY:
        raise BoundaryError("invalid_sample_tokenizer")
    pins: dict[str, str | None] = {}
    for name in ("policy_hash", "scorer_hash"):
        value = protocol.get(name)
        if value is not None and (type(value) is not str or
                                  re.fullmatch(r"[0-9a-f]{64}", value) is None):
            raise BoundaryError("invalid_sample_source_hash")
        pins[name] = value
    if (not isinstance(public_tasks, Sequence) or
            isinstance(public_tasks, (str, bytes)) or len(public_tasks) != 6):
        raise BoundaryError("invalid_sample_membership")
    tasks: list[dict] = []
    for task in public_tasks:
        if not isinstance(task, Mapping):
            raise BoundaryError("invalid_sample_membership")
        tasks.append(public_task_dict(dict(task)))
    tasks.sort(key=lambda task: task["task_id"])
    if len({task["task_id"] for task in tasks}) != 6 or any(
            sum(task["stratum"] == stratum for task in tasks) != 2 for stratum in STRATA):
        raise BoundaryError("invalid_sample_membership")
    membership = [{"task_id": task["task_id"], "stratum": task["stratum"]}
                  for task in tasks]
    core = {
        "schema_version": "m9-sample-seal-v1", "mode": "sample",
        "label": SAMPLE_LABEL,
        "protocol": {"schedule_seed": seed, "repeats": 3,
                     "conditions": list(CONDITIONS), **pins,
                     "tokenizer_identity": TOKENIZER_IDENTITY},
        "public_tasks_hash": content_hash(tasks), "task_membership": membership,
        "schedule_algorithm": ALGORITHM, "live_eligible": False,
    }
    study_id = "sample-" + content_hash(core)[:24]
    # Assign equal arm-first counts INSIDE each stratum before global ordering.
    # Six blocks per stratum give exactly three B0-first and three B1-first.
    blocks: list[tuple[dict, int, tuple[str, ...]]] = []
    for stratum in STRATA:
        local = [(task, repeat) for task in tasks if task["stratum"] == stratum
                 for repeat in range(3)]
        local.sort(key=lambda block: (
            content_hash([ALGORITHM, seed, stratum, block[0]["task_id"], block[1]]),
            block[0]["task_id"], block[1]))
        start = int(content_hash([ALGORITHM, seed, stratum]), 16) % 2
        for index, (task, repeat) in enumerate(local):
            arms = CONDITIONS if (index + start) % 2 == 0 else tuple(reversed(CONDITIONS))
            blocks.append((task, repeat, arms))
    blocks.sort(key=lambda block: (
        content_hash([ALGORITHM, "global", seed, block[0]["stratum"],
                      block[0]["task_id"], block[1]]), block[0]["task_id"], block[1]))
    schedule: list[dict[str, object]] = []
    for task, repeat, arms in blocks:
        for condition in arms:
            row = {
                "run_id": "run-" + content_hash(
                    [study_id, task["task_id"], condition, repeat])[:24],
                "study_id": study_id, "task_id": task["task_id"],
                "stratum": task["stratum"], "condition": condition,
                "repeat": repeat, "order": len(schedule), "mode": "sample",
                "state": "not_executed", "final_artifact_hash": None,
            }
            schedule.append(ScheduledRun.model_validate(row).model_dump())
    expected = {(task["task_id"], arm, repeat) for task in tasks
                for arm in CONDITIONS for repeat in range(3)}
    actual = {(row["task_id"], row["condition"], row["repeat"]) for row in schedule}
    if (actual != expected or len(schedule) != 36 or
            len({row["run_id"] for row in schedule}) != 36):
        raise BoundaryError("invalid_sample_schedule")
    body = {"core": core, "study_id": study_id, "schedule_hash": content_hash(schedule)}
    return {**body, "seal_hash": content_hash(body)}, schedule


def validate_live_preflight(evidence: Mapping[str, object] | None = None,
                            ) -> dict[str, object]:
    """Refuse live unconditionally; caller evidence is deliberately unexamined.

    This checklist does not verify proofs. Even a purported complete approval
    cannot enable dispatch in this source-only adapter phase.
    """
    return {
        "mode": "live", "eligible": False, "dispatch_allowed": False,
        "code": "live_disabled_source_only", "missing_gates": list(_LIVE_GATES),
        "required_design": {"tasks": 30, "tasks_per_stratum": 10, "repeats": 3,
                            "conditions": 2, "policy_runs": 180, "max_attempts": 720,
                            "cap_usd": "30", "bound_rule": "720b+q<=30"},
    }
