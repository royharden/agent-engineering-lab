"""Installed m9 console sample, then a later process reloads the SQLite ledger."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from m9.contracts import SAMPLE_LABEL

ROOT = Path(__file__).resolve().parents[1]
SCHEDULE_ROWS = 36
ATTEMPTS_PER_ROW = 2


def console_script():
    scripts = Path(sys.executable).parent
    for name in ("m9.exe", "m9"):
        candidate = scripts / name
        if candidate.is_file():
            return candidate
    pytest.fail(f"installed m9 console script not beside {sys.executable}")


def child_env():
    keys = ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH")
    env = {key: os.environ[key] for key in keys if key in os.environ}
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONNOUSERSITE"] = "1"
    return env


def run_sample(out: Path):
    result = subprocess.run(
        [str(console_script()), "demo", "--mode", "sample", "--out", str(out)],
        cwd=ROOT,
        env=child_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert SAMPLE_LABEL in result.stdout
    return result


@pytest.fixture(scope="module")
def sample_dirs(tmp_path_factory):
    root = tmp_path_factory.mktemp("shipped-sample")
    outs = [root / "run-1", root / "run-2"]
    for out in outs:
        run_sample(out)
    return outs


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_two_fresh_samples_have_schedule_and_attempt_ledger(sample_dirs):
    first, second = sample_dirs
    for out in (first, second):
        bundle = load(out / "run.json")
        ledger = load(out / "ledger.json")
        planned = {row["run_id"] for row in bundle["schedule"]}
        assert bundle["label"] == SAMPLE_LABEL
        assert bundle["mode"] == "sample"
        assert len(bundle["schedule"]) == SCHEDULE_ROWS
        assert {row["run_id"] for row in bundle["runs"]} == planned
        assert len(ledger["attempts"]) == SCHEDULE_ROWS * ATTEMPTS_PER_ROW
        assert {row["run_id"] for row in ledger["attempts"]} == planned
        assert (out / "ledger.sqlite").is_file()
    first_id = load(first / "provenance.json")["campaign_id"]
    second_id = load(second / "provenance.json")["campaign_id"]
    assert first_id != second_id


RELOAD = """
import json
import sys
from pathlib import Path
from m9.ledger import Ledger

out = Path(sys.argv[1])
provenance = json.loads((out / "provenance.json").read_text(encoding="utf-8"))
expected = json.loads((out / "ledger.json").read_text(encoding="utf-8"))
bundle = json.loads((out / "run.json").read_text(encoding="utf-8"))
ledger = Ledger(out / "ledger.sqlite", campaign_id=provenance["campaign_id"], cap_usd="0")
try:
    snap = ledger.snapshot()
finally:
    ledger.close()
if snap["attempts"] != expected["attempts"]:
    raise SystemExit("attempt_reload_mismatch")
if len(bundle["schedule"]) != 36 or bundle["label"] != provenance["label"]:
    raise SystemExit("schedule_reload_mismatch")
print("reloaded", len(snap["attempts"]))
"""


def test_later_process_reloads_sqlite_ledger(sample_dirs):
    out = sample_dirs[0]
    result = subprocess.run(
        [sys.executable, "-I", "-c", RELOAD, str(out)],
        cwd=ROOT,
        env=child_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "reloaded 72" in result.stdout
