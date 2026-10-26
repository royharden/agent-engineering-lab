"""Gate controls use synthetic suites/packages, independently of product defects.

The control wheel is a complete pure-Python wheel with metadata and RECORD. Its
small public interface verifies import isolation, not m9 product correctness.
"""
import base64
from contextlib import redirect_stderr, redirect_stdout
import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from evals import check_wheel, run


def control_case(identity, outcome="pass"):
    class Case(unittest.TestCase):
        def id(self):
            return identity

        def runTest(self):
            if outcome == "skip":
                self.skipTest("required control unavailable")
            if outcome == "fail":
                self.fail("deliberate assertion failure")
            if outcome == "error":
                raise RuntimeError("deliberate execution error")
    return Case()


class EvalGateControls(unittest.TestCase):
    def setUp(self):
        # Preserve the controls and reports just like other eval artifacts.
        self.control_root = Path(tempfile.mkdtemp(prefix="m9-eval-gates-"))
        self.root = self.control_root

    def runner(self, scenario):
        identities = sorted(run.REQUIRED_TESTS)
        if scenario == "empty":
            identities = []
        elif scenario == "missing":
            identities.pop()
        suite = unittest.TestSuite(control_case(identity,
            "skip" if scenario == "all_skipped" else
            scenario if index == 0 and scenario in ("skip", "fail", "error") else "pass")
            for index, identity in enumerate(identities))
        output = self.control_root / "runner"
        with patch.object(unittest.defaultTestLoader, "discover", return_value=suite), \
             redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            code = run.main(["--out", str(output)])
        return code, json.loads((output / "eval-summary.json").read_text(encoding="utf-8"))

    def test_runner_positive_executes_every_required_case(self):
        code, summary = self.runner("pass")
        self.assertEqual(code, 0)
        self.assertTrue(summary["passed"])
        self.assertEqual(summary["tests_run"], len(run.REQUIRED_TESTS))
        self.assertEqual(summary["successful_tests"], sorted(run.REQUIRED_TESTS))

    def test_runner_empty_suite_fails_with_real_zero_count(self):
        code, summary = self.runner("empty")
        self.assertEqual((code, summary["passed"], summary["tests_run"]), (1, False, 0))
        self.assertIn("zero_tests_executed", summary["gate_failures"])
        self.assertEqual(summary["missing_required_tests"], sorted(run.REQUIRED_TESTS))

    def test_runner_missing_required_case_fails_even_when_collected_cases_pass(self):
        code, summary = self.runner("missing")
        self.assertEqual((code, summary["failures"], summary["errors"]), (1, 0, 0))
        self.assertEqual(len(summary["missing_required_tests"]), 1)
        self.assertEqual(summary["tests_run"], len(run.REQUIRED_TESTS) - 1)

    def test_runner_all_skipped_and_one_skipped_required_case_fail(self):
        root = self.control_root
        for scenario, skipped in (("all_skipped", len(run.REQUIRED_TESTS)), ("skip", 1)):
            with self.subTest(scenario=scenario):
                self.control_root = root / scenario
                self.control_root.mkdir()
                code, summary = self.runner(scenario)
                self.assertEqual((code, summary["passed"], summary["skipped"]), (1, False, skipped))
                self.assertEqual(len(summary["skipped_details"]), skipped)
                self.assertIn("required control unavailable", summary["skipped_details"][0]["reason"])

    def test_runner_failures_and_errors_retain_reporter_details(self):
        root = self.control_root
        for scenario, field, message in (("fail", "failure_details", "deliberate assertion failure"),
                                          ("error", "error_details", "deliberate execution error")):
            with self.subTest(scenario=scenario):
                self.control_root = root / scenario
                self.control_root.mkdir()
                code, summary = self.runner(scenario)
                self.assertEqual((code, summary["passed"]), (1, False))
                self.assertEqual(len(summary[field]), 1)
                self.assertIn(message, summary[field][0]["traceback"])
                self.assertEqual(summary["tests_run"], len(run.REQUIRED_TESTS))

    def wheel(self, scenario="pass", missing=None):
        checkout = self.control_root / "control-checkout"
        checkout.mkdir()
        for relative in ("evals/__init__.py", "evals/run.py", "evals/public_dev.py"):
            target = checkout / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(run.ROOT / relative, target)
        fixture = checkout / "fixtures/dev/public.json"
        fixture.parent.mkdir(parents=True)
        fixture.write_text('{"control": true}', encoding="utf-8")
        # These poison fallbacks must never be copied or imported by the child.
        for package in ("m9", "scorer"):
            path = checkout / package / "__init__.py"
            path.parent.mkdir()
            path.write_text("raise RuntimeError('checkout source fallback')\n", encoding="utf-8")
        test_file = checkout / "tests_evals/test_public_dev.py"
        test_file.parent.mkdir()
        methods = sorted(identity.rsplit(".", 1)[1] for identity in run.WHEEL_REQUIRED_TESTS)
        source = ["import json, unittest", "from pathlib import Path", "import m9, scorer",
                  "class PublicDevEval(unittest.TestCase):"]
        if scenario == "empty":
            source.append("    pass")
        else:
            for index, method in enumerate(methods):
                if scenario == "missing" and index == 0:
                    continue
                if scenario == "all_skipped" or (scenario == "skip" and index == 0):
                    source.append("    @unittest.skip('required wheel control unavailable')")
                source += [f"    def {method}(self):",
                           "        self.assertEqual(m9.CONTROL, 'wheel-m9')",
                           "        self.assertEqual(scorer.CONTROL, 'wheel-scorer')",
                           "        fixture = Path(__file__).resolve().parents[1] / 'fixtures/dev/public.json'",
                           "        self.assertTrue(json.loads(fixture.read_text())['control'])"]
                if scenario == "fail" and index == 0:
                    source.append("        self.fail('deliberate wheel failure')")
        test_file.write_text("\n".join(source) + "\n", encoding="utf-8")
        files = {f"{package}/__init__.py": f"CONTROL = 'wheel-{package}'\n".encode()
                 for package in ("m9", "scorer") if package != missing}
        info = "m9_gate_control-1.0.dist-info"
        files[f"{info}/METADATA"] = b"Metadata-Version: 2.1\nName: m9-gate-control\nVersion: 1.0\n"
        files[f"{info}/WHEEL"] = b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
        records = io.StringIO()
        writer = csv.writer(records)
        for name, data in files.items():
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            writer.writerow((name, "sha256=" + digest, len(data)))
        writer.writerow((f"{info}/RECORD", "", ""))
        files[f"{info}/RECORD"] = records.getvalue().encode()
        wheel = self.control_root / "m9_gate_control-1.0-py3-none-any.whl"
        with zipfile.ZipFile(wheel, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        output = self.control_root / "wheel-check"
        with patch.object(check_wheel, "ROOT", checkout), redirect_stdout(io.StringIO()):
            code = check_wheel.main(["--wheel", str(wheel), "--out", str(output)])
        summary = json.loads((output / "wheel-result.json").read_text(encoding="utf-8"))
        return code, summary, output

    def test_valid_wheel_passes_with_both_imports_under_extraction(self):
        code, summary, output = self.wheel()
        self.assertEqual((code, summary["passed"], summary["tests_run"]), (0, True, 2))
        self.assertEqual(set(summary["module_provenance"]), {"m9", "scorer"})
        for path in summary["module_provenance"].values():
            self.assertTrue(Path(path).resolve().is_relative_to((output / "installed").resolve()))
        staged = {path.relative_to(output / "public-harness").as_posix()
                  for path in (output / "public-harness").rglob("*") if path.is_file()
                  and "__pycache__" not in path.parts}
        self.assertEqual(staged, {"evals/__init__.py", "evals/run.py", "evals/public_dev.py",
                                  "tests_evals/test_public_dev.py", "fixtures/dev/public.json"})

    def test_wheel_missing_scorer_or_m9_rejects_without_source_fallback(self):
        root = self.control_root
        for missing in ("scorer", "m9"):
            with self.subTest(missing=missing):
                self.control_root = root / missing
                self.control_root.mkdir()
                code, summary, _ = self.wheel(missing=missing)
                self.assertEqual((code, summary["passed"], summary["tests_run"]), (1, False, 0))
                self.assertNotIn(missing, summary["module_provenance"])
                self.assertTrue(any(error.startswith(missing + ": ModuleNotFoundError")
                                    for error in summary["provenance_errors"]))
                self.assertIn("wheel_module_provenance", summary["gate_failures"])
        # Exercise the actual --copy-artifacts path with the stable base, after
        # control_root has moved to a scenario child. Keep the copy outside it.
        output = Path(tempfile.mkdtemp(prefix="m9-eval-copy-")) / "retained"
        cases = [control_case(identity) for identity in sorted(run.REQUIRED_TESTS)]
        cases[0].root = self.root
        with patch.object(unittest.defaultTestLoader, "discover",
                          return_value=unittest.TestSuite(cases)), \
             redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            code = run.main(["--out", str(output), "--copy-artifacts"])
        self.assertEqual(code, 0)
        retained = output / "artifacts" / self.root.name
        report = json.loads((output / "eval-summary.json").read_text(encoding="utf-8"))
        self.assertIn(str(retained), report["copied_artifacts"])
        for scenario in ("scorer", "m9"):
            for relative in ("m9_gate_control-1.0-py3-none-any.whl",
                             "wheel-check/wheel-result.json", "wheel-check/wheel-suite.json",
                             "wheel-check/wheel-test.log"):
                self.assertEqual((retained / scenario / relative).read_bytes(),
                                 (self.root / scenario / relative).read_bytes())

    def test_wheel_empty_missing_skipped_and_failing_suites_fail_closed(self):
        root = self.control_root
        for scenario, count, skipped, failures in (("empty", 0, 0, 0), ("missing", 1, 0, 0),
                ("all_skipped", 2, 2, 0), ("skip", 2, 1, 0), ("fail", 2, 0, 1)):
            with self.subTest(scenario=scenario):
                self.control_root = root / scenario
                self.control_root.mkdir()
                code, summary, _ = self.wheel(scenario)
                self.assertEqual((code, summary["passed"]), (1, False))
                self.assertEqual((summary["tests_run"], summary["skipped"], summary["failures"]),
                                 (count, skipped, failures))
                self.assertEqual(len(summary["skipped_details"]), skipped)
                self.assertEqual(len(summary["failure_details"]), failures)
                if failures:
                    self.assertIn("deliberate wheel failure", summary["failure_details"][0]["traceback"])


if __name__ == "__main__":
    unittest.main()
