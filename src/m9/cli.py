"""Local sample orchestration and evidence-only analysis; live dispatch absent.

Source construction only. Nothing here has been executed or runtime validated.
"""

from __future__ import annotations

import argparse
import hashlib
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


def _sample_seal(public: list[dict], private: dict, seed: int,
                 response_document: dict) -> tuple[dict, list, dict]:
    import scorer
    from m9.study import seal_sample

    package = Path(__file__).absolute().parent
    scorer_root = Path(scorer.__file__).absolute().parent
    source_paths = {
        "runner": package / "runner" / "__init__.py",
        "validator": package / "validator" / "__init__.py",
        "mock": package / "adapters" / "mock" / "__init__.py",
        "contracts": package / "contracts.py",
        "cli": package / "cli.py",
        "oracle": scorer_root / "oracle.py",
        "task_loader": scorer_root / "tasks.py",
    }
    pins = {}
    for name, path in source_paths.items():
        safe = bounded_local_path(path.parent, path.name)
        with safe.open("rb") as stream:
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise BoundaryError("source_pin_too_large")
        pins[name] = hashlib.sha256(raw).hexdigest()
    policy_hash = content_hash({"sources": {name: pins[name] for name in
                               ("runner", "validator", "mock", "contracts", "cli")},
                               "response_script_hash": content_hash(response_document)})
    scorer_hash = content_hash({"sources": {name: pins[name] for name in ("oracle", "task_loader", "contracts")},
                                "private_sample_tasks_hash": content_hash(private)})
    manifest, schedule = seal_sample({"schedule_seed": seed, "policy_hash": policy_hash,
                                     "scorer_hash": scorer_hash,
                                     "tokenizer_identity": "mock_utf8_bytes_v1"}, public)
    return manifest, schedule, pins


def _verify_sample_seal(manifest: dict, schedule: list[dict], public: list[dict]) -> None:
    from m9.study import seal_sample

    # Reconstruct through the canonical producer: hash consistency alone cannot
    # bind task membership, stratum, seed, counterbalance or protocol row order.
    protocol = manifest["core"]["protocol"]
    expected, expected_schedule = seal_sample({
        "mode": "sample", "schedule_seed": protocol["schedule_seed"],
        "policy_hash": protocol["policy_hash"], "scorer_hash": protocol["scorer_hash"],
        "tokenizer_identity": protocol["tokenizer_identity"],
    }, public)
    if (content_hash(manifest) != content_hash(expected)
            or content_hash(schedule) != content_hash(expected_schedule)):
        raise BoundaryError("invalid_sample_seal")


def _staged_responses(document: object, public: list[dict], schedule: list[dict]) -> dict:
    """Expand authored sample strings by sealed tuple, never private answers."""
    if (not isinstance(document, dict)
            or set(document) != {"mode", "label", "provenance", "by_task"}
            or document["mode"] != "sample" or document["label"] != SAMPLE_LABEL
            or type(document["provenance"]) is not str
            or len(document["provenance"]) > 512):
        raise BoundaryError("invalid_sample_responses")
    tasks = document["by_task"]
    if not isinstance(tasks, dict) or set(tasks) != {task["task_id"] for task in public}:
        raise BoundaryError("invalid_sample_responses")
    for arms in tasks.values():
        if not isinstance(arms, dict) or set(arms) != {"B0", "B1"}:
            raise BoundaryError("invalid_sample_responses")
        for stages in arms.values():
            if not isinstance(stages, dict) or set(stages) != {"draft", "revise"}:
                raise BoundaryError("invalid_sample_responses")
            for raw in stages.values():
                if type(raw) is not str or len(raw.encode("utf-8", errors="strict")) > 4096:
                    raise BoundaryError("invalid_sample_responses")
    return {row["run_id"]: dict(tasks[row["task_id"]][row["condition"]])
            for row in schedule}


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


def _clinic_diagnostics(diagnostics: list[dict]) -> list[dict]:
    """Bound display metadata with explicit markers, never change validity."""
    projected: list[dict] = []
    for diagnostic in diagnostics[:255]:
        path = diagnostic["path"]
        if len(path.encode("utf-8", errors="strict")) > 1024:
            projected.append({"code": "diagnostic_path_omitted", "path": ""})
        else:
            projected.append({"code": diagnostic["code"], "path": path})
    if len(diagnostics) > 255:
        projected.append({"code": "diagnostics_truncated", "path": ""})
    return sorted(projected, key=lambda row: (row["code"], row["path"]))


