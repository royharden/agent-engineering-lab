"""Run the independent public-dev semantic eval against an actual wheel layout.

The source checkout is never on the child's import path. Extracted files remain
as evidence; no package private corpus is opened by the eval itself.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]

# This runs under -I. Only the wheel and an explicitly staged public harness are
# added; neither the checkout root nor its src directory is an import fallback.
CHILD_SCRIPT = """
import importlib
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import sys
import unittest

installed, harness, report = map(Path, sys.argv[1:])
sys.path[:0] = [str(installed), str(harness)]
from evals.run import WHEEL_REQUIRED_TESTS, run_suite

provenance = {}
provenance_errors = []
# PathFinder searches only the extraction, bypassing ambient editable finders.
# Validate both packages before executing either; a missing wheel package must
# never execute an installed checkout as a fallback, even in a project venv.
specs = {}
for name in ("m9", "scorer"):
    try:
        spec = importlib.machinery.PathFinder.find_spec(name, [str(installed)])
        if spec is None:
            raise ModuleNotFoundError(f"{name} is absent from extracted wheel")
        expected = (installed / name / "__init__.py").resolve(strict=True)
        if Path(spec.origin).resolve(strict=True) != expected:
            raise ValueError(f"{name} is not a regular extracted wheel package")
        specs[name] = spec
    except Exception as exc:
        provenance_errors.append(f"{name}: {type(exc).__name__}: {exc}")
for name, spec in specs.items():
    try:
        if provenance_errors:
            break
        module = sys.modules.get(name)
        if module is None:
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
        origin = Path(module.__file__).resolve(strict=True)
        if origin != (installed / name / "__init__.py").resolve(strict=True):
            raise ValueError(f"{name} resolved outside extracted wheel: {origin}")
        provenance[name] = str(origin)
    except Exception as exc:
        provenance_errors.append(f"{name}: {type(exc).__name__}: {exc}")
suite = (unittest.TestSuite() if provenance_errors else
         unittest.defaultTestLoader.discover(str(harness / "tests_evals"),
                                            pattern="test_public_dev.py"))
_, summary = run_suite(suite, WHEEL_REQUIRED_TESTS)
summary.update(module_provenance=provenance, provenance_errors=provenance_errors)
if provenance_errors:
    summary["gate_failures"].append("wheel_module_provenance")
    summary["passed"] = False
report.write_text(json.dumps(summary, indent=2) + "\\n", encoding="utf-8")
raise SystemExit(0 if summary["passed"] else 1)
"""


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheel", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    wheel = Path(args.wheel).resolve(strict=True)
    output = Path(args.out).absolute()
    output.mkdir(parents=True, exist_ok=False)
    installed = output / "installed"
    installed.mkdir()
    with zipfile.ZipFile(wheel) as archive:
        if sum(member.file_size for member in archive.infolist()) > 20*1024*1024:
            raise ValueError("oversize wheel")
        for member in archive.infolist():
            path = Path(member.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in member.filename or ":" in member.filename:
                raise ValueError("unsafe wheel path")
            if (member.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("wheel symlink")
        archive.extractall(installed)
    harness = output / "public-harness"
    for relative in ("evals/__init__.py", "evals/run.py", "evals/public_dev.py",
                     "tests_evals/test_public_dev.py", "fixtures/dev/public.json"):
        target = harness / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    child_report = output / "wheel-suite.json"
    process = subprocess.run([sys.executable, "-I", "-c", CHILD_SCRIPT, str(installed),
                              str(harness), str(child_report)],
                             cwd=harness, capture_output=True, text=True)
    (output/"wheel-test.log").write_text(process.stdout+process.stderr, encoding="utf-8")
    summary = json.loads(child_report.read_text(encoding="utf-8")) if child_report.exists() else dict(
        passed=False, gate_failures=["child_report_missing"])
    passed = process.returncode == 0 and summary.get("passed") is True
    summary.update(
        wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(), exit_code=process.returncode,
        passed=passed,
        command="isolated installed-wheel public development answer/mutation suite",
        scope="12 authored public dev tasks; no hidden corpus or paid model")
    (output/"wheel-result.json").write_text(json.dumps(summary, indent=2)+"\n", encoding="utf-8")
    print(process.stdout+process.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
