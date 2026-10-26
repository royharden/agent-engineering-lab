"""Independent dev answer/mutation checks; never loads packaged private fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from evals.public_dev import cases
from m9.contracts import SAMPLE_LABEL, artifact_hash
from m9.validator import validate_public
from scorer import score_artifact

ROOT = Path(__file__).resolve().parents[1]


class PublicDevEval(unittest.TestCase):
    def test_early_scorer_failure_binds_only_valid_artifact_envelopes(self):
        public, expected = next(cases(ROOT))
        raw = json.dumps(expected)
        valid = dict(run_id="dev-bind", mode="sample", state="completed", final_text=raw)
        for text in (raw, "", None):
            with self.subTest(text=text):
                verdict = score_artifact(public, {}, dict(valid, final_text=text))
                self.assertEqual((verdict["status"], verdict["scorer_hash"]), ("unscorable", "unavailable"))
                self.assertEqual(verdict["artifact_hash"], artifact_hash(text))
        for change in (dict(run_id="../bad"), dict(mode="live"), dict(final_text=42)):
            verdict = score_artifact(public, {}, dict(valid, **change))
            self.assertEqual(verdict["status"], "unscorable")
            self.assertEqual(verdict["artifact_hash"], artifact_hash(None))
        wrong = score_artifact(public, {}, dict(valid, artifact_hash="0"*64))
        self.assertEqual(wrong["status"], "unscorable")
        self.assertTrue(any(row["code"] == "artifact_hash_mismatch" for row in wrong["diagnostics"]))

    def test_twelve_hand_worked_answers_and_preservation_mutants(self):
        for public, expected in cases(ROOT):
            with self.subTest(task=public["task_id"]):
                # This new dev-only annotation is derived from the public instruction.
                oracle = dict(task_id=public["task_id"], stratum=public["stratum"],
                    mode="sample", expected=expected,
                    assertions=[dict(assertion_id="root", path="", kind="value",
                                     validator_catchable=False)],
                    provenance=dict(source="authored_synthetic", split="dev",
                        author_app_callsign="0038_Codex_gpt-61-sol_RV2",
                        independent_review="pending", custody="not_held_out", label=SAMPLE_LABEL))
                def score(value):
                    return score_artifact(public, oracle, dict(run_id="dev-probe", mode="sample",
                        state="completed", final_text=json.dumps(value)))
                self.assertEqual(validate_public(json.dumps(expected), public["public_constraints"]), [])
                self.assertEqual(score(expected)["status"], "pass")
                self.assertEqual(score(public["input"])["status"], "fail")
                mutant = deepcopy(expected)
                mutant["audit"]["stamp"] = "corrupted"
                self.assertEqual(validate_public(json.dumps(mutant), public["public_constraints"]), [])
                self.assertEqual(score(mutant)["status"], "fail")
                mutant = deepcopy(expected)
                mutant["audit"]["marker"] = True
                self.assertEqual(score(mutant)["status"], "fail")
                reversed_keys = dict(reversed(list(expected.items())))
                self.assertEqual(score(reversed_keys)["status"], "pass")


if __name__ == "__main__":
    unittest.main()