def _clinic_inputs(public: list[dict], private: dict, runs: list[dict],
                   artifacts: list[dict]) -> tuple[list[dict], list[dict]]:
    """Diagnostic scorer calls occur after policy stop; never primary outcomes."""
    from scorer import score_artifact
    from m9.runner import mock_token_count
    from m9.validator import bounded_feedback, validate_public

    tasks = {task["task_id"]: task for task in public}
    run_map = {row["run_id"]: row for row in runs}
    draft_verdicts: list[dict] = []
    public_checks: list[dict] = []
    for artifact in artifacts:
        row = run_map[artifact["run_id"]]
        task = tasks[row["task_id"]]
        draft = artifact.get("draft_text")
        diagnostic_artifact = {
            "run_id": row["run_id"], "mode": "sample", "draft_text": None,
            "final_text": draft, "termination_code": None,
            "state": ("completed" if isinstance(draft, str)
                      and row["state"] in {"completed", "model_failed"} else "unscorable"),
        }
        # Original final verdict/counts are already fixed and never replaced by
        # these separate diagnostic views of the draft document.
        draft_verdicts.append(score_artifact(task, private[task["task_id"]], diagnostic_artifact))
        stage_checks: dict = {}
        full_draft_diagnostics = None
        for stage, text in (("draft", draft), ("final", artifact.get("final_text"))):
            if text is None:
                stage_checks[stage] = None
            else:
                diagnostics = validate_public(text, task["public_constraints"])
                # Validity and reconstructed B1 feedback use full diagnostics;
                # only the clinic's display projection has stricter limits.
                stage_checks[stage] = {"passed": not diagnostics,
                                       "diagnostics": _clinic_diagnostics(diagnostics)}
                if stage == "draft":
                    full_draft_diagnostics = diagnostics
        if row["condition"] == "B0":
            feedback = "withheld"
        elif full_draft_diagnostics is None:
            feedback = None
        else:
            feedback = bounded_feedback(full_draft_diagnostics, tokenizer=mock_token_count)
        public_checks.append({
            "run_id": row["run_id"], "mode": "sample",
            "provenance": "postsubmission_reconstruction",
            "draft": stage_checks["draft"], "final": stage_checks["final"],
            "feedback_text": feedback,
        })
    return draft_verdicts, public_checks


def _render_clinic(public: list[dict], bundle: dict, verdicts: list[dict],
                   ledger: dict, analysis: dict, drafts: list[dict], checks: list[dict],
                   output_dir: Path) -> dict:
    from m9.report import build_failure_clinic, render_failure_clinic

    clinic = build_failure_clinic(public, bundle["runs"], bundle["artifacts"],
                                  verdicts, drafts, ledger["attempts"], analysis,
                                  checks, mode="sample")
    return render_failure_clinic(clinic, output_dir)


def _demo(args: argparse.Namespace) -> int:
    import scorer
    from scorer import load_sample_tasks
    from m9.adapters.mock import MockAdapter
    from m9.analysis import analyze
    from m9.ledger import Ledger
    from m9.report import render_report
    from m9.runner import run_sample

    public, private = load_sample_tasks("sample")
    fixture_root = Path(scorer.__file__).absolute().parent.parent
    response_path = args.responses or str(bounded_local_path(
        fixture_root, "fixtures/trajectories/sample-responses.json"))
    response_document = _input(response_path)
    manifest, schedule, source_pins = _sample_seal(public, private, args.seed, response_document)
    _verify_sample_seal(manifest, schedule, public)
    responses = _staged_responses(response_document, public, schedule)
    invocation_id = uuid.uuid4().hex
    root = _fresh_directory(args.out or f"runs/sample-{invocation_id}")
    campaign = "sample-" + invocation_id
    print(SAMPLE_LABEL)
    print(f"Fresh simulated campaign output: {root}")
    _write(root, "provenance.json", {"mode": "sample", "label": SAMPLE_LABEL,
           "invocation_id": invocation_id, "campaign_id": campaign,
           "public_task_hash": content_hash(public), "schedule_seed": args.seed,
           "response_script_hash": content_hash(response_document),
           "sample_seal_hash": manifest["seal_hash"],
           "seal_state": "sample_engineering_seal_not_research_custody",
           "live_eligible": False})
    _write(root, "sample-seal.json", manifest)
    _write(root, "public-tasks.json", public)
    _write(root, "source-pins.json", source_pins)
    ledger = Ledger(root / "ledger.sqlite", campaign_id=campaign, cap_usd="0")
    try:
        ledger.fund("sample-zero-funding", "0")
        bundle = run_sample(public, ledger, MockAdapter(responses), seed=args.seed, schedule=schedule)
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
    paths = render_report(result, root / "report")
    drafts, checks = _clinic_inputs(public, private, bundle["runs"], bundle["artifacts"])
    _write(root, "draft-verdicts.json", drafts)
    _write(root, "public-checks.json", checks)
    clinic_paths = _render_clinic(public, bundle, verdicts, snapshot, result,
                                 drafts, checks, root / "clinic")
    print(SAMPLE_LABEL)
    print("Sample engineering output only; no measured research or live eligibility.")
    print(paths["markdown"])
    print(clinic_paths["markdown"])
    return 0


