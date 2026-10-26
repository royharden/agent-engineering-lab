"""Postsubmission sample diagnostics, never primary scoring or policy feedback.

Only the integration owner supplies independent diagnostic scores/public checks.
This module performs no scoring, validation semantics, transport or extra calls.
Diagnostic assembly does not establish independent acceptance.
"""

from __future__ import annotations

from copy import deepcopy
import html
import math
from pathlib import Path
import re

from m9.contracts import (
    CONDITIONS, FAILURE_PRECEDENCE, SAMPLE_LABEL, STRATA, artifact_hash,
    bounded_local_path, canonical_json, content_hash, public_task_dict,
)


class ClinicError(ValueError):
    """Safe metadata/join failure, without raw model or private oracle text."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}\Z")
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_CODE = re.compile(r"[a-z][a-z0-9_]{0,95}\Z")
_MONEY = re.compile(r"(?:0|[1-9][0-9]{0,255})(?:\.[0-9]{1,256})?\Z")
_STATES = {"completed", "model_failed", "not_executed", "unscorable", "integrity_invalid"}
_TRANSITIONS = {"rescue", "regression", "stable_pass", "stable_fail", "unscorable",
                "administrative", "missing_evidence"}
_FLAGS = {"draft_absent", "final_absent", "final_public_green_semantic_red",
          "diagnostic_public_checks_missing"}
_TUPLE = ("run_id", "study_id", "task_id", "stratum", "condition", "repeat", "order", "mode")
_ATTEMPT_FIELDS = {"run_id", "campaign_id", "mode", "known_cost_usd", "lower_bound_usd",
                   "upper_bound_usd", "usage_state", "attempt_id", "stage", "state",
                   "reservation_usd", "requested_model", "returned_model", "dispatch_state",
                   "retry_of", "accounting_bucket"}
_NONMODEL_FIELDS = {"cost_id", "run_id", "campaign_id", "mode", "known_cost_usd",
                    "lower_bound_usd", "upper_bound_usd", "usage_state", "accounting_bucket"}
_FILES = {"json": "clinic.json", "markdown": "clinic.md", "html": "clinic.html"}


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise ClinicError(code)


def _text(value: object, cap: int) -> str:
    _require(type(value) is str, "invalid_text")
    try:
        _require(len(value.encode("utf-8", errors="strict")) <= cap, "oversize_text")
    except UnicodeError:
        raise ClinicError("invalid_utf8") from None
    return value


def _identity(value: object) -> str:
    _require(type(value) is str and _ID.fullmatch(value) is not None, "invalid_id")
    return value


def _digest(value: object) -> str:
    _require(type(value) is str and _HASH.fullmatch(value) is not None, "invalid_hash")
    return value


def _integer(value: object) -> int:
    _require(type(value) is int and value >= 0, "invalid_count")
    return value


def _bool(value: object) -> bool:
    _require(type(value) is bool, "invalid_boolean")
    return value


def _money(value: object, *, nullable: bool = False):
    if nullable and value is None:
        return None
    _require(type(value) is str and _MONEY.fullmatch(value) is not None, "invalid_money")
    return value


def _number(value: object):
    if value is None:
        return None
    _require(type(value) in (int, float) and math.isfinite(value) and -1 <= value <= 1,
             "invalid_success_metric")
    return value


def _index(rows: object, key: str, planned: set[str] | None = None) -> dict:
    _require(type(rows) is list, "invalid_rows")
    result = {}
    for row in rows:
        _require(type(row) is dict and row.get("mode") == "sample", "mode_mismatch")
        identity = _identity(row.get(key))
        _require(identity not in result, "duplicate_id")
        if planned is not None:
            _require(row.get("run_id") in planned, "orphan_row")
        result[identity] = row
    return result


def _diagnostics(rows: object) -> list[dict]:
    _require(type(rows) is list and len(rows) <= 256, "invalid_diagnostics")
    result = []
    for row in rows:
        _require(type(row) is dict, "invalid_diagnostics")
        code = row.get("code")
        _require(type(code) is str and _CODE.fullmatch(code) is not None, "invalid_diagnostic_code")
        safe = {"code": code}
        if "path" in row:
            path = _text(row["path"], 1024)
            _require(path == "" or path.startswith("/"), "invalid_diagnostic_path")
            safe["path"] = path
        # Oracle expected values, assertion payloads and free-form messages never
        # enter the clinic; only bounded codes/public JSON-pointer paths survive.
        result.append(safe)
    return sorted(result, key=lambda d: (d["code"], d.get("path", "")))


def _cost_projection(row: dict, *, attempt: bool) -> dict:
    fields = _ATTEMPT_FIELDS if attempt else _NONMODEL_FIELDS
    _require(set(row) <= fields and row.get("mode") == "sample", "invalid_cost_projection")
    required = {"run_id", "campaign_id", "mode", "known_cost_usd", "lower_bound_usd",
                "upper_bound_usd", "usage_state", "accounting_bucket"}
    required |= {"attempt_id", "stage", "state", "reservation_usd", "requested_model",
                 "returned_model", "dispatch_state"} if attempt else {"cost_id"}
    _require(required <= set(row), "invalid_cost_projection")
    _identity(row["campaign_id"])
    _identity(row["attempt_id"] if attempt else row["cost_id"])
    if row["run_id"] is not None:
        _identity(row["run_id"])
    _money(row["known_cost_usd"], nullable=True)
    _money(row["lower_bound_usd"])
    _money(row["upper_bound_usd"], nullable=True)
    _require(row["usage_state"] in {"pending", "priced", "confirmed_zero", "unknown", "unpriced"},
             "invalid_usage_state")
    _require(row["accounting_bucket"] in {"known_charges", "future_holds", "active_holds",
                                           "unresolved_liabilities"}, "invalid_accounting_bucket")
    if attempt:
        _money(row["reservation_usd"])
        _identity(row["requested_model"])
        if row["returned_model"] is not None:
            _identity(row["returned_model"])
        if row.get("retry_of") is not None:
            _identity(row["retry_of"])
        _require(row["stage"] in {"draft", "revise"} and
                 row["state"] in {"reserved", "started", "settled", "unresolved"} and
                 row["dispatch_state"] in {"not_started", "ambiguous", "dispatched", "unknown",
                                            "not_dispatched"}, "invalid_attempt_metadata")
    return deepcopy(row)


def _interval(value: object, *, money: bool = False):
    if value is None:
        return None
    _require(type(value) is dict and set(value) == {
        "lower", "upper", "degenerate", "minimum", "maximum"}, "invalid_interval")
    _bool(value["degenerate"])
    for key in ("lower", "upper", "minimum", "maximum"):
        if not money:
            _require(value[key] is not None, "invalid_interval")
            _number(value[key])
        else:
            point = value[key]
            _require(type(point) is dict, "invalid_interval")
            if point.get("kind") == "positive_infinity":
                _require(set(point) == {"kind"}, "invalid_interval")
            else:
                _require(set(point) == {"kind", "value"} and point.get("kind") == "finite",
                         "invalid_interval")
                _money(point["value"])
    return deepcopy(value)


def _analysis_reference(analysis: dict) -> dict:
    _require(type(analysis) is dict and analysis.get("schema_version") == 1 and
             analysis.get("mode") == "sample", "invalid_analysis")
    _digest(analysis.get("result_hash"))
    _require(content_hash({k: v for k, v in analysis.items() if k != "result_hash"}) ==
             analysis["result_hash"], "analysis_hash_mismatch")
    hashes = analysis.get("input_hashes")
    _require(type(hashes) is dict and set(hashes) == {
        "schedule", "runs_and_verdicts", "attempts", "non_model_costs", "grouped_scorer_identity"},
        "invalid_analysis_hashes")
    for digest in hashes.values():
        _digest(digest)
    counts, costs, success = analysis.get("counts"), analysis.get("cost_summary"), analysis.get("success_summary")
    _require(type(counts) is dict and set(counts) == set(CONDITIONS) and
             type(costs) is dict and set(costs) == set(CONDITIONS) and
             type(success) is dict and set(success) == {*CONDITIONS, "difference"}, "invalid_summary")
    for value in success.values():
        _number(value)
    for c in CONDITIONS:
        _require(type(counts[c]) is dict and set(counts[c]) == {
            "planned", "executed", "ambiguous_dispatch", "scored", "passed", "model_failed", "missing",
            "not_executed", "unscorable", "integrity_invalid", "unique_tasks", "unique_passing_tasks"},
            "invalid_counts")
        for value in counts[c].values():
            _integer(value)
        cost = costs[c]
        _require(type(cost) is dict and set(cost) == {"known_charges_usd", "lower_bound_usd",
            "upper_bound_usd", "accounting_buckets_usd", "unknown_liabilities", "unpriced_rows",
            "cost_per_pass", "denominator_scope", "common_allocation"}, "invalid_cost_summary")
        for k in ("known_charges_usd", "lower_bound_usd", "upper_bound_usd"):
            _money(cost[k], nullable=k == "upper_bound_usd")
        _bool(cost["unknown_liabilities"])
        _integer(cost["unpriced_rows"])
        _require(type(cost["accounting_buckets_usd"]) is dict and set(cost["accounting_buckets_usd"]) == {
            "known_charges", "future_holds", "active_holds", "unresolved_liabilities"}, "invalid_buckets")
        for value in cost["accounting_buckets_usd"].values():
            _money(value, nullable=True)
        ratio = cost["cost_per_pass"]
        _require(type(ratio) is dict and set(ratio) == {"value", "denominator", "estimate_state",
            "lower_bound", "upper_bound", "unknown_liabilities"}, "invalid_ratio")
        for key in ("value", "lower_bound", "upper_bound"):
            _money(ratio[key], nullable=True)
        _integer(ratio["denominator"])
        _bool(ratio["unknown_liabilities"])
        _require(ratio["estimate_state"] in {"known", "unknown", "undefined_zero_pass"}, "invalid_ratio")
        _require(cost["denominator_scope"] == "independently_scored_repeated_policy_runs_present" and
                 cost["common_allocation"] == "one half of campaign common charges, once", "invalid_cost_scope")
    bootstrap = analysis.get("bootstrap")
    _require(type(bootstrap) is dict and bootstrap.get("method") == "paired_stratified_whole_task" and
             type(bootstrap.get("seed")) is int and bootstrap.get("requested_draws") == 10000,
             "invalid_bootstrap_reference")
    _integer(bootstrap.get("retained_draws"))
    _require(bootstrap["retained_draws"] <= 10000 and bootstrap.get("quantile_rule") ==
             "empirical inverse CDF: sorted[ceil(p*N)-1] at .025/.975", "invalid_bootstrap_reference")
    intervals = bootstrap.get("intervals")
    if intervals is not None:
        _require(type(intervals) is dict and set(intervals) == {
            "success", "cost_per_pass", "cost_interval_state"}, "invalid_intervals")
        _require(type(intervals["success"]) is dict and set(intervals["success"]) == {*CONDITIONS, "difference"} and
                 type(intervals["cost_per_pass"]) is dict and set(intervals["cost_per_pass"]) == set(CONDITIONS),
                 "invalid_intervals")
        for value in intervals["success"].values():
            _interval(value)
        for value in intervals["cost_per_pass"].values():
            _interval(value, money=True)
        _require(intervals["cost_interval_state"] in {"available", "suppressed_unknown_money"}, "invalid_intervals")
    _require(analysis.get("inference_state") in {"illustrative_sample", "suppressed"} and
             type(analysis.get("inference_reasons")) is list and all(
                 type(code) is str and _CODE.fullmatch(code) is not None
                 for code in analysis["inference_reasons"]), "invalid_inference_reference")
    return {"result_hash": analysis["result_hash"], "input_hashes": deepcopy(hashes),
            "inference_state": analysis["inference_state"],
            "inference_reasons": list(analysis["inference_reasons"]),
            "counts": deepcopy(counts), "success_summary": deepcopy(success), "cost_summary": deepcopy(costs),
            "bootstrap": {k: deepcopy(bootstrap[k]) for k in (
                "method", "seed", "requested_draws", "retained_draws", "quantile_rule", "intervals")}}


def _verdict(row: dict | None, text: str | None, *, artifact_present: bool) -> dict:
    if row is None:
        return {"state": "missing", "verdict": None}
    status, primary = row.get("status"), row.get("primary_code")
    _require(status in {"pass", "fail", "unscorable"}, "invalid_verdict")
    _require(primary is None or primary in FAILURE_PRECEDENCE, "invalid_primary_code")
    _require((status != "pass" or primary is None) and (status != "fail" or primary is not None),
             "invalid_verdict_code")
    scorer = row.get("scorer_hash")
    if scorer != "unavailable" or status != "unscorable":
        _digest(scorer)
    digest = _digest(row.get("artifact_hash"))
    diagnostics = _diagnostics(row.get("diagnostics", []))
    if artifact_present:
        _require(digest == artifact_hash(text), "verdict_artifact_mismatch")
        absent = any(d["code"] == "final_artifact_absent" for d in diagnostics)
        _require(absent == (text is None), "artifact_absence_mismatch")
        _require(text is not None or status != "pass", "absent_artifact_pass")
    return {"state": ("missing_artifact" if not artifact_present else
                       "absent" if text is None else "unscorable" if status == "unscorable" else "scored"),
            "verdict": {"status": status, "primary_code": primary, "artifact_hash": digest,
                        "scorer_hash": scorer, "diagnostics": diagnostics}}


def _public_check(row: dict | None, condition: str, present: dict) -> dict:
    if row is None:
        return {"state": "missing", "draft": None, "final": None, "feedback_text": "withheld" if condition == "B0" else None,
                "feedback_origin": "policy_withheld" if condition == "B0" else "reconstruction_missing",
                "intended_labels": [], "intention_provenance": "not_declared"}
    _require(set(row) <= {"run_id", "mode", "provenance", "draft", "final", "feedback_text",
                          "intended_labels", "intention_provenance"} and
             row.get("provenance") == "postsubmission_reconstruction", "invalid_public_checks")
    result = {"state": "supplied", "provenance": "postsubmission_reconstruction"}
    for stage in ("draft", "final"):
        check = row.get(stage)
        _require(present[stage] or check is None, "public_check_without_artifact")
        if check is None:
            result[stage] = None
        else:
            _require(type(check) is dict and set(check) == {"passed", "diagnostics"}, "invalid_public_checks")
            diagnostics = _diagnostics(check["diagnostics"])
            _require(all(set(d) == {"code", "path"} for d in diagnostics), "invalid_public_checks")
            passed = _bool(check["passed"])
            _require(passed == (not diagnostics), "public_check_diagnostics_conflict")
            result[stage] = {"passed": passed, "diagnostics": diagnostics}
    feedback = row.get("feedback_text")
    if feedback is not None:
        _text(feedback, 4096)
    result["feedback_text"] = "withheld" if condition == "B0" else feedback
    result["feedback_origin"] = ("policy_withheld" if condition == "B0" else
                                 "postsubmission_reconstruction" if feedback is not None else "reconstruction_missing")
    labels = row.get("intended_labels", [])
    _require(type(labels) is list and all(type(label) is str and label in _TRANSITIONS | _FLAGS for label in labels)
             and len(set(labels)) == len(labels), "invalid_intended_labels")
    _require(row.get("intention_provenance") == "authored_script_annotation" if labels else
             row.get("intention_provenance") is None, "invalid_intention_provenance")
    result["intended_labels"] = sorted(labels)
    result["intention_provenance"] = "authored_script_annotation" if labels else "not_declared"
    return result


def build_failure_clinic(public_tasks: list[dict], runs: list[dict], artifacts: list[dict],
                         final_verdicts: list[dict], draft_verdicts: list[dict], attempts: list[dict],
                         analysis_bundle: dict, public_checks: list[dict], *, mode: str = "sample") -> dict:
    """Assemble postsubmission diagnostics without altering the primary result."""
    _require(mode == "sample", "sample_only")
    reference = _analysis_reference(analysis_bundle)
    summaries = _index(analysis_bundle.get("schedule_rows"), "run_id")
    _require(bool(summaries), "empty_schedule")
    planned = set(summaries)
    tasks = {}
    _require(type(public_tasks) is list, "invalid_public_tasks")
    for raw in public_tasks:
        try:
            public = public_task_dict(raw)
        except (ValueError, TypeError, UnicodeError):
            raise ClinicError("invalid_public_task") from None
        _text(canonical_json(public), 32768)
        _text(public["instructions"], 16384)
        _require(public["task_id"] not in tasks, "duplicate_task")
        tasks[public["task_id"]] = public
    _require(set(tasks) == {row.get("task_id") for row in summaries.values()}, "public_task_membership")
    run_index = _index(runs, "run_id", planned)
    artifact_index = _index(artifacts, "run_id", planned)
    final_index = _index(final_verdicts, "run_id", planned)
    draft_index = _index(draft_verdicts, "run_id", planned)
    check_index = _index(public_checks, "run_id", planned)
    attempt_index = _index(attempts, "attempt_id", planned)
    original_attempts = _index(analysis_bundle.get("attempts"), "attempt_id", planned)
    _require(set(attempt_index) == set(original_attempts), "attempt_membership_mismatch")
    by_run = {run_id: [] for run_id in planned}
    for identity in sorted(original_attempts):
        safe = _cost_projection(original_attempts[identity], attempt=True)
        _require(all(attempt_index[identity].get(k) == v for k, v in safe.items() if k != "accounting_bucket"),
                 "attempt_snapshot_mismatch")
        by_run[safe["run_id"]].append(safe)
    nonmodel = analysis_bundle.get("non_model_costs")
    _require(type(nonmodel) is list, "invalid_nonmodel_rows")
    nonmodel_index = _index(nonmodel, "cost_id")
    safe_nonmodel = [_cost_projection(row, attempt=False) for row in nonmodel_index.values()]
    _require(all(row["run_id"] is None or row["run_id"] in planned for row in safe_nonmodel), "orphan_cost")
    campaigns = {row["campaign_id"] for row in [*original_attempts.values(), *safe_nonmodel]}
    _require(len(campaigns) <= 1, "mixed_campaigns")
    hashes = analysis_bundle["input_hashes"]
    _require(content_hash(analysis_bundle["attempts"]) == hashes["attempts"] and
             content_hash(nonmodel) == hashes["non_model_costs"] and
             content_hash(analysis_bundle["schedule_rows"]) == hashes["runs_and_verdicts"], "analysis_projection_mismatch")
    # Analysis can retain scorer drift as suppressed evidence. A diagnostic
    # transition must not silently compare different task oracles, even when
    # each individual run's draft/final pair happens to agree locally.
    scorer_by_task = {}
    original_mapping = analysis_bundle.get("scorer_mapping")
    _require(type(original_mapping) is dict and set(original_mapping) <= set(tasks), "invalid_scorer_mapping")
    for task_id, scorer in original_mapping.items():
        scorer_by_task[task_id] = _digest(scorer)
    _require(content_hash(dict(sorted(original_mapping.items()))) == hashes["grouped_scorer_identity"],
             "scorer_mapping_hash_mismatch")
    for summary in summaries.values():
        scorer = summary.get("scorer_hash")
        if scorer == "unavailable" and summary.get("verdict_status") == "unscorable":
            continue
        if scorer is not None:
            _digest(scorer)
            task_id = summary["task_id"]
            _require(scorer_by_task.setdefault(task_id, scorer) == scorer, "within_task_scorer_mismatch")
    for index in (draft_index, final_index):
        for run_id, verdict in index.items():
            scorer = verdict.get("scorer_hash")
            if scorer == "unavailable" and verdict.get("status") == "unscorable":
                continue
            _digest(scorer)
            task_id = summaries[run_id]["task_id"]
            _require(scorer_by_task.setdefault(task_id, scorer) == scorer, "within_task_scorer_mismatch")
    rows, tuples, orders, study_ids = [], set(), set(), set()
    for summary in sorted(summaries.values(), key=lambda r: (_integer(r.get("order")), r["run_id"])):
        run_id = summary["run_id"]
        for field in ("run_id", "study_id", "task_id"):
            _identity(summary.get(field))
        condition, repeat = summary.get("condition"), summary.get("repeat")
        _require(condition in CONDITIONS and type(repeat) is int and repeat in range(3) and
                 summary.get("stratum") in STRATA, "invalid_planned_tuple")
        _require(tasks[summary["task_id"]]["stratum"] == summary["stratum"], "task_stratum_mismatch")
        state = summary.get("state")
        _require(state in _STATES | {"missing"}, "invalid_run_state")
        if summary.get("final_artifact_hash") is not None:
            _digest(summary["final_artifact_hash"])
        key = (summary["task_id"], condition, repeat)
        _require(key not in tuples and summary["order"] not in orders, "duplicate_planned_tuple")
        tuples.add(key)
        orders.add(summary["order"])
        study_ids.add(summary["study_id"])
        run = run_index.get(run_id)
        if run is not None:
            _require(all(run.get(k) == summary.get(k) for k in (*_TUPLE, "state", "final_artifact_hash")),
                     "run_analysis_mismatch")
        artifact = artifact_index.get(run_id)
        draft_text = final_text = None
        termination = None
        if artifact is not None:
            draft_text, final_text = artifact.get("draft_text"), artifact.get("final_text")
            for text in (draft_text, final_text):
                if text is not None:
                    _text(text, 4096)
            termination = artifact.get("termination_code")
            _require(termination is None or termination in FAILURE_PRECEDENCE[:5], "invalid_termination")
            _require("state" not in artifact or artifact["state"] == state, "artifact_state_mismatch")
            final_hash = None if final_text is None else artifact_hash(final_text)
            _require(summary.get("final_artifact_hash") == final_hash, "artifact_run_mismatch")
            _require("artifact_hash" not in artifact or artifact["artifact_hash"] == final_hash, "artifact_run_mismatch")
        draft = _verdict(draft_index.get(run_id), draft_text, artifact_present=artifact is not None)
        final = _verdict(final_index.get(run_id), final_text, artifact_present=artifact is not None)
        final_wire = final["verdict"]
        if final_wire is not None:
            # A missing raw artifact cannot erase the existing primary evidence
            # identity. Bind the final verdict even when no text is available.
            original_hash = summary.get("final_artifact_hash")
            _require(final_wire["artifact_hash"] == (original_hash if original_hash is not None else
                                                     artifact_hash(None)), "final_verdict_analysis_hash_mismatch")
            reported_absent = any(d["code"] == "final_artifact_absent" for d in final_wire["diagnostics"])
            _require(reported_absent == (original_hash is None), "final_verdict_analysis_absence_mismatch")
            _require(original_hash is not None or final_wire["status"] != "pass", "absent_artifact_pass")
            _require(all(final_wire[k] == summary.get(v) for k, v in (
                ("status", "verdict_status"), ("primary_code", "primary_code"), ("scorer_hash", "scorer_hash"))),
                "final_verdict_analysis_mismatch")
        scores = [stage["verdict"] for stage in (draft, final) if stage["verdict"] is not None and
                  stage["verdict"]["scorer_hash"] != "unavailable"]
        _require(len({v["scorer_hash"] for v in scores}) <= 1, "draft_final_scorer_mismatch")
        present = {"draft": artifact is not None and draft_text is not None,
                   "final": artifact is not None and final_text is not None}
        checks = _public_check(check_index.get(run_id), condition, present)
        transition = "missing_evidence"
        if state in {"not_executed", "integrity_invalid"}:
            transition = "administrative"
        elif state == "unscorable" or any(stage["state"] == "unscorable" for stage in (draft, final)):
            transition = "unscorable"
        elif run is not None and draft["state"] == final["state"] == "scored":
            pair = (draft["verdict"]["status"], final["verdict"]["status"])
            transition = {("fail", "pass"): "rescue", ("pass", "fail"): "regression",
                          ("pass", "pass"): "stable_pass", ("fail", "fail"): "stable_fail"}[pair]
        flags = []
        if not present["draft"]:
            flags.append("draft_absent")
        if not present["final"]:
            flags.append("final_absent")
        if checks["draft"] is None or checks["final"] is None:
            flags.append("diagnostic_public_checks_missing")
        if (final["state"] == "scored" and final_wire["status"] == "fail" and
                final_wire["primary_code"] in {"oracle_failed", "validator_passed_oracle_failed"} and
                checks["final"] is not None and checks["final"]["passed"]):
            flags.append("final_public_green_semantic_red")
        rows.append({**{k: summary[k] for k in _TUPLE}, "state": state,
                     "run_evidence": "present" if run is not None else "missing",
                     "artifact_evidence": "present" if artifact is not None else "missing",
                     "public_task": deepcopy(tasks[summary["task_id"]]),
                     "draft": {**draft, "present": present["draft"], "text": draft_text,
                               "text_hash": artifact_hash(draft_text) if present["draft"] else None},
                     "final": {**final, "present": present["final"], "text": final_text,
                               "text_hash": artifact_hash(final_text) if present["final"] else None},
                     "termination_code": termination, "public_checks": checks,
                     "observed_transition": transition, "observed_flags": flags,
                     "observation_scope": "supplied_simulated_artifacts_only",
                     "attempts": by_run[run_id],
                     "nonmodel_cost_ids": [r["cost_id"] for r in safe_nonmodel if r["run_id"] == run_id],
                     "original_cost_summary_condition": condition})
    _require(len(study_ids) == 1, "mixed_studies")
    counts = {label: sum(row["observed_transition"] == label for row in rows) for label in sorted(_TRANSITIONS)}
    flag_counts = {label: sum(label in row["observed_flags"] for row in rows) for label in sorted(_FLAGS)}
    bundle = {"schema_version": 1, "mode": "sample", "label": SAMPLE_LABEL,
              "provenance": {"phase": "postsubmission", "feedback": "postsubmission_reconstruction",
                             "repetitions": "authored_script_replay",
                             "diagnostic_scores": "producer_supplied_separate_scorer"},
              "analysis_reference": reference, "common_cost_references": safe_nonmodel,
              "rows": rows, "class_counts": counts, "flag_counts": flag_counts,
              "limitations": ["This diagnostic bundle does not establish independent product or research acceptance.",
                  "Simulated diagnostic transitions are authored replay, not measured effects or independent repeats.",
                  "Reconstructed feedback is not captured request evidence; no clinic data is fed to a policy.",
                  "Diagnostic draft scores never replace final scores, primary counts, costs or paired intervals.",
                  "No scorer semantics, gold, extra calls, new intervals or monetary allocation is supplied here."]}
    bundle["input_hashes"] = {"safe_trace_rows": content_hash(rows), "public_tasks": content_hash(tasks),
                              "original_analysis": reference["result_hash"],
                              "nonmodel_references": content_hash(safe_nonmodel)}
    bundle["clinic_hash"] = content_hash(bundle)
    return bundle


def render_failure_clinic(bundle: dict, output_dir: str | Path) -> dict[str, str]:
    """Write inert JSON/Markdown/static HTML to checked exclusive local paths."""
    _require(type(bundle) is dict and set(bundle) == {"schema_version", "mode", "label", "provenance",
        "analysis_reference", "common_cost_references", "rows", "class_counts", "flag_counts",
        "limitations", "input_hashes", "clinic_hash"} and bundle.get("schema_version") == 1 and
        bundle.get("mode") == "sample" and bundle.get("label") == SAMPLE_LABEL, "invalid_clinic_bundle")
    _digest(bundle["clinic_hash"])
    _require(content_hash({k: v for k, v in bundle.items() if k != "clinic_hash"}) == bundle["clinic_hash"],
             "clinic_hash_mismatch")
    directory = Path(output_dir).absolute()
    paths = {k: bounded_local_path(directory, name) for k, name in _FILES.items()}
    _require(not any(p.exists() for p in paths.values()), "output_exists")
    sections = [("Label", bundle["label"]), ("Provenance", bundle["provenance"]),
                ("Original final-only analysis reference", bundle["analysis_reference"]),
                ("Observed simulated class counts", bundle["class_counts"]),
                ("Observed diagnostic flags", bundle["flag_counts"]),
                ("Original nonmodel/common cost references", bundle["common_cost_references"])]
    for row in bundle["rows"]:
        sections.extend([(f"Run {row['run_id']}", row),
                         ("Draft text (inert supplied artifact)", row["draft"]["text"]),
                         ("Final text (inert supplied artifact)", row["final"]["text"])])
    sections.extend([("Limitations", bundle["limitations"]), ("Clinic identity", bundle["clinic_hash"])])
    def show(value):
        return canonical_json(value) if isinstance(value, (list, dict)) else str(value)
    def markdown(value):
        return "".join(c if c.isascii() and c.isalnum() else f"&#{ord(c)};" for c in show(value))
    md = "# M9 postsubmission sample failure clinic\n\n" + "\n\n".join(
        f"## {markdown(title)}\n\n{markdown(value)}" for title, value in sections) + "\n"
    body = "".join(f"<section><h2>{html.escape(title)}</h2><pre>{html.escape(show(value))}</pre></section>"
                   for title, value in sections)
    page = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; '
            'base-uri &#39;none&#39;; form-action &#39;none&#39;; frame-src &#39;none&#39;">'
            '<title>M9 sample failure clinic</title></head><body><h1>Postsubmission sample clinic</h1>'
            '<p>Authored replay; not measured research. Feedback is reconstructed, never captured request evidence.</p>'
            '<p><a href="clinic.json">Clinic JSON</a> | <a href="clinic.md">Clinic Markdown</a></p>'
            + body + '</body></html>\n')
    payloads = {"json": canonical_json(bundle) + "\n", "markdown": md, "html": page}
    directory.mkdir(parents=True, exist_ok=True)
    for key, path in paths.items():
        bounded_local_path(directory, _FILES[key])
        with path.open("x", encoding="utf-8", newline="\n") as target:
            target.write(payloads[key])
    return {key: str(path) for key, path in paths.items()}
