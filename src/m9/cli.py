"""Local sample orchestration and evidence-only analysis; live dispatch absent.

Source construction only. Nothing here has been executed or runtime validated.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import uuid

from m9.contracts import (BoundaryError, SAMPLE_LABEL, bounded_local_path,
                          canonical_json, content_hash, metadata_json_loads)


def _input(path: str) -> object:
    candidate = Path(path).absolute()
    safe = bounded_local_path(candidate.parent, candidate.name)
    # Bound before allocating file contents, then recheck exact bytes at decode.
    if safe.stat().st_size > 32 * 1024 * 1024:
        raise BoundaryError("metadata_too_large")
    with safe.open("rb") as stream:
        return metadata_json_loads(stream.read(32 * 1024 * 1024 + 1))


def _fresh_directory(path: str) -> Path:
    target = Path(path).absolute()
    safe = bounded_local_path(target.parent, target.name)
    # Every sample owns a fresh directory. Never resume ambiguous attempts or
    # overwrite evidence; operator chooses a new location after inspecting it.
    safe.mkdir(parents=True, exist_ok=False)
    return safe


def _write(root: Path, name: str, value: object) -> None:
    target = bounded_local_path(root, name)
    with target.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(canonical_json(value) + "\n")


def _score(public: list[dict], private: dict, runs: list[dict],
           artifacts: list[dict]) -> list[dict]:
    from scorer import score_artifact
    from m9.validator import validate_public

    tasks = {task["task_id"]: task for task in public}
    by_run = {row["run_id"]: row for row in runs}
    if len(tasks) != len(public) or len(by_run) != len(runs):
        raise BoundaryError("duplicate_identity")
    seen: set[str] = set()
    verdicts: list[dict] = []
    for artifact in artifacts:
        run_id = artifact["run_id"]
        if run_id in seen or run_id not in by_run:
            raise BoundaryError("invalid_artifact_join")
        seen.add(run_id)
        row = by_run[run_id]
        task = tasks[row["task_id"]]
        scored_artifact = dict(artifact, state=row["state"])
        verdict = score_artifact(task, private[task["task_id"]], scored_artifact)
        # Final public validation is diagnostic AFTER policy submission/scoring.
        # It cannot change independent semantic fail to pass, or feed feedback.
        final = artifact.get("final_text")
        if (verdict["status"] == "fail" and verdict["primary_code"] == "oracle_failed"
                and isinstance(final, str)
                and not validate_public(final, task["public_constraints"])):
            verdict = dict(verdict)
            verdict["primary_code"] = "validator_passed_oracle_failed"
            verdict["diagnostics"] = [*verdict.get("diagnostics", []),
                                      {"code": "original_oracle_failed", "path": ""}]
        verdicts.append(verdict)
    return verdicts


def _demo(args: argparse.Namespace) -> int:
    from scorer import load_sample_tasks
    from m9.adapters.mock import MockAdapter
    from m9.analysis import analyze
    from m9.ledger import Ledger
    from m9.report import render_report
    from m9.runner import run_sample

    public, private = load_sample_tasks("sample")
    responses = _input(args.responses) if args.responses else None
    if responses is not None and not isinstance(responses, dict):
        raise BoundaryError("invalid_sample_responses")
    invocation_id = uuid.uuid4().hex
    root = _fresh_directory(args.out or f"runs/sample-{invocation_id}")
    campaign = "sample-" + invocation_id
    print(SAMPLE_LABEL)
    print(f"Fresh simulated campaign output: {root}")
    _write(root, "provenance.json", {"mode": "sample", "label": SAMPLE_LABEL,
           "invocation_id": invocation_id, "campaign_id": campaign,
           "public_task_hash": content_hash(public), "schedule_seed": args.seed,
           "response_script_hash": content_hash(responses),
           "seal_state": "provisional_sample_schedule_not_research_seal",
           "live_eligible": False})
    ledger = Ledger(root / "ledger.sqlite", campaign_id=campaign, cap_usd="0")
    try:
        ledger.fund("sample-zero-funding", "0")
        bundle = run_sample(public, ledger, MockAdapter(responses), seed=args.seed)
        snapshot = ledger.snapshot()
        ledger.export_jsonl(root / "ledger-events.jsonl")
    finally:
        ledger.close()
    # Persist completed policy evidence before independent scoring/analysis so
    # later source errors cannot erase the only copies of bounded artifacts.
    _write(root, "run.json", bundle)
    _write(root, "ledger.json", snapshot)
    verdicts = _score(public, private, bundle["runs"], bundle["artifacts"])
    _write(root, "verdicts.json", verdicts)
    result = analyze(bundle["schedule"], bundle["runs"], verdicts,
                     snapshot["attempts"], mode="sample", seed=args.analysis_seed,
                     common_costs=snapshot["non_model_costs"])
    # W5 sealed schedule integration is a tracked remaining construction seam.
    # Current runner schedule is a SAMPLE-only provisional engineering identity.
    paths = render_report(result, root / "report")
    print(SAMPLE_LABEL)
    print("Sample engineering output only; no measured research or live eligibility.")
    print(paths["markdown"])
    return 0


def _eval(args: argparse.Namespace) -> int:
    from m9.analysis import analyze
    from m9.report import render_report

    bundle = _input(args.bundle)
    ledger = _input(args.ledger)
    verdicts = _input(args.verdicts)
    if not isinstance(bundle, dict) or not isinstance(ledger, dict) or not isinstance(verdicts, list):
        raise BoundaryError("invalid_evidence_shape")
    schedule = bundle["schedule"]
    if not schedule or any(row.get("study_id") != args.study for row in schedule):
        raise BoundaryError("study_identity_mismatch")
    # This construction CLI accepts sample evidence only. No credential lookup,
    # provider initialization or research/live acceptance route exists here.
    if bundle.get("mode") != "sample" or ledger.get("mode") != "sample":
        raise BoundaryError("live_not_authorized")
    result = analyze(schedule, bundle["runs"], verdicts, ledger["attempts"],
                     mode="sample", seed=args.analysis_seed,
                     common_costs=ledger["non_model_costs"])
    paths = render_report(result, _fresh_directory(args.out))
    print(SAMPLE_LABEL)
    print(paths["markdown"])
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M9 source-construction CLI; live disabled")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Keyless synthetic sample (runtime unverified)")
    demo.add_argument("--mode", choices=["sample"], default="sample")
    demo.add_argument("--out")
    demo.add_argument("--seed", type=int, default=0)
    demo.add_argument("--analysis-seed", type=int, default=1729)
    demo.add_argument("--responses", help="Optional authored simulated run_id/stage responses")
    demo.set_defaults(handler=_demo)
    evaluate = commands.add_parser("eval", help="Reproduce sample report from exported evidence")
    evaluate.add_argument("--study", required=True, help="Exact study_id from run.json schedule")
    evaluate.add_argument("--bundle", required=True, help="Exported run.json")
    evaluate.add_argument("--ledger", required=True, help="Final ledger.json snapshot, not events")
    evaluate.add_argument("--verdicts", required=True)
    evaluate.add_argument("--out", required=True, help="Fresh report output directory")
    evaluate.add_argument("--analysis-seed", type=int, default=1729)
    evaluate.set_defaults(handler=_eval)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except Exception as exc:
        # Do not expose raw provider/parser/filesystem errors or artifact data.
        code = getattr(exc, "code", "sample_operation_failed")
        safe = code if isinstance(code, str) and code.replace("_", "").isalnum() else "sample_operation_failed"
        print(f"M9 stopped: {safe}; preserve output for inspection.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
