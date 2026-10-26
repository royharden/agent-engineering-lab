"""Public synthetic membership, counterbalance and closed live gate probes."""

import copy
from collections import Counter

import pytest

from m9.adapters.provider import ProviderUnavailable, RefusingProvider
from m9.contracts import STRATA, BoundaryError
from m9.study import seal_sample, validate_live_preflight


def public_tasks():
    return [{"task_id": f"dev-{index}-{n}", "stratum": stratum,
             "instructions": "Preserve the object", "input": {"value": n},
             "public_constraints": {"type": "object"}}
            for index, stratum in enumerate(STRATA) for n in range(2)]


def test_seal_binds_full_schedule_and_balances_inside_each_stratum():
    tasks = public_tasks()
    seal, rows = seal_sample({"schedule_seed": 17}, tasks)
    assert (seal, rows) == seal_sample({"schedule_seed": 17}, tasks[::-1])
    assert seal["core"]["live_eligible"] is False
    assert len(rows) == len({row["run_id"] for row in rows}) == 36
    assert {row["order"] for row in rows} == set(range(36))
    expected = {(task["task_id"], arm, repeat) for task in tasks
                for arm in ("B0", "B1") for repeat in range(3)}
    assert {(row["task_id"], row["condition"], row["repeat"]) for row in rows} == expected
    first = Counter((row["stratum"], row["condition"]) for row in rows[::2])
    assert first == Counter({(s, c): 3 for s in STRATA for c in ("B0", "B1")})
    for left, right in zip(rows[::2], rows[1::2]):
        assert (left["task_id"], left["repeat"]) == (right["task_id"], right["repeat"])
        assert left["condition"] != right["condition"]
    assert seal != seal_sample({"schedule_seed": 18}, tasks)[0]
    changed = copy.deepcopy(tasks)
    changed[0]["instructions"] += "."
    assert seal != seal_sample({"schedule_seed": 17}, changed)[0]


@pytest.mark.parametrize("protocol", [
    {"mode": "live"}, {"schedule_seed": True}, {"unexpected": 1},
    {"policy_hash": "not-a-hash"}, {"tokenizer_identity": "unverified-live-tokenizer"},
])
def test_seal_refuses_unapproved_protocol_fields(protocol):
    with pytest.raises(BoundaryError):
        seal_sample(protocol, public_tasks())


def test_membership_is_exact_not_merely_36_self_consistent_rows():
    tasks = public_tasks()
    with pytest.raises(BoundaryError):
        seal_sample({}, tasks[:-1])
    with pytest.raises(BoundaryError):
        seal_sample({}, [tasks[0], *tasks[1:5], tasks[0]])
    tasks[0]["stratum"] = STRATA[1]
    with pytest.raises(BoundaryError):
        seal_sample({}, tasks)


def test_forged_live_evidence_is_inert_and_always_refused():
    class Trap:
        def __getattribute__(self, name):
            raise AssertionError("refusal boundary must not inspect user evidence")

    result = validate_live_preflight(Trap())
    assert result["eligible"] is False
    assert result["dispatch_allowed"] is False
    with pytest.raises(ProviderUnavailable, match="live_disabled_source_only"):
        RefusingProvider().generate(Trap())
