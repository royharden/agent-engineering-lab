"""Offline public-dev regression runner, usable from any cwd.

Usage: python /path/to/evals/run.py --out /fresh/m9-output
Artifacts are preserved. No credentials, held-out inputs, or provider calls.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]

# Importing this helper (including a second import while it is __main__) must
# never select a product. Only main binds a target, before test discovery.
SOURCE_MODULES = {
    "m9": "src/m9/__init__.py", "m9.contracts": "src/m9/contracts.py",
    "scorer": "scorer/__init__.py", "scorer.oracle": "scorer/oracle.py",
}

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
            "test_source_cli_target_binding_and_duplicate_imports",
            "test_source_cli_missing_packages_fail_without_fallback",
            "test_source_runner_cached_foreign_and_mixed_modules_fail_closed",
            "test_source_runner_repeated_target_and_retarget_refusal",
            "test_source_runner_rechecks_provenance_after_discovery_and_execution",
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


def source_provenance(product, *, require_loaded=True):
    """Check every loaded product module, not just the top-level packages.

    A reused interpreter may keep the same target. Retargeting with cached
    foreign modules is refused; no sys.modules entries are cleared or replaced.
    """
    provenance, digests, namespaces, errors = {}, {}, {}, []
    packages = {"m9": product / "src/m9", "scorer": product / "scorer"}
    for name, relative in SOURCE_MODULES.items():
        try:
            path = (product / relative).resolve(strict=True)
            if not path.is_file() or not path.is_relative_to(product):
                raise ValueError(f"source file outside selected product: {path}")
        except (OSError, ValueError) as exc:
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
    names = {name for name in sys.modules if name.split(".")[0] in packages}
    if require_loaded:
        names.update(SOURCE_MODULES)
    for name in sorted(names):
        try:
            module = sys.modules.get(name)
            if module is None:
                raise ModuleNotFoundError(f"{name} is not loaded")
            package = packages[name.split(".")[0]].resolve(strict=True)
            if not package.is_relative_to(product):
                raise ValueError(f"{name} package outside selected product: {package}")
            if getattr(module, "__file__", None) is None:
                # m9.adapters is a real namespace package. Its full search path
                # must be the one selected source directory, with no fallback.
                directory = package.joinpath(*name.split(".")[1:]).resolve(strict=True)
                locations = {Path(path).resolve(strict=True) for path in module.__path__}
                spec = module.__spec__
                if (name in SOURCE_MODULES or spec.origin is not None or
                        not directory.is_dir() or not directory.is_relative_to(package) or
                        locations != {directory} or
                        {Path(path).resolve(strict=True) for path in spec.submodule_search_locations}
                        != locations):
                    raise ValueError(f"{name} has a foreign or invalid namespace search path")
                provenance[name] = str(directory)
                namespaces[name] = sorted(map(str, locations))
                continue
            origin = Path(module.__file__).resolve(strict=True)
            provenance[name] = str(origin)
            if not origin.is_relative_to(package):
                raise ValueError(f"{name} resolved outside selected package: {origin}")
            if name in SOURCE_MODULES and origin != (product / SOURCE_MODULES[name]).resolve():
                raise ValueError(f"{name} resolved to the wrong source file: {origin}")
            spec = module.__spec__
            if spec is None or Path(spec.origin).resolve(strict=True) != origin:
                raise ValueError(f"{name} has inconsistent module/spec origins")
            for location in getattr(module, "__path__", ()):
                if not Path(location).resolve(strict=True).is_relative_to(package):
                    raise ValueError(f"{name} has an outside package search path: {location}")
            digests[name] = hashlib.sha256(origin.read_bytes()).hexdigest()
        except (AttributeError, OSError, TypeError, ValueError, ImportError) as exc:
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
    return dict(module_provenance=provenance, module_sha256=digests,
                namespace_package_paths=namespaces, provenance_errors=errors)


def bind_harness():
    """Expose only this evals package, without adding its checkout to sys.path."""
    directory = ROOT / "evals"
    for name, module in tuple(sys.modules.items()):
        if name == "evals" or name.startswith("evals."):
            if not Path(module.__file__).resolve(strict=True).is_relative_to(directory):
                raise ValueError(f"foreign cached eval helper: {name}")
    if "evals" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "evals", directory / "__init__.py", submodule_search_locations=[str(directory)])
        module = importlib.util.module_from_spec(spec)
        sys.modules["evals"] = module
        spec.loader.exec_module(module)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--product-root", help="Exact candidate checkout; default is this checkout")
    parser.add_argument("--copy-artifacts", action="store_true", help="Copy generated SQLite/journey evidence into output")
    args = parser.parse_args(argv)
    product = Path(args.product_root).resolve() if args.product_root else ROOT
    output = Path(args.out).absolute()
    output.mkdir(parents=True, exist_ok=False)
    checks = {"cached_modules": source_provenance(product, require_loaded=False)}
    original_path = sys.path[:]
    try:
        if not checks["cached_modules"]["provenance_errors"]:
            sys.path[:0] = [str(product / "src"), str(product)]
            try:
                for name in SOURCE_MODULES:
                    importlib.import_module(name)
                bind_harness()
            except Exception as exc:
                checks["cached_modules"]["provenance_errors"].append(
                    f"binding: {type(exc).__name__}: {exc}")
        checks["before_discovery"] = source_provenance(product)
        binding_errors = any(check["provenance_errors"] for check in checks.values())
        suite = (unittest.TestSuite() if binding_errors else
                 unittest.defaultTestLoader.discover(str(ROOT / "tests_evals")))
        checks["after_discovery"] = source_provenance(product)
        if checks["after_discovery"]["provenance_errors"]:
            suite = unittest.TestSuite()
        result, summary = run_suite(suite, REQUIRED_TESTS)
        checks["after_execution"] = source_provenance(product)
    finally:
        # Nested synthetic controls cannot leave import precedence changed.
        sys.path[:] = original_path
    errors = sorted({error for check in checks.values() for error in check["provenance_errors"]})
    summary.update(checks["after_execution"], provenance_checks=checks, provenance_errors=errors)
    if errors:
        summary["passed"] = False
        summary["gate_failures"].append("source_module_provenance")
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
