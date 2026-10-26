"""Offline public-dev regression runner, usable from any cwd.

Usage: python /path/to/evals/run.py --out /fresh/m9-output
Artifacts are preserved. No credentials, held-out inputs, or provider calls.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--product-root", help="Exact candidate checkout; default is this checkout")
    args = parser.parse_args()
    product = Path(args.product_root).resolve(strict=True) if args.product_root else ROOT
    if not (product / "src/m9").is_dir():
        raise ValueError("product root must contain src/m9")
    sys.path[:0] = [str(product / "src"), str(product)]
    output = Path(args.out).absolute()
    output.mkdir(parents=True, exist_ok=False)
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests_evals"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    summary = dict(mode="sample", label="SAMPLE / SIMULATED — not measured research",
        tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        skipped=len(result.skipped), passed=result.wasSuccessful(),
        failure_details=[dict(test=test.id(), traceback=detail) for test, detail in result.failures],
        error_details=[dict(test=test.id(), traceback=detail) for test, detail in result.errors],
        hidden_evals="not_run: forbidden", paid_models="not_run: no spend authority",
        python=sys.version, product_root=str(product))
    (output / "eval-summary.json").write_text(json.dumps(summary, indent=2)+"\n", encoding="utf-8")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
