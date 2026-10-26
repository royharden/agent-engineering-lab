"""Real child CLI journey against bundled public sample fixtures, offline."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
LABEL = "SAMPLE / SIMULATED — not measured research"


def cli(*args, entry="cli"):
    # Explicit benign environment: never enumerate/copy the user's environment.
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", str(ROOT / "tests" / "guarded_cli.py"), str(ROOT), entry, *map(str, args)],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert "M9_TEST_GUARDS_ACTIVE" in result.stdout, result.stderr
    return result


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def sample_pair(tmp_path_factory):
    root = tmp_path_factory.mktemp("cli-public-sample")
    outputs = [root / "first", root / "second"]
    for output in outputs:
        result = cli("--mode", "sample", "--out", output, entry="demo")
        assert result.returncode == 0, result.stdout + result.stderr
        assert LABEL in result.stdout
    return outputs


def test_sample_has_full_joined_schedule_and_reproducible_results(sample_pair):
    first, second = sample_pair
    bundle = load(first / "run.json")
    assert bundle["mode"] == "sample"
    assert bundle["label"] == LABEL
    assert len(bundle["schedule"]) == len(bundle["runs"]) == len(bundle["artifacts"]) == 36
    planned = {row["run_id"] for row in bundle["schedule"]}
    assert len(planned) == 36
    assert {row["run_id"] for row in bundle["runs"]} == planned
    verdicts = load(first / "verdicts.json")
    assert {row["run_id"] for row in verdicts} == planned
    ledger = load(first / "ledger.json")
    assert len(ledger["attempts"]) == 72
    assert {row["run_id"] for row in ledger["attempts"]} == planned
    assert all(row["known_cost_usd"] == "0" for row in ledger["attempts"])
    assert load(first / "sample-seal.json") == load(second / "sample-seal.json")
    assert load(first / "provenance.json")["campaign_id"] != load(second / "provenance.json")["campaign_id"]
    assert load(first / "report" / "normalized-results.json") == load(second / "report" / "normalized-results.json")
    # The draw wrapper binds each raw campaign result. Compare its retained
    # method/seed/index data, while preserving distinct raw result identities.
    first_draws = load(first / "report" / "bootstrap-draws.json")
    second_draws = load(second / "report" / "bootstrap-draws.json")
    assert first_draws.pop("result_hash") != second_draws.pop("result_hash")
    assert first_draws == second_draws


def eval_args(source, output):
    study = load(source / "run.json")["schedule"][0]["study_id"]
    return ["eval", "--study", study, "--bundle", source / "run.json", "--ledger", source / "ledger.json",
            "--verdicts", source / "verdicts.json", "--seal", source / "sample-seal.json",
            "--tasks", source / "public-tasks.json", "--out", output]


def test_evidence_only_replay_and_clinic(sample_pair, tmp_path):
    source = sample_pair[0]
    output = tmp_path / "replay"
    result = cli(*eval_args(source, output), "--draft-verdicts", source / "draft-verdicts.json",
                 "--public-checks", source / "public-checks.json")
    assert result.returncode == 0, result.stdout + result.stderr
    assert load(output / "normalized-results.json") == load(source / "report" / "normalized-results.json")
    assert load(output / "clinic" / "clinic.json") == load(source / "clinic" / "clinic.json")


def test_refuses_overwrite_and_wrong_study_without_touching_evidence(sample_pair, tmp_path):
    source = sample_pair[0]
    original = (source / "run.json").read_bytes()
    result = cli("demo", "--out", source)
    assert result.returncode == 2
    assert (source / "run.json").read_bytes() == original
    args = eval_args(source, tmp_path / "wrong-study")
    args[2] = "sample-wrong-study"
    result = cli(*args)
    assert result.returncode == 2
    assert "study_identity_mismatch" in result.stderr
    assert not (tmp_path / "wrong-study").exists()


def test_refuses_mixed_mode_and_incomplete_clinic_inputs(sample_pair, tmp_path):
    source = sample_pair[0]
    ledger = load(source / "ledger.json")
    ledger["mode"] = "live"
    mixed = tmp_path / "mixed-ledger.json"
    mixed.write_text(json.dumps(ledger), encoding="utf-8")
    args = eval_args(source, tmp_path / "mixed")
    args[args.index("--ledger") + 1] = mixed
    result = cli(*args)
    assert result.returncode == 2
    assert "live_not_authorized" in result.stderr
    assert not (tmp_path / "mixed").exists()
    result = cli(*eval_args(source, tmp_path / "partial-clinic"),
                 "--draft-verdicts", source / "draft-verdicts.json")
    assert result.returncode == 2
    assert "clinic_evidence_requires_both_inputs" in result.stderr


def test_live_always_refuses_even_with_forged_approval(tmp_path):
    result = cli("run", "--study", "forged", "--mode", "live", "--approval", "forged")
    assert result.returncode == 2
    assert "live_disabled_source_only" in result.stderr
