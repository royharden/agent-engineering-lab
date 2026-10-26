"""Spy on transport and ledger order without sharing oracle semantics."""

import copy
import json

import pytest

from m9.adapters.mock import MockAdapter
from m9.contracts import BoundaryError
from m9.runner import run_sample


TASK = {"task_id": "dev-spy", "stratum": "nested_updates", "input": {"x": 1},
        "instructions": "Return x=2, preserving all unrelated fields.",
        "public_constraints": {"type": "object", "properties": {"x": {"type": "integer"}},
                               "required": ["x"], "additionalProperties": False}}


class SpyLedger:
    def __init__(self):
        self.events = []
        self.attempts = []

    def reserve(self, attempt_id, **kwargs):
        self.events.append(("reserve", attempt_id))
        self.attempts.append({"attempt_id": attempt_id, **kwargs})

    def begin_attempt(self, attempt_id):
        self.events.append(("begin", attempt_id))

    def settle(self, attempt_id, **kwargs):
        self.events.append(("settle", attempt_id))

    def snapshot(self):
        return {"mode": "sample", "attempts": copy.deepcopy(self.attempts)}


class SpyAdapter:
    def __init__(self, ledger, draft='{"x":"wrong"}', final='{"x":2}', failure=None):
        self.ledger = ledger
        self.requests = []
        self.draft, self.final, self.failure = draft, final, failure

    def generate(self, request):
        attempt = request["run_id"] + "-" + request["stage"]
        assert self.ledger.events[-1] == ("begin", attempt)
        self.ledger.events.append(("dispatch", attempt))
        self.requests.append(copy.deepcopy(request))
        if self.failure == "exception":
            raise RuntimeError("RAW-PROVIDER-SECRET-MUST-NOT-LEAK")
        return {"text": self.draft if request["stage"] == "draft" else self.final,
                "requested_model": "mock-v1",
                "returned_model": "different-model" if self.failure == "drift" else "mock-v1"}


def test_independent_two_call_policies_and_feedback_isolation():
    ledger = SpyLedger()
    adapter = SpyAdapter(ledger)
    result = run_sample([TASK], ledger, adapter)
    assert len(result["runs"]) == 6
    assert len(adapter.requests) == 12
    rows = {row["run_id"]: row for row in result["runs"]}
    drafts = []
    for request in adapter.requests:
        payload = json.loads(request["messages"][1]["content"])
        assert set(payload["public_task"]) == set(TASK)
        if request["stage"] == "draft":
            assert set(payload) == {"public_task"}
            drafts.append(request["messages"])
        else:
            assert payload["draft"] == '{"x":"wrong"}'
            feedback = payload["validation_feedback"]
            if rows[request["run_id"]]["condition"] == "B0":
                assert feedback == "withheld"
            else:
                assert "type_mismatch" in feedback
                assert "wrong" not in feedback
    assert all(messages == drafts[0] for messages in drafts)
    assert all(row["state"] == "completed" for row in result["runs"])
    assert all(a["final_text"] == '{"x":2}' for a in result["artifacts"])
    assert [kind for kind, _ in ledger.events] == ["reserve", "begin", "dispatch", "settle"] * 12


@pytest.mark.parametrize("draft,code", [("", "provider_failure"), ("x" * 4097, "oversize_output"),
                                       ("x" * 2001, "truncated_output")])
def test_unusable_draft_has_no_revision(draft, code):
    ledger = SpyLedger()
    adapter = SpyAdapter(ledger, draft=draft)
    result = run_sample([TASK], ledger, adapter)
    assert len(adapter.requests) == 6
    assert all(r["stage"] == "draft" for r in adapter.requests)
    assert all(a["termination_code"] == code for a in result["artifacts"])
    assert all(a["final_text"] is None for a in result["artifacts"])


def test_malformed_bounded_draft_can_be_repaired():
    ledger = SpyLedger()
    result = run_sample([TASK], ledger, SpyAdapter(ledger, draft="{"))
    assert all(row["state"] == "completed" for row in result["runs"])


@pytest.mark.parametrize("failure,state", [("exception", "model_failed"), ("drift", "integrity_invalid")])
def test_ambiguous_dispatch_or_model_drift_stops_without_retry(failure, state):
    ledger = SpyLedger()
    adapter = SpyAdapter(ledger, failure=failure)
    result = run_sample([TASK], ledger, adapter)
    assert len(adapter.requests) == 1
    assert len(result["runs"]) == 6
    assert result["runs"][0]["state"] == state
    assert all(row["state"] == "not_executed" for row in result["runs"][1:])
    assert "RAW-PROVIDER" not in json.dumps(result)
    assert not any(kind == "settle" for kind, _ in ledger.events)


def test_revision_envelope_budget_refuses_before_reservation():
    def counter(text):
        return 4001 if '"stage":"revise"' in text else len(text)

    ledger = SpyLedger()
    adapter = SpyAdapter(ledger)
    result = run_sample([TASK], ledger, adapter, tokenizer=counter)
    assert len(adapter.requests) == 6
    assert all(r["stage"] == "draft" for r in adapter.requests)
    assert all(a["termination_code"] == "input_budget_exceeded" for a in result["artifacts"])
    assert len(ledger.attempts) == 6


def test_invalid_membership_schema_and_reused_ledger_never_dispatch():
    ledger = SpyLedger()
    adapter = SpyAdapter(ledger)
    with pytest.raises(BoundaryError):
        run_sample([TASK, TASK], ledger, adapter)
    with pytest.raises(BoundaryError):
        run_sample([{**TASK, "public_constraints": {"pattern": "unsupported"}}], ledger, adapter)
    ledger.attempts.append({"attempt_id": "old"})
    with pytest.raises(BoundaryError):
        run_sample([TASK], ledger, adapter)
    assert not adapter.requests


def test_valid_draft_still_receives_one_revision():
    ledger = SpyLedger()
    adapter = SpyAdapter(ledger, draft='{"x":2}')
    run_sample([TASK], ledger, adapter)
    assert len(adapter.requests) == 12


def test_mock_refuses_live_without_looking_up_any_provider():
    with pytest.raises(BoundaryError, match="mock_only"):
        MockAdapter().generate({"mode": "live", "requested_model": "mock-v1"})
