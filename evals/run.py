"""Offline public-dev regression runner, usable from any cwd.

Usage: python /path/to/evals/run.py --out /fresh/m9-output
Artifacts are preserved. No credentials, held-out inputs, or provider calls.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Named cases are a contract: discovery success alone does not prove execution.
WHEEL_REQUIRED_TESTS = frozenset(
    f"test_public_dev.PublicDevEval.{name}" for name in (
        "test_early_scorer_failure_binds_only_valid_artifact_envelopes",
        "test_twelve_hand_worked_answers_and_preservation_mutants",
    )
)
REQUIRED_TESTS = WHEEL_REQUIRED_TESTS | frozenset(
    f"{module}.{cls}.{name}" for module, cls, names in (
        ("test_analysis", "AnalysisEval", (
            "test_paired_whole_task_draws_and_reference_quantiles",
            "test_common_cost_allocated_once_and_zero_pass_infinity",
            "test_missing_row_suppresses_without_dropping_schedule",
            "test_mixed_mode_rejected_and_unknown_money_not_zero",
            "test_hash_mismatch_cannot_be_scored_as_pass",
            "test_unavailable_unscorable_retains_rows_and_suppresses_inference",
            "test_unavailable_cannot_certify_a_binary_verdict",
        )),
        ("test_journey", "JourneyEval", (
            "test_normalized_repeat_and_sqlite_integrity",
            "test_saved_evidence_replay_requires_no_oracle_files_or_network",
            "test_clinic_is_diagnostic_and_rejects_scorer_drift",
            "test_unavailable_scorer_is_real_unscorable_producer_output",
            "test_existing_output_preserved_and_live_refuses",
        )),
        ("test_ledger", "LedgerEval", (
            "test_crash_restart_retains_hold_and_refuses_redispatch",
            "test_conservation_and_idempotent_settlement",
            "test_cap_bound_breach_and_uncapped_observation",
            "test_unknown_is_liability_not_zero_and_events_do_not_overwrite",
            "test_unbounded_liability_halts",
            "test_aggregate_larger_than_input_limit_is_retained",
        )),
        ("test_eval_gates", "EvalGateControls", (
            "test_runner_positive_executes_every_required_case",
            "test_runner_empty_suite_fails_with_real_zero_count",
            "test_runner_missing_required_case_fails_even_when_collected_cases_pass",
            "test_runner_all_skipped_and_one_skipped_required_case_fail",
            "test_runner_failures_and_errors_retain_reporter_details",
            "test_valid_wheel_passes_with_both_imports_under_extraction",
            "test_wheel_missing_scorer_or_m9_rejects_without_source_fallback",
            "test_wheel_empty_missing_skipped_and_failing_suites_fail_closed",
        )),
    ) for name in names
)


class EvidenceResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.artifact_roots = set()
        self.successful_tests = set()

    def addSuccess(self, test):
        self.successful_tests.add(test.id())
        super().addSuccess(test)

    def stopTest(self, test):
        root = getattr(test, "root", None)
        if isinstance(root, Path) and root.name.startswith(("m9-rv2-", "m9-eval-gates-")):
            self.artifact_roots.add(root)
        super().stopTest(test)


def test_ids(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from test_ids(test)
        else:
            yield test.id()


def run_suite(suite, required):
    collected = set(test_ids(suite))
    result = unittest.TextTestRunner(verbosity=2, resultclass=EvidenceResult).run(suite)
    missing = sorted(required - collected)
    unpassed = sorted(required - result.successful_tests)
    gate_failures = []
    if result.testsRun == 0:
        gate_failures.append("zero_tests_executed")
    if missing:
        gate_failures.append("missing_required_tests")
    if unpassed:
        gate_failures.append("required_tests_not_successful")
    if result.skipped:
        gate_failures.append("skipped_tests")
    summary = dict(
        tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        skipped=len(result.skipped), passed=result.wasSuccessful() and not gate_failures,
        required_tests=sorted(required), collected_tests=sorted(collected),
        successful_tests=sorted(result.successful_tests), missing_required_tests=missing,
        unpassed_required_tests=unpassed, gate_failures=gate_failures,
        failure_details=[dict(test=test.id(), traceback=detail) for test, detail in result.failures],
        error_details=[dict(test=test.id(), traceback=detail) for test, detail in result.errors],
        skipped_details=[dict(test=test.id(), reason=reason) for test, reason in result.skipped],
        expected_failure_details=[dict(test=test.id(), traceback=detail)
                                 for test, detail in result.expectedFailures],
        unexpected_success_details=[test.id() for test in result.unexpectedSuccesses],
    )
    return result, summary


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--product-root", help="Exact candidate checkout; default is this checkout")
    parser.add_argument("--copy-artifacts", action="store_true", help="Copy generated SQLite/journey evidence into output")
    args = parser.parse_args(argv)
    product = Path(args.product_root).resolve(strict=True) if args.product_root else ROOT
    if not (product / "src/m9").is_dir():
        raise ValueError("product root must contain src/m9")
    sys.path[:0] = [str(product / "src"), str(product)]
    output = Path(args.out).absolute()
    output.mkdir(parents=True, exist_ok=False)
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests_evals"))
    result, summary = run_suite(suite, REQUIRED_TESTS)
    retained = []
    if args.copy_artifacts:
        # setUpClass failure has no stopTest callback; retain its partial journey too.
        journey_module = sys.modules.get("test_journey")
        journey_class = getattr(journey_module, "JourneyEval", None)
        journey_root = getattr(journey_class, "root", None)
        if isinstance(journey_root, Path) and journey_root.name.startswith("m9-rv2-"):
            result.artifact_roots.add(journey_root)
        for root in sorted(result.artifact_roots):
            target = output / "artifacts" / root.name
            shutil.copytree(root, target)
            retained.append(str(target))
    summary.update(mode="sample", label="SAMPLE / SIMULATED — not measured research",
        hidden_evals="not_run: forbidden", paid_models="not_run: no spend authority",
        python=sys.version, product_root=str(product), copied_artifacts=retained)
    (output / "eval-summary.json").write_text(json.dumps(summary, indent=2)+"\n", encoding="utf-8")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
