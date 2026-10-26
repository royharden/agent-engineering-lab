"""Hand-computable vectors catch unpaired/repeat-level bootstrap and bad ratios."""
from copy import deepcopy
from decimal import Decimal
import math
import unittest
from m9.analysis import analyze, AnalysisError
from m9.contracts import STRATA, artifact_hash


def vector(zero=False):
    schedule, runs, verdicts, attempts = [], [], [], []
    for s, stratum in enumerate(STRATA):
        for t in range(2):
            task = f"t{s}{t}"
            for arm in ("B0", "B1"):
                for repeat in range(3):
                    rid = f"r{s}{t}{arm}{repeat}"
                    # Both arms share a task effect; B1 uniformly gains 1/3.
                    passed = False if zero else repeat < (t + (arm == "B1"))
                    row = dict(run_id=rid, study_id="dev-study", task_id=task,
                        stratum=stratum, condition=arm, repeat=repeat,
                        order=len(schedule), mode="sample", state="completed")
                    schedule.append(deepcopy(row))
                    runs.append(dict(row, final_artifact_hash=artifact_hash("{}")))
                    verdicts.append(dict(run_id=rid, mode="sample", artifact_hash=artifact_hash("{}"),
                        scorer_hash="a" * 64, status="pass" if passed else "fail",
                        primary_code=None if passed else "oracle_failed", diagnostics=[]))
                    for stage in ("draft", "revise"):
                        attempts.append(dict(attempt_id=f"{rid}-{stage}", run_id=rid,
                            campaign_id="m9-vector", stage=stage, mode="sample", state="settled",
                            usage_state="priced", known_cost_usd="1", lower_bound_usd="1",
                            upper_bound_usd="1", reservation_usd="1", requested_model="mock-v1",
                            returned_model="mock-v1", dispatch_state="dispatched", retry_of=None))
    return schedule, runs, verdicts, attempts


class AnalysisEval(unittest.TestCase):
    def test_paired_whole_task_draws_and_reference_quantiles(self):
        result = analyze(*vector(), mode="sample", seed=1729)
        self.assertEqual(result["inference_state"], "illustrative_sample")
        self.assertAlmostEqual(result["success_summary"]["B0"], 1/6)
        self.assertAlmostEqual(result["success_summary"]["B1"], 1/2)
        self.assertAlmostEqual(result["success_summary"]["difference"], 1/3)
        draws = result["bootstrap"]["draw_indices"]
        self.assertEqual(len(draws), 10000)
        # Exactly two TASK indices per stratum, used for both arms and all repeats.
        for draw in draws:
            self.assertEqual(len(draw), 6)
            self.assertTrue(all(2*s <= draw[2*s+i] < 2*s+2 for s in range(3) for i in range(2)))
        # Compute the reference directly from the known fractions, not production helpers.
        b0 = sorted(sum((index % 2)/3 for index in draw)/6 for draw in draws)
        interval = result["bootstrap"]["intervals"]["success"]["B0"]
        self.assertAlmostEqual(interval["lower"], b0[math.ceil(.025*10000)-1])
        self.assertAlmostEqual(interval["upper"], b0[math.ceil(.975*10000)-1])
        difference = result["bootstrap"]["intervals"]["success"]["difference"]
        self.assertAlmostEqual(difference["minimum"], 1/3)
        self.assertAlmostEqual(difference["maximum"], 1/3)
        self.assertEqual(result["cost_summary"]["B0"]["cost_per_pass"]["value"], "12")
        self.assertEqual(result["cost_summary"]["B1"]["cost_per_pass"]["value"], "4")

    def test_common_cost_allocated_once_and_zero_pass_infinity(self):
        common = [dict(cost_id="m9-common", campaign_id="m9-vector", run_id=None,
                      mode="sample", known_cost_usd="6", lower_bound_usd="6",
                      upper_bound_usd="6", usage_state="priced")]
        result = analyze(*vector(), mode="sample", seed=1, common_costs=common)
        self.assertEqual(Decimal(result["cost_summary"]["B0"]["known_charges_usd"]), Decimal(39))
        self.assertEqual(Decimal(result["cost_summary"]["B0"]["cost_per_pass"]["value"]), Decimal(13))
        result = analyze(*vector(zero=True), mode="sample", seed=1)
        for arm in ("B0", "B1"):
            ratio = result["cost_summary"][arm]["cost_per_pass"]
            self.assertEqual((ratio["value"], ratio["denominator"], ratio["estimate_state"]),
                             (None, 0, "undefined_zero_pass"))
            self.assertEqual(result["bootstrap"]["intervals"]["cost_per_pass"][arm]["upper"],
                             {"kind": "positive_infinity"})

    def test_missing_row_suppresses_without_dropping_schedule(self):
        schedule, runs, verdicts, attempts = vector()
        runs.pop()
        result = analyze(schedule, runs, verdicts, attempts, mode="sample", seed=1)
        self.assertEqual(result["inference_state"], "suppressed")
        self.assertEqual(len(result["schedule_rows"]), 36)
        self.assertIsNone(result["success_summary"]["difference"])
        self.assertEqual(result["bootstrap"]["retained_draws"], 0)

    def test_mixed_mode_rejected_and_unknown_money_not_zero(self):
        args = vector()
        args[3][0]["mode"] = "live"
        with self.assertRaisesRegex(AnalysisError, "mode_mismatch"):
            analyze(*args, mode="sample", seed=1)
        args = vector()
        args[3][0].update(state="unresolved", usage_state="unknown", known_cost_usd=None,
                          lower_bound_usd="0", upper_bound_usd="1")
        result = analyze(*args, mode="sample", seed=1)
        self.assertEqual(result["cost_summary"]["B0"]["cost_per_pass"]["estimate_state"], "unknown")
        self.assertEqual(result["bootstrap"]["intervals"]["cost_interval_state"], "suppressed_unknown_money")

    def test_hash_mismatch_cannot_be_scored_as_pass(self):
        args = vector()
        args[2][0]["artifact_hash"] = "f"*64
        result = analyze(*args, mode="sample", seed=1)
        self.assertIn("artifact_hash_mismatch", result["inference_reasons"])
        self.assertEqual(result["inference_state"], "suppressed")

    def test_unavailable_unscorable_retains_rows_and_suppresses_inference(self):
        args = vector()
        args[2][0].update(status="unscorable", primary_code=None, scorer_hash="unavailable")
        result = analyze(*args, mode="sample", seed=1)
        self.assertEqual(len(result["schedule_rows"]), 36)
        self.assertEqual(result["counts"]["B0"]["scored"], 17)
        self.assertEqual(result["bootstrap"]["retained_draws"], 0)
        self.assertEqual(result["inference_state"], "suppressed")
        self.assertIn("unscorable_row", result["inference_reasons"])

    def test_unavailable_cannot_certify_a_binary_verdict(self):
        for status in ("pass", "fail"):
            args = vector()
            args[2][0].update(status=status, scorer_hash="unavailable",
                              primary_code=None if status == "pass" else "oracle_failed")
            with self.assertRaises(AnalysisError):
                analyze(*args, mode="sample", seed=1)
        args = vector()
        args[2][0].update(status="unscorable", primary_code=None, scorer_hash="broken")
        with self.assertRaises(AnalysisError):
            analyze(*args, mode="sample", seed=1)
