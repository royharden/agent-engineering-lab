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
import subprocess
import sys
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

    def runner_args(self, output):
        # Synthetic inventory controls reuse the already selected target. They
        # must not silently retarget an outer alternate-product evaluation.
        module = sys.modules.get("m9")
        product = Path(module.__file__).resolve().parents[2] if module else run.ROOT
        return ["--out", str(output), "--product-root", str(product)]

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
            code = run.main(self.runner_args(output))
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
            code = run.main(self.runner_args(output) + ["--copy-artifacts"])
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

    def source_control(self, *, selected="alternate", missing=None, switch=None):
        """Two real, distinguishable public-source copies; no private fixtures.

        The staged discovery probe imports this complete gate module under a
        non-discovery name, then executes its real nested positive control.
        Only one probe is discovered, so the production inventory correctly
        rejects the miniature harness. Probe success is asserted separately.
        """
        harness = self.control_root / "source-harness"
        alternate = self.control_root / "alternate-product"
        for destination, label in ((harness, "baseline"), (alternate, "alternate")):
            for package in ("src/m9", "scorer"):
                if destination == alternate and package.split("/")[-1] == missing:
                    continue
                for source in (run.ROOT / package).rglob("*.py"):
                    target = destination / source.relative_to(run.ROOT)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(source.read_bytes())
                for relative in run.SOURCE_MODULES.values():
                    target = destination / relative
                    if target.is_file() and relative.startswith(package + "/"):
                        with target.open("a", encoding="utf-8") as handle:
                            handle.write(f"\nBINDING_CONTROL = {label!r}\n")
            fixture = destination / "fixtures/dev/public.json"
            fixture.parent.mkdir(parents=True)
            fixture.write_text(json.dumps(dict(binding_target=label)), encoding="utf-8")
        for relative in ("evals/__init__.py", "evals/run.py", "evals/check_wheel.py"):
            target = harness / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(run.ROOT / relative, target)
        tests = harness / "tests_evals"
        tests.mkdir()
        shutil.copyfile(Path(__file__), tests / "_gate_control.py")
        product = alternate if selected == "alternate" else harness
        expected = dict(product=str(product), label=selected, switch=switch,
                        foreign_oracle=str(harness / "scorer/oracle.py"))
        (harness / "expected.json").write_text(json.dumps(expected), encoding="utf-8")
        probe = '''import importlib.util
import json
from pathlib import Path
import sys
import unittest
import _gate_control
from evals import run
import m9, m9.contracts, scorer, scorer.oracle
import m9.adapters.mock

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = json.loads((ROOT / "expected.json").read_text())

def switch_oracle():
    spec = importlib.util.spec_from_file_location("scorer.oracle", EXPECTED["foreign_oracle"])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.modules["scorer.oracle"] = module

if EXPECTED["switch"] == "discovery":
    switch_oracle()

class BindingProbe(unittest.TestCase):
    def test_selected_modules_and_fixtures(self):
        product = Path(EXPECTED["product"]).resolve()
        for name, relative in run.SOURCE_MODULES.items():
            module = sys.modules[name]
            self.assertEqual(Path(module.__file__).resolve(), (product / relative).resolve())
            self.assertEqual(module.BINDING_CONTROL, EXPECTED["label"])
        fixture = Path(m9.__file__).resolve().parents[2] / "fixtures/dev/public.json"
        self.assertEqual(json.loads(fixture.read_text())["binding_target"], EXPECTED["label"])
        control = unittest.TestResult()
        _gate_control.EvalGateControls("test_runner_positive_executes_every_required_case").run(control)
        self.assertEqual((control.testsRun, control.failures, control.errors), (1, [], []))
        if EXPECTED["switch"] == "execution":
            switch_oracle()
'''
        (tests / "test_binding_probe.py").write_text(probe, encoding="utf-8")
        return harness, alternate, product

    def source_process(self, harness, product=None, *, entry="script", prelude=""):
        output = self.control_root / "source-result"
        args = ["--out", str(output)]
        if product is not None:
            args += ["--product-root", str(product)]
        script = harness / "evals/run.py"
        if entry == "script":
            command = [sys.executable, "-I", "-B", str(script), *args]
        else:
            code = "import runpy,sys\n" + prelude
            code += f"sys.argv = {[str(script), *args]!r}\n"
            if entry == "module":
                code += f"sys.path.insert(0, {str(harness)!r})\n"
                code += "runpy.run_module('evals.run', run_name='__main__')\n"
            else:
                code += f"runpy.run_path({str(script)!r}, run_name='__main__')\n"
            command = [sys.executable, "-I", "-B", "-c", code]
        process = subprocess.run(command, cwd=self.control_root, capture_output=True, text=True)
        (self.control_root / "source-test.log").write_text(
            process.stdout + process.stderr, encoding="utf-8")
        self.assertTrue((output / "eval-summary.json").is_file(), process.stdout + process.stderr)
        summary = json.loads((output / "eval-summary.json").read_text(encoding="utf-8"))
        self.assertEqual(process.returncode, 1)  # miniature suite cannot satisfy required inventory
        self.assertFalse(summary["passed"])
        return summary

    def assert_source_probe(self, summary, product):
        self.assertEqual((summary["tests_run"], summary["failures"], summary["errors"]), (1, 0, 0))
        self.assertEqual(summary["successful_tests"],
                         ["test_binding_probe.BindingProbe.test_selected_modules_and_fixtures"])
        self.assertEqual(summary["provenance_errors"], [])
        self.assertEqual(set(summary["gate_failures"]),
                         {"missing_required_tests", "required_tests_not_successful"})
        for check in summary["provenance_checks"].values():
            self.assertEqual(check["provenance_errors"], [])
        for name, relative in run.SOURCE_MODULES.items():
            path = (product / relative).resolve()
            self.assertEqual(Path(summary["module_provenance"][name]), path)
            self.assertEqual(summary["module_sha256"][name], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_source_cli_target_binding_and_duplicate_imports(self):
        root = self.control_root
        for entry, selected, explicit in (("script", "baseline", False),
                ("script", "alternate", True), ("module", "alternate", True),
                ("runpy", "alternate", True)):
            with self.subTest(entry=entry, selected=selected):
                self.control_root = root / (entry + "-" + selected)
                self.control_root.mkdir()
                harness, _, product = self.source_control(selected=selected)
                summary = self.source_process(harness, product if explicit else None, entry=entry)
                self.assert_source_probe(summary, product)
                if selected == "alternate":
                    for relative in run.SOURCE_MODULES.values():
                        self.assertNotEqual(hashlib.sha256((harness / relative).read_bytes()).hexdigest(),
                                            hashlib.sha256((product / relative).read_bytes()).hexdigest())

    def test_source_cli_missing_packages_fail_without_fallback(self):
        root = self.control_root
        for missing in ("m9", "scorer"):
            with self.subTest(missing=missing):
                self.control_root = root / missing
                self.control_root.mkdir()
                harness, _, product = self.source_control(missing=missing)
                summary = self.source_process(harness, product)
                self.assertEqual(summary["tests_run"], 0)
                self.assertIn("source_module_provenance", summary["gate_failures"])
                self.assertNotIn(missing, summary["module_provenance"])
                self.assertTrue(any(error.startswith(missing + ": FileNotFoundError")
                                    for error in summary["provenance_errors"]))

    def test_source_runner_cached_foreign_and_mixed_modules_fail_closed(self):
        root = self.control_root
        for mixed in (False, True, "namespace"):
            with self.subTest(mixed=mixed):
                self.control_root = root / str(mixed)
                self.control_root.mkdir()
                harness, _, product = self.source_control()
                m9_root = product if mixed else harness
                prelude = f"sys.path[:0] = {[str(m9_root / 'src'), str(harness)]!r}\n"
                prelude += "import m9.contracts,scorer.oracle\n"
                if mixed == "namespace":
                    # Both concrete packages are selected correctly; an extra
                    # namespace fallback must still make the binding fail.
                    prelude = f"sys.path[:0] = {[str(product / 'src'), str(product)]!r}\n"
                    prelude += "import m9.contracts,scorer.oracle,m9.adapters\n"
                    prelude += f"m9.adapters.__path__.append({str(harness / 'src/m9/adapters')!r})\n"
                summary = self.source_process(harness, product, entry="runpy", prelude=prelude)
                self.assertEqual(summary["tests_run"], 0)
                self.assertIn("source_module_provenance", summary["gate_failures"])
                self.assertEqual(Path(summary["module_provenance"]["m9.contracts"]),
                                 (m9_root / "src/m9/contracts.py").resolve())
                scorer_root = product if mixed == "namespace" else harness
                self.assertEqual(Path(summary["module_provenance"]["scorer.oracle"]),
                                 (scorer_root / "scorer/oracle.py").resolve())

    def test_source_runner_repeated_target_and_retarget_refusal(self):
        harness, _, product = self.source_control()
        outputs = [self.control_root / f"repeat-{index}" for index in range(3)]
        code = f"import runpy,sys,json\nrunner=runpy.run_path({str(harness / 'evals/run.py')!r})\n"
        code += "original_path=sys.path[:]\n"
        for index, target in enumerate((product, product, harness)):
            code += f"runner['main']({['--out', str(outputs[index]), '--product-root', str(target)]!r})\n"
            code += "assert sys.path == original_path\n"
        process = subprocess.run([sys.executable, "-I", "-B", "-c", code],
                                 cwd=self.control_root, capture_output=True, text=True)
        (self.control_root / "source-test.log").write_text(process.stdout + process.stderr, encoding="utf-8")
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        for output in outputs[:2]:
            self.assert_source_probe(json.loads((output / "eval-summary.json").read_text()), product)
        refused = json.loads((outputs[2] / "eval-summary.json").read_text())
        self.assertEqual(refused["tests_run"], 0)
        self.assertIn("source_module_provenance", refused["gate_failures"])
        self.assertEqual(Path(refused["module_provenance"]["scorer.oracle"]),
                         (product / "scorer/oracle.py").resolve())

    def test_source_runner_rechecks_provenance_after_discovery_and_execution(self):
        root = self.control_root
        for switch, count in (("discovery", 0), ("execution", 1)):
            with self.subTest(switch=switch):
                self.control_root = root / switch
                self.control_root.mkdir()
                harness, _, product = self.source_control(switch=switch)
                summary = self.source_process(harness, product)
                self.assertEqual((summary["tests_run"], summary["failures"], summary["errors"]),
                                 (count, 0, 0))
                self.assertIn("source_module_provenance", summary["gate_failures"])
                self.assertEqual(Path(summary["module_provenance"]["scorer.oracle"]),
                                 (harness / "scorer/oracle.py").resolve())


if __name__ == "__main__":
    unittest.main()
