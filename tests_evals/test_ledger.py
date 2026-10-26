"""Durable SQLite accounting cases, preserving all generated stores."""
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from m9.ledger import Ledger, LedgerError


class LedgerEval(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="m9-rv2-ledger-"))
        self.path = self.root / "m9-test.sqlite"
        self.db = Ledger(self.path, campaign_id="m9-dev", cap_usd="10")
        self.db.fund("m9-fund", "10")

    def tearDown(self):
        self.db.close()

    def reserve(self, identity="m9-a", **kw):
        args = dict(run_id=identity, stage="draft", mode="sample", reservation_usd="3",
                    requested_model="mock-v1", price_policy_id="m9-zero")
        args.update(kw)
        return self.db.reserve(identity, **args)

    def test_crash_restart_retains_hold_and_refuses_redispatch(self):
        self.reserve()
        self.db.begin_attempt("m9-a")
        self.db.close()
        self.db = Ledger(self.path, campaign_id="m9-dev", cap_usd="10")
        snap = self.db.snapshot()
        self.assertEqual((snap["active_holds_usd"], snap["available_usd"]), ("3", "7"))
        with self.assertRaisesRegex(LedgerError, "attempt_not_fresh"):
            self.db.begin_attempt("m9-a")
        with self.assertRaisesRegex(LedgerError, "retry_not_proven_undispatched"):
            self.reserve("m9-retry", run_id="m9-a", retry_of="m9-a")
        with self.assertRaisesRegex(LedgerError, "campaign_authority_conflict"):
            Ledger(self.path, campaign_id="m9-reset", cap_usd="10")

    def test_conservation_and_idempotent_settlement(self):
        self.reserve()
        self.reserve("m9-b", reservation_usd="2")
        self.db.begin_attempt("m9-a")
        args = dict(known_cost_usd="1", usage_state="priced", returned_model="mock-v1")
        self.db.settle("m9-a", **args)
        before = self.db.snapshot()
        self.db.settle("m9-a", **args)
        self.assertEqual(before, self.db.snapshot())
        self.assertEqual(before["known_spend_usd"], "1")
        self.assertEqual(before["future_holds_usd"], "2")
        self.assertEqual(before["active_holds_usd"], "0")
        self.assertEqual(before["committed_upper_usd"], "3")
        self.assertEqual(before["available_usd"], "7")
        with self.assertRaisesRegex(LedgerError, "conflicting_settlement"):
            self.db.settle("m9-a", **dict(args, known_cost_usd="2"))

    def test_cap_bound_breach_and_uncapped_observation(self):
        self.reserve(reservation_usd="10")
        with self.assertRaisesRegex(LedgerError, "insufficient_headroom"):
            self.reserve("m9-b", reservation_usd="0.000000000001")
        self.db.begin_attempt("m9-a")
        self.db.settle("m9-a", known_cost_usd="12", usage_state="priced")
        snap = self.db.snapshot()
        self.assertEqual((snap["known_spend_usd"], snap["halted"], snap["available_usd"]), ("12", True, "0"))
        with self.assertRaisesRegex(LedgerError, "campaign_halted"):
            self.reserve("m9-b", reservation_usd="0")

    def test_unknown_is_liability_not_zero_and_events_do_not_overwrite(self):
        self.reserve()
        self.db.begin_attempt("m9-a")
        self.db.settle("m9-a", known_cost_usd=None, usage_state="unknown", upper_bound_usd="2")
        snap = self.db.snapshot()
        self.assertEqual((snap["known_spend_usd"], snap["unresolved_liability_usd"]), ("0", "3"))
        path = self.root / "m9-events.jsonl"
        self.db.export_jsonl(path)
        before = path.read_bytes()
        with self.assertRaises(FileExistsError):
            self.db.export_jsonl(path)
        self.assertEqual(before, path.read_bytes())

    def test_unbounded_liability_halts(self):
        self.reserve()
        self.db.begin_attempt("m9-a")
        self.db.settle("m9-a", known_cost_usd=None, usage_state="unknown")
        snap = self.db.snapshot()
        self.assertIsNone(snap["committed_upper_usd"])
        self.assertTrue(snap["halted"])

    def test_aggregate_larger_than_input_limit_is_retained(self):
        for name in ("m9-x", "m9-y"):
            self.db.record_non_model(name, mode="sample", known_cost_usd="999999999999999999", usage_state="priced")
        self.assertEqual(Decimal(self.db.snapshot()["known_spend_usd"]), Decimal("1999999999999999998"))
