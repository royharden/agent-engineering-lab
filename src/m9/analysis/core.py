"""Deterministic analysis of sealed row projections.

Inputs are final ledger snapshots, never the ledger's transition-event JSONL.
No input can confer research authorization, scorer validity or task independence.
"""

from __future__ import annotations

import math
import random
import re
from decimal import Decimal, localcontext

from m9.contracts import CONDITIONS, FAILURE_PRECEDENCE, SAMPLE_LABEL, STRATA, artifact_hash, content_hash


class AnalysisError(ValueError):
    """Reject ambiguous or malformed joins with a safe machine code."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


_STATES = {"completed", "model_failed", "not_executed", "unscorable", "integrity_invalid"}
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}\Z")
_LEDGER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}\Z")
_MONEY = re.compile(r"(?:0|[1-9][0-9]{0,29})(?:\.[0-9]{1,18})?\Z")
_TERMINATIONS = set(FAILURE_PRECEDENCE[:5])


def _id(value: object) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise AnalysisError("invalid_id")
    return value


def _hash(value: object) -> str:
    if not isinstance(value, str) or not _HASH.fullmatch(value):
        raise AnalysisError("invalid_hash")
    return value


def _ledger_id(value: object) -> str:
    if not isinstance(value, str) or not _LEDGER_ID.fullmatch(value):
        raise AnalysisError("invalid_ledger_id")
    return value


def _amount(value: object) -> Decimal:
    if not isinstance(value, str) or not _MONEY.fullmatch(value):
        raise AnalysisError("invalid_money")
    return Decimal(value)


def _text(value: Decimal) -> str:
    return format(value, "f")


def _rows(rows: list[dict], mode: str, key: str) -> dict[str, dict]:
    if type(rows) is not list:
        raise AnalysisError("invalid_rows")
    result = {}
    for row in rows:
        if type(row) is not dict or row.get("mode") != mode:
            raise AnalysisError("mode_mismatch")
        identity = (_id if key == "run_id" else _ledger_id)(row.get(key))
        if identity in result:
            raise AnalysisError("duplicate_id")
        result[identity] = row
    return result


def _schedule_row(row: dict) -> dict:
    for name in ("run_id", "study_id", "task_id"):
        _id(row.get(name))
    if row.get("stratum") not in STRATA or row.get("condition") not in CONDITIONS:
        raise AnalysisError("invalid_schedule")
    if type(row.get("repeat")) is not int or row["repeat"] not in range(3):
        raise AnalysisError("invalid_repeat")
    if type(row.get("order")) is not int or row["order"] < 0:
        raise AnalysisError("invalid_order")
    if row.get("state") not in _STATES:
        raise AnalysisError("invalid_run_state")
    return {k: row[k] for k in (
        "run_id", "study_id", "task_id", "stratum", "condition", "repeat", "order", "mode"
    )}


def _diagnostics(verdict: dict) -> list[dict]:
    # Do not project free-form messages/paths or arbitrary private oracle payloads.
    rows = verdict.get("diagnostics", [])
    if type(rows) is not list or len(rows) > 256:
        raise AnalysisError("invalid_diagnostics")
    result = []
    for row in rows:
        if type(row) is not dict:
            raise AnalysisError("invalid_diagnostics")
        code = row.get("code")
        if isinstance(code, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,95}", code):
            result.append({"code": code})
    return result


def _cost(row: dict, *, attempt: bool) -> tuple[dict, dict]:
    """Keep known charges, bounds, future holds and active liabilities disjoint."""
    usage = row.get("usage_state")
    state = row.get("state") if attempt else "settled"
    if state not in {"reserved", "started", "settled", "unresolved"}:
        raise AnalysisError("invalid_attempt_state")
    if usage not in {"pending", "priced", "confirmed_zero", "unknown", "unpriced"}:
        raise AnalysisError("invalid_usage_state")
    known = None if row.get("known_cost_usd") is None else _amount(row["known_cost_usd"])
    lower = _amount(row.get("lower_bound_usd"))
    upper = None if row.get("upper_bound_usd") is None else _amount(row["upper_bound_usd"])
    reservation = _amount(row.get("reservation_usd")) if attempt else Decimal(0)
    if upper is not None and lower > upper:
        raise AnalysisError("invalid_cost_bounds")
    if state in {"reserved", "started"}:
        if usage != "pending" or known is not None or lower != 0:
            raise AnalysisError("invalid_pending_cost")
        upper = reservation if upper is not None else None
    elif usage in {"priced", "confirmed_zero"}:
        if known is None or (usage == "confirmed_zero" and known != 0):
            raise AnalysisError("invalid_known_cost")
        if lower != known or upper != known or state == "unresolved":
            raise AnalysisError("invalid_known_bounds")
    elif usage in {"unknown", "unpriced"}:
        if known is not None:
            raise AnalysisError("invalid_unknown_cost")
        if upper is not None:
            upper = max(upper, reservation)
    else:
        raise AnalysisError("invalid_terminal_cost")
    dispatch = row.get("dispatch_state") if attempt else None
    if attempt:
        allowed = {"reserved": {"not_started"}, "started": {"ambiguous"},
                   "settled": {"dispatched", "unknown", "not_dispatched"},
                   "unresolved": {"dispatched", "unknown"}}
        if dispatch not in allowed[state]:
            raise AnalysisError("invalid_dispatch_state")
        if dispatch == "not_dispatched" and (known != 0 or usage != "confirmed_zero"):
            raise AnalysisError("invalid_nondispatch_cost")
    bucket = "known_charges" if known is not None else (
        "future_holds" if state == "reserved" else
        "active_holds" if state == "started" else "unresolved_liabilities"
    )
    # Separate wire projections: optional/extra fields from a different row
    # family must never carry raw private payloads into a report.
    shared_fields = ("run_id", "campaign_id", "mode", "known_cost_usd",
                     "lower_bound_usd", "upper_bound_usd", "usage_state")
    if attempt:
        retry = row.get("retry_of")
        if retry is not None:
            _ledger_id(retry)
        fields = (*shared_fields, "attempt_id", "stage", "state", "reservation_usd",
                  "requested_model", "returned_model", "dispatch_state", "retry_of")
    else:
        fields = (*shared_fields, "cost_id")
    projection = {k: row[k] for k in fields if k in row}
    projection["accounting_bucket"] = bucket
    return projection, {"known": known or Decimal(0), "lower": known if known is not None else lower,
                        "upper": known if known is not None else upper,
                        "unknown": known is None, "bucket": bucket, "reservation": reservation,
                        "unpriced": usage == "unpriced"}


def _empty_cost() -> dict:
    return {"known": Decimal(0), "lower": Decimal(0), "upper": Decimal(0),
            "unknown": False, "unpriced": 0,
            "buckets": {k: Decimal(0) for k in (
                "known_charges", "future_holds", "active_holds", "unresolved_liabilities")}}


def _add_cost(total: dict, item: dict, factor: Decimal = Decimal(1)) -> None:
    total["known"] += item["known"] * factor
    total["lower"] += item["lower"] * factor
    total["upper"] = (None if total["upper"] is None or item["upper"] is None
                      else total["upper"] + item["upper"] * factor)
    total["unknown"] |= item["unknown"]
    total["unpriced"] += int(item["unpriced"])
    amount = item["known"] if item["bucket"] == "known_charges" else item["upper"]
    bucket = item["bucket"]
    total["buckets"][bucket] = (None if amount is None or total["buckets"][bucket] is None
                               else total["buckets"][bucket] + amount * factor)


def _ratio(total: dict, passes: int) -> dict:
    state = "undefined_zero_pass" if passes == 0 else "unknown" if total["unknown"] else "known"
    return {"value": _text(total["known"] / passes) if state == "known" else None,
            "denominator": passes, "estimate_state": state,
            "lower_bound": _text(total["lower"] / passes) if passes else None,
            "upper_bound": (_text(total["upper"] / passes)
                            if passes and total["upper"] is not None else None),
            "unknown_liabilities": total["unknown"]}


def _inverse(values: list, *, money: bool = False) -> dict:
    ordered = sorted(values)
    def tag(value):
        if money:
            return {"kind": "positive_infinity"} if value.is_infinite() else {
                "kind": "finite", "value": _text(value)}
        return value
    return {"lower": tag(ordered[math.ceil(.025 * len(ordered)) - 1]),
            "upper": tag(ordered[math.ceil(.975 * len(ordered)) - 1]),
            "degenerate": ordered[0] == ordered[-1],
            "minimum": tag(ordered[0]), "maximum": tag(ordered[-1])}


def analyze(schedule: list[dict], runs: list[dict], verdicts: list[dict],
            attempts: list[dict], *, mode: str, seed: int,
            bootstrap_draws: int = 10000, common_costs: list[dict] | None = None) -> dict:
    """Join all planned IDs, retain liabilities, and resample paired task blocks.

    Fixed-design summaries are suppressed for incomplete/invalid evidence. A live
    shape check does not replace independent protocol/custody acceptance.
    """
    if mode not in {"sample", "live"} or type(seed) is not int:
        raise AnalysisError("invalid_analysis_configuration")
    if type(bootstrap_draws) is not int or bootstrap_draws != 10000:
        raise AnalysisError("protocol_draw_count")
    with localcontext() as ctx:
        # Inputs have at most 30 integer + 18 fractional digits; sums/ratios have
        # explicit precision independent of the caller's ambient Decimal context.
        ctx.prec = 100
        return _analyze(schedule, runs, verdicts, attempts, mode, seed,
                        [] if common_costs is None else common_costs)


def _analyze(schedule, runs, verdicts, attempts, mode, seed, common_costs):
    planned = _rows(schedule, mode, "run_id")
    actual = _rows(runs, mode, "run_id")
    scored = _rows(verdicts, mode, "run_id")
    metered = _rows(attempts, mode, "attempt_id")
    nonmodel = _rows(common_costs, mode, "cost_id")
    if not planned:
        raise AnalysisError("empty_schedule")
    if set(actual) - set(planned) or set(scored) - set(planned):
        raise AnalysisError("orphan_run")
    rows = sorted((_schedule_row(row) for row in planned.values()),
                  key=lambda r: (r["order"], r["run_id"]))
    tuples, orders, task_strata, study_ids = set(), set(), {}, set()
    for row in rows:
        key = (row["task_id"], row["condition"], row["repeat"])
        if key in tuples or row["order"] in orders:
            raise AnalysisError("duplicate_schedule_tuple")
        tuples.add(key)
        orders.add(row["order"])
        study_ids.add(row["study_id"])
        if task_strata.setdefault(row["task_id"], row["stratum"]) != row["stratum"]:
            raise AnalysisError("task_stratum_conflict")
    if len(study_ids) != 1:
        raise AnalysisError("mixed_studies")
    tasks = sorted(task_strata, key=lambda t: (STRATA.index(task_strata[t]), t))
    task_costs = {(t, c): _empty_cost() for t in tasks for c in CONDITIONS}
    totals = {c: _empty_cost() for c in CONDITIONS}
    common_total = _empty_cost()
    charges, extras, campaigns, identities = [], [], set(), set()
    by_run_attempts = {r: [] for r in planned}
    for is_attempt, source in ((True, metered), (False, nonmodel)):
        for identity in sorted(source):
            raw = source[identity]
            campaign = _ledger_id(raw.get("campaign_id"))
            campaigns.add(campaign)
            run_id = raw.get("run_id")
            if (is_attempt or run_id is not None) and run_id not in planned:
                raise AnalysisError("orphan_charge")
            projection, cost = _cost(raw, attempt=is_attempt)
            if is_attempt:
                if raw.get("stage") not in {"draft", "revise"}:
                    raise AnalysisError("invalid_stage")
                _ledger_id(raw.get("requested_model"))
                if raw.get("returned_model") is not None:
                    _ledger_id(raw["returned_model"])
                    identities.add((raw["requested_model"], raw["returned_model"]))
                by_run_attempts[run_id].append(projection)
                charges.append(projection)
            else:
                extras.append(projection)
            if run_id is None:
                _add_cost(common_total, cost)
                for c in CONDITIONS:
                    _add_cost(totals[c], cost, Decimal("0.5"))
            else:
                target = planned[run_id]
                _add_cost(task_costs[target["task_id"], target["condition"]], cost)
                _add_cost(totals[target["condition"]], cost)
    if len(campaigns) > 1:
        raise AnalysisError("mixed_campaigns")
    reasons = set()
    if len(identities) > 1 or any(a != b for a, b in identities):
        reasons.add("model_identity_drift")
    expected_n = 2 if mode == "sample" else 10
    strata_indices = [[i for i, t in enumerate(tasks) if task_strata[t] == s] for s in STRATA]
    if any(len(indices) != expected_n for indices in strata_indices):
        reasons.add("ineligible_fixed_design_shape")
    if any((t, c, r) not in tuples for t in tasks for c in CONDITIONS for r in range(3)):
        reasons.add("incomplete_task_pairs")
    counts = {c: {"planned": 0, "executed": 0, "ambiguous_dispatch": 0, "scored": 0,
                  "passed": 0, "model_failed": 0, "missing": 0,
                  "not_executed": 0, "unscorable": 0, "integrity_invalid": 0,
                  "unique_tasks": len(tasks), "unique_passing_tasks": 0} for c in CONDITIONS}
    task_scores = {(t, c): [] for t in tasks for c in CONDITIONS}
    scorer_map, failures, scorer_drift = {}, [], set()
    for run_id, verdict in scored.items():
        task_id = planned[run_id]["task_id"]
        # The scorer's safe failure envelope has no certified identity. Retain
        # that unscorable observation without admitting it as a task oracle.
        if verdict.get("scorer_hash") == "unavailable" and verdict.get("status") == "unscorable":
            reasons.add("unavailable_scorer_identity")
            continue
        scorer = _hash(verdict.get("scorer_hash"))
        if scorer_map.setdefault(task_id, scorer) != scorer:
            scorer_drift.add(task_id)
    if scorer_drift:
        reasons.add("within_task_scorer_drift")
    for row in rows:
        run_id, c, t = row["run_id"], row["condition"], row["task_id"]
        count = counts[c]
        count["planned"] += 1
        run = actual.get(run_id)
        verdict = scored.get(run_id)
        attempt_rows = by_run_attempts[run_id]
        dispatch = any(a["dispatch_state"] == "dispatched" for a in attempt_rows)
        ambiguous = any(a["dispatch_state"] in {"ambiguous", "unknown"} for a in attempt_rows)
        state = "missing" if run is None else run.get("state")
        model_verified = True
        for attempt in attempt_rows:
            if attempt["dispatch_state"] == "not_dispatched":
                continue
            returned = attempt.get("returned_model")
            # Provider failures can have no returned identity, but a completed
            # policy cannot borrow identity proof from a different run/stage.
            if returned is None and state == "completed":
                model_verified = False
            elif returned is not None and returned != attempt["requested_model"]:
                model_verified = False
        if state == "completed":
            stages = {a["stage"] for a in attempt_rows if a["dispatch_state"] == "dispatched"
                      and a["state"] in {"settled", "unresolved"}}
            if stages != {"draft", "revise"}:
                model_verified = False
        if not model_verified:
            reasons.add("unverified_model_identity")
        if run is not None:
            if _schedule_row(run) != {k: row[k] for k in _schedule_row(run)}:
                raise AnalysisError("run_tuple_mismatch")
            # Missing verdicts remain reportable, but cannot bypass the metadata
            # boundary and carry arbitrary raw data via an alleged artifact hash.
            if run.get("final_artifact_hash") is not None:
                _hash(run["final_artifact_hash"])
        if state not in _STATES | {"missing"}:
            raise AnalysisError("invalid_run_state")
        if ambiguous:
            count["ambiguous_dispatch"] += 1
            reasons.add("ambiguous_dispatch")
        if dispatch or state in {"completed", "model_failed"}:
            count["executed"] += 1
        if state in {"missing", "not_executed", "unscorable", "integrity_invalid"}:
            count[state] += 1
            reasons.add(state)
        if state == "model_failed":
            count["model_failed"] += 1
        status, code, diagnostics, passed = None, None, [], None
        if verdict is not None:
            status = verdict.get("status")
            code = verdict.get("primary_code")
            if status not in {"pass", "fail", "unscorable"}:
                raise AnalysisError("invalid_verdict")
            if code is not None and code not in FAILURE_PRECEDENCE:
                raise AnalysisError("invalid_failure_code")
            if (status == "pass" and code is not None) or (status == "fail" and code is None):
                raise AnalysisError("invalid_failure_code")
            diagnostics = _diagnostics(verdict)
            join_valid = t not in scorer_drift
            absent = any(d["code"] == "final_artifact_absent" for d in diagnostics)
            final_hash = run.get("final_artifact_hash") if run else None
            _hash(verdict.get("artifact_hash"))
            if final_hash is None:
                if not absent or status == "pass":
                    reasons.add("absent_final_artifact")
                    join_valid = False
                if state != "model_failed" or status != "fail" or code not in _TERMINATIONS:
                    reasons.add("unverified_verdict_join")
                    join_valid = False
                if verdict["artifact_hash"] != artifact_hash(None):
                    reasons.add("artifact_hash_mismatch")
                    join_valid = False
            elif _hash(final_hash) != verdict["artifact_hash"] or absent:
                reasons.add("artifact_hash_mismatch")
                join_valid = False
            if join_valid and model_verified and status in {"pass", "fail"}:
                count["scored"] += 1
            if (join_valid and model_verified and state == "completed" and final_hash is not None
                    and not absent and status in {"pass", "fail"}):
                passed = int(status == "pass")
            elif join_valid and model_verified and state == "model_failed" and status == "fail" and code in _TERMINATIONS:
                passed = 0
            else:
                reasons.add("unscorable_row")
        elif state == "model_failed" and run.get("termination_code") in _TERMINATIONS:
            # Optional runner metadata is only a fallback for ordinary explicit
            # termination; absence of a primary failure observation suppresses.
            code, passed = run["termination_code"], 0
        elif state in {"completed", "model_failed"}:
            reasons.add("missing_verdict")
        if state in {"completed", "model_failed"} and not attempt_rows:
            reasons.add("missing_attempts")
        if passed is not None:
            task_scores[t, c].append((row["repeat"], passed))
            if passed:
                count["passed"] += 1
        row.update(state=state, verdict_status=status, primary_code=code,
                   final_artifact_hash=run.get("final_artifact_hash") if run else None,
                   scorer_hash=verdict.get("scorer_hash") if verdict else None,
                   diagnostics=diagnostics, eligible_outcome=passed,
                   dispatched=dispatch, ambiguous_dispatch=ambiguous)
        if passed != 1 or state not in {"completed"} or status == "unscorable":
            failures.append({k: row[k] for k in (
                "run_id", "task_id", "condition", "repeat", "state", "primary_code", "diagnostics")})
    for c in CONDITIONS:
        counts[c]["unique_passing_tasks"] = sum(
            any(p for _, p in task_scores[t, c]) for t in tasks)
    if any(len(task_scores[t, c]) != 3 for t in tasks for c in CONDITIONS):
        reasons.add("incomplete_scored_vectors")
    eligible = not reasons
    task_effects = []
    for t in tasks:
        fractions = {c: (sum(p for _, p in task_scores[t, c]) / 3
                         if len(task_scores[t, c]) == 3 else None) for c in CONDITIONS}
        task_effects.append({"task_id": t, "stratum": task_strata[t],
                             "repeat_outcomes": {c: [p for _, p in sorted(task_scores[t, c])]
                                                 for c in CONDITIONS},
                             "success_fraction": fractions,
                             "difference": (fractions["B1"] - fractions["B0"]
                                            if all(v is not None for v in fractions.values()) else None)})
    success = {c: None for c in CONDITIONS}
    success["difference"] = None
    costs = {}
    for c in CONDITIONS:
        total = totals[c]
        costs[c] = {"known_charges_usd": _text(total["known"]),
                    "lower_bound_usd": _text(total["lower"]),
                    "upper_bound_usd": _text(total["upper"]) if total["upper"] is not None else None,
                    "accounting_buckets_usd": {k: _text(v) if v is not None else None
                                               for k, v in total["buckets"].items()},
                    "unknown_liabilities": total["unknown"], "unpriced_rows": total["unpriced"],
                    "cost_per_pass": _ratio(total, counts[c]["passed"]),
                    "denominator_scope": "independently_scored_repeated_policy_runs_present",
                    "common_allocation": "one half of campaign common charges, once"}
    draws, intervals = [], None
    if eligible:
        success = {c: sum(e["success_fraction"][c] for e in task_effects) / len(tasks) for c in CONDITIONS}
        success["difference"] = success["B1"] - success["B0"]
        generator = random.Random(seed)
        samples = {c: [] for c in (*CONDITIONS, "difference")}
        cost_samples = {c: [] for c in CONDITIONS}
        cost_known = not any(totals[c]["unknown"] for c in CONDITIONS)
        for _ in range(10000):
            indices = [generator.choice(group) for group in strata_indices for _ in group]
            draws.append(indices)
            means = {c: sum(task_effects[i]["success_fraction"][c] for i in indices) / len(tasks)
                     for c in CONDITIONS}
            for c in CONDITIONS:
                samples[c].append(means[c])
                if cost_known:
                    n_pass = sum(sum(task_effects[i]["repeat_outcomes"][c]) for i in indices)
                    direct = sum((task_costs[tasks[i], c]["known"] for i in indices), Decimal(0))
                    numerator = direct + common_total["known"] / 2
                    cost_samples[c].append(numerator / n_pass if n_pass else Decimal("Infinity"))
            samples["difference"].append(means["B1"] - means["B0"])
        intervals = {"success": {c: _inverse(v) for c, v in samples.items()},
                     "cost_per_pass": {c: _inverse(cost_samples[c], money=True) if cost_known else None
                                       for c in CONDITIONS},
                     "cost_interval_state": "available" if cost_known else "suppressed_unknown_money"}
    limitations = [
        "This bundle does not establish independent product acceptance or statistical reference validation.",
        "Intervals approximate task-sampling uncertainty conditional on task independence and pinned model; no coverage guarantee.",
        "Scorer identity consistency does not establish independent oracle validity or custody.",
        "Thirty hand-authored live tasks and rare outcomes limit precision; repeats are not independent tasks.",
        "No monetary valuation is invented for local CPU/labor; hours require separate operator records.",
        "A shape-valid live bundle alone never establishes research authorization or completed acceptance.",
    ]
    if mode == "sample":
        limitations.append("All sample charges/identities/outcomes are simulated; intervals are illustrative, not measured research.")
    bundle = {"schema_version": 1, "mode": mode,
              "label": SAMPLE_LABEL if mode == "sample" else "LIVE EVIDENCE / independent acceptance not established",
              "input_hashes": {"schedule": content_hash([_schedule_row(planned[r["run_id"]]) for r in rows]),
                               "runs_and_verdicts": content_hash(rows), "attempts": content_hash(charges),
                               "non_model_costs": content_hash(extras),
                               "grouped_scorer_identity": content_hash(dict(sorted(scorer_map.items())))},
              "scorer_mapping": dict(sorted(scorer_map.items())),
              "inference_state": ("illustrative_sample" if mode == "sample" else "conditional_live") if eligible else "suppressed",
              "inference_reasons": sorted(reasons), "counts": counts,
              "schedule_rows": rows, "task_effects": task_effects, "success_summary": success,
              "cost_summary": costs, "failures": failures, "attempts": charges, "non_model_costs": extras,
              "bootstrap": {"method": "paired_stratified_whole_task", "seed": seed,
                            "requested_draws": 10000, "retained_draws": len(draws),
                            "quantile_rule": "empirical inverse CDF: sorted[ceil(p*N)-1] at .025/.975",
                            "task_index": [{"task_id": t, "stratum": task_strata[t]} for t in tasks],
                            "stratum_indices": dict(zip(STRATA, strata_indices)),
                            "draw_indices": draws, "intervals": intervals},
              "reproduce": {"command": "python scripts/eval.py --help", "schema_version": 1,
                            "note": "Use sealed input hashes and recorded analysis seed; supply all saved evidence paths to the CLI."},
              "limitations": limitations}
    bundle["result_hash"] = content_hash(bundle)
    return bundle