def _eval(args: argparse.Namespace) -> int:
    from m9.analysis import analyze
    from m9.report import render_report

    bundle = _input(args.bundle)
    ledger = _input(args.ledger)
    verdicts = _input(args.verdicts)
    manifest = _input(args.seal)
    public = _input(args.tasks)
    if bool(args.draft_verdicts) != bool(args.public_checks):
        raise BoundaryError("clinic_evidence_requires_both_inputs")
    if not isinstance(bundle, dict) or not isinstance(ledger, dict) or not isinstance(verdicts, list):
        raise BoundaryError("invalid_evidence_shape")
    schedule = bundle["schedule"]
    if not isinstance(manifest, dict) or not isinstance(public, list):
        raise BoundaryError("invalid_sample_seal")
    _verify_sample_seal(manifest, schedule, public)
    if not schedule or any(row.get("study_id") != args.study for row in schedule):
        raise BoundaryError("study_identity_mismatch")
    # This construction CLI accepts sample evidence only. No credential lookup,
    # provider initialization or research/live acceptance route exists here.
    if bundle.get("mode") != "sample" or ledger.get("mode") != "sample":
        raise BoundaryError("live_not_authorized")
    result = analyze(schedule, bundle["runs"], verdicts, ledger["attempts"],
                     mode="sample", seed=args.analysis_seed,
                     common_costs=ledger["non_model_costs"])
    root = _fresh_directory(args.out)
    paths = render_report(result, root)
    if args.draft_verdicts:
        drafts, checks = _input(args.draft_verdicts), _input(args.public_checks)
        if not isinstance(drafts, list) or not isinstance(checks, list):
            raise BoundaryError("invalid_clinic_evidence")
        clinic_paths = _render_clinic(public, bundle, verdicts, ledger, result,
                                     drafts, checks, root / "clinic")
        print(clinic_paths["markdown"])
    print(SAMPLE_LABEL)
    print(paths["markdown"])
    return 0


def _seal_command(args: argparse.Namespace) -> int:
    from scorer import load_sample_tasks
    from m9.study import seal_sample

    protocol = _input(args.protocol)
    if not isinstance(protocol, dict):
        raise BoundaryError("invalid_protocol")
    public, _private = load_sample_tasks("sample")
    manifest, schedule = seal_sample(protocol, public)
    _verify_sample_seal(manifest, schedule, public)
    root = _fresh_directory(args.out)
    _write(root, "sample-seal.json", manifest)
    _write(root, "public-tasks.json", public)
    _write(root, "schedule.json", schedule)
    print(SAMPLE_LABEL)
    print(manifest["study_id"])
    return 0


def _refuse_live(_args: argparse.Namespace) -> int:
    raise BoundaryError("live_disabled_source_only")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M9 source-construction CLI; live disabled")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Keyless synthetic sample (runtime unverified)")
    demo.add_argument("--mode", choices=["sample"], default="sample")
    demo.add_argument("--out")
    demo.add_argument("--seed", type=int, default=0)
    demo.add_argument("--analysis-seed", type=int, default=1729)
    demo.add_argument("--responses", help="Authored by_task sample trajectory JSON; defaults to bundled data")
    demo.set_defaults(handler=_demo)
    evaluate = commands.add_parser("eval", help="Reproduce sample report from exported evidence")
    evaluate.add_argument("--study", required=True, help="Exact study_id from run.json schedule")
    evaluate.add_argument("--bundle", required=True, help="Exported run.json")
    evaluate.add_argument("--ledger", required=True, help="Final ledger.json snapshot, not events")
    evaluate.add_argument("--verdicts", required=True)
    evaluate.add_argument("--seal", required=True, help="Matching sample-seal.json")
    evaluate.add_argument("--tasks", required=True, help="Matching sealed public-tasks.json; no private gold")
    evaluate.add_argument("--draft-verdicts", help="Optional saved postsubmission diagnostic draft scores")
    evaluate.add_argument("--public-checks", help="Required together with --draft-verdicts for clinic replay")
    evaluate.add_argument("--out", required=True, help="Fresh report output directory")
    evaluate.add_argument("--analysis-seed", type=int, default=1729)
    evaluate.set_defaults(handler=_eval)
    study = commands.add_parser("study", help="Sample engineering seal only")
    study_commands = study.add_subparsers(dest="study_command", required=True)
    seal = study_commands.add_parser("seal")
    seal.add_argument("protocol", help="Sample protocol JSON; never a credential file")
    seal.add_argument("--out", required=True, help="Fresh output directory")
    seal.set_defaults(handler=_seal_command)
    live = commands.add_parser("run", help="Live dispatch is disabled in this construction phase")
    live.add_argument("--study", required=True)
    live.add_argument("--mode", choices=["live"], default="live")
    live.add_argument("--approval", help="Ignored; source-only live dispatch always refuses")
    live.set_defaults(handler=_refuse_live)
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
