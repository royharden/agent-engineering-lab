"""Keyless sample, SQLite persistence, sealed replay and diagnostic isolation."""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
import builtins
import io
import json
from pathlib import Path
import socket
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from m9.cli import main
from m9.contracts import content_hash
from m9.report import build_failure_clinic


class JourneyEval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="m9-rv2-journey-"))
        cls.a, cls.b = cls.root / "sample-a", cls.root / "sample-b"
        real_open = io.open
        def guarded_open(file, *args, **kwargs):
            path = str(file).lower().replace("\\", "/")
            if "/.env" in path or any(part in path for part in ("credentials", "id_rsa", "id_ed25519")):
                raise AssertionError("credential file access")
            return real_open(file, *args, **kwargs)
        with patch("socket.socket", side_effect=AssertionError("network access")), \
             patch("io.open", side_effect=guarded_open):
            for output in (cls.a, cls.b):
                with redirect_stdout(io.StringIO()):
                    if main(["demo", "--mode", "sample", "--out", str(output)]) != 0:
                        raise AssertionError("sample CLI failed")

    def load(self, name, directory=None):
        return json.loads(((directory or self.a) / name).read_text(encoding="utf-8"))

    def test_normalized_repeat_and_sqlite_integrity(self):
        self.assertEqual((self.a/"report/normalized-results.json").read_bytes(),
                         (self.b/"report/normalized-results.json").read_bytes())
        self.assertNotEqual(self.load("provenance.json")["campaign_id"],
                            self.load("provenance.json", self.b)["campaign_id"])
        with sqlite3.connect(self.a/"ledger.sqlite") as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertGreater(db.execute("SELECT count(*) FROM records").fetchone()[0], 36)
        result = self.load("report/results.json")
        self.assertEqual(len(result["schedule_rows"]), 36)
        self.assertEqual(len(result["attempts"]), 72)
        self.assertEqual(result["bootstrap"]["retained_draws"], 10000)

    def replay_args(self, out):
        study = self.load("run.json")["schedule"][0]["study_id"]
        argv = ["eval", "--study", study, "--out", str(out)]
        for flag, name in (("bundle", "run.json"), ("ledger", "ledger.json"),
                           ("verdicts", "verdicts.json"), ("seal", "sample-seal.json"),
                           ("tasks", "public-tasks.json"), ("draft-verdicts", "draft-verdicts.json"),
                           ("public-checks", "public-checks.json")):
            argv += ["--"+flag, str(self.a/name)]
        return argv

    def test_saved_evidence_replay_requires_no_oracle_files_or_network(self):
        real_open = io.open
        def public_only(file, *args, **kw):
            path = str(file).replace("\\", "/").lower()
            if path.endswith("private.json") or "/scorer/" in path:
                raise AssertionError("replay opened oracle")
            return real_open(file, *args, **kw)
        replay = self.root/"replayed"
        with patch("io.open", side_effect=public_only), patch("socket.socket", side_effect=AssertionError("network")), redirect_stdout(io.StringIO()):
            self.assertEqual(main(self.replay_args(replay)), 0)
        self.assertEqual((self.a/"report/results.json").read_bytes(), (replay/"results.json").read_bytes())
        self.assertEqual((self.a/"clinic/clinic.json").read_bytes(), (replay/"clinic/clinic.json").read_bytes())

    def test_clinic_is_diagnostic_and_rejects_scorer_drift(self):
        bundle, ledger = self.load("run.json"), self.load("ledger.json")
        analysis = self.load("report/results.json")
        before = content_hash(analysis)
        args = [self.load("public-tasks.json"), bundle["runs"], bundle["artifacts"],
                self.load("verdicts.json"), self.load("draft-verdicts.json"), ledger["attempts"],
                analysis, self.load("public-checks.json")]
        clinic = build_failure_clinic(*args, mode="sample")
        self.assertEqual(content_hash(analysis), before)
        self.assertIn("SAMPLE", clinic["label"])
        args[4][0]["scorer_hash"] = "f"*64
        with self.assertRaises(ValueError):
            build_failure_clinic(*args, mode="sample")

    def test_unavailable_scorer_is_real_unscorable_producer_output(self):
        from scorer import score_artifact
        from m9.analysis import analyze
        public = self.load("public-tasks.json")[0]
        bundle, ledger = self.load("run.json"), self.load("ledger.json")
        runs = deepcopy(bundle["runs"])
        target = next(row for row in runs if row["task_id"] == public["task_id"])
        artifact = next(row for row in bundle["artifacts"] if row["run_id"] == target["run_id"])
        # Deliberately invalid synthetic annotation triggers the producer's safe
        # unavailable identity, before _identity assigns a certified scorer hash.
        unscorable = score_artifact(public, {}, dict(artifact, state=target["state"]))
        self.assertEqual((unscorable["status"], unscorable["scorer_hash"]), ("unscorable", "unavailable"))
        finals = self.load("verdicts.json")
        finals = [unscorable if row["run_id"] == target["run_id"] else row for row in finals]
        analysis = analyze(bundle["schedule"], runs, finals, ledger["attempts"], mode="sample", seed=1729)
        self.assertEqual(len(analysis["schedule_rows"]), 36)
        self.assertEqual(analysis["bootstrap"]["retained_draws"], 0)
        self.assertEqual(analysis["inference_state"], "suppressed")
        clinic = build_failure_clinic(self.load("public-tasks.json"), runs, bundle["artifacts"],
            finals, self.load("draft-verdicts.json"), ledger["attempts"], analysis,
            self.load("public-checks.json"), mode="sample")
        self.assertIn("unscorable", json.dumps(clinic))

    def test_existing_output_preserved_and_live_refuses(self):
        before = (self.a/"run.json").read_bytes()
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main(["demo", "--out", str(self.a)]), 2)
            self.assertEqual(main(["run", "--study", "made-up", "--mode", "live"]), 2)
        self.assertEqual(before, (self.a/"run.json").read_bytes())
