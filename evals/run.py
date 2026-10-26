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


class EvidenceResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.artifact_roots = set()

    def stopTest(self, test):
        root = getattr(test, "root", None)
        if isinstance(root, Path) and root.name.startswith("m9-rv2-"):
            self.artifact_roots.add(root)
        super().stopTest(test)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--product-root", help="Exact candidate checkout; default is this checkout")
    parser.add_argument("--copy-artifacts", action="store_true", help="Copy generated SQLite/journey evidence into output")
    args = parser.parse_args()
    product = Path(args.product_root).resolve(strict=True) if args.product_root else ROOT
    if not (product / "src/m9").is_dir():
        raise ValueError("product root must contain src/m9")
    sys.path[:0] = [str(product / "src"), str(product)]
    output = Path(args.out).absolute()
    output.mkdir(parents=True, exist_ok=False)
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests_evals"))
    result = unittest.TextTestRunner(verbosity=2, resultclass=EvidenceResult).run(suite)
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
    summary = dict(mode="sample", label="SAMPLE / SIMULATED — not measured research",
        tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        skipped=len(result.skipped), passed=result.wasSuccessful(),
        failure_details=[dict(test=test.id(), traceback=detail) for test, detail in result.failures],
        error_details=[dict(test=test.id(), traceback=detail) for test, detail in result.errors],
        hidden_evals="not_run: forbidden", paid_models="not_run: no spend authority",
        python=sys.version, product_root=str(product), copied_artifacts=retained)
    (output / "eval-summary.json").write_text(json.dumps(summary, indent=2)+"\n", encoding="utf-8")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
