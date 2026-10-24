"""One local SQLite money authority, with rebuildable event projections.

No transport, pricing lookup, credential access or automatic retry is provided.
Sample records describe simulated accounting, never real provider billing proof.
This source has not been executed under the current Dirty Mode grant.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import re
import sqlite3
from typing import Iterator


class LedgerError(ValueError):
    """Safe machine code for invalid input, state or conflicting replay."""


# Integer arithmetic is exact and independent of the ambient Decimal context.
_SCALE = 10**12
_MONEY = re.compile(r"(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,12})?\Z")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}\Z")
_USAGE = frozenset({"input_tokens", "output_tokens", "reasoning_tokens",
                    "cache_read_tokens", "cache_write_tokens"})


def _units(value: str) -> int:
    """Decode trusted canonical amounts, including unbounded aggregate totals.

    All external amounts go through _amount first. Aggregate sums must not be
    subjected to the per-input limit: observed liabilities cannot be discarded
    merely because their sum exceeds that limit.
    """
    whole, _, fraction = value.partition(".")
    return int(whole) * _SCALE + int(fraction.ljust(12, "0"))


def _money(value: int) -> str:
    whole, fraction = divmod(value, _SCALE)
    return str(whole) if not fraction else f"{whole}.{fraction:012d}".rstrip("0")


def _amount(value: str) -> str:
    if type(value) is not str or not _MONEY.fullmatch(value):
        raise LedgerError("invalid_money")
    return _money(_units(value))


def _identifier(value: str) -> str:
    if type(value) is not str or not _ID.fullmatch(value):
        raise LedgerError("invalid_identifier")
    return value


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


class Ledger:
    """Single campaign per file; caller must never reset authority via a new file.

    Each public mutation is one durable transaction. begin_attempt is deliberately
    non-replayable: an existing start is an ambiguous dispatch, not permission to
    send again. Only a never-started reservation can attest non-dispatch.
    """

    def __init__(self, db_path: str | Path, *, campaign_id: str, cap_usd: str):
        self.campaign_id = _identifier(campaign_id)
        cap = _amount(cap_usd)
        self._db = sqlite3.connect(str(db_path), isolation_level=None, timeout=5)
        try:
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.execute("PRAGMA synchronous=FULL")
            with self._transaction():
                self._db.execute("CREATE TABLE IF NOT EXISTS campaign (singleton INTEGER PRIMARY KEY CHECK(singleton=1), payload TEXT NOT NULL)")
                self._db.execute("CREATE TABLE IF NOT EXISTS records (kind TEXT NOT NULL, entity_id TEXT NOT NULL, payload TEXT NOT NULL, request TEXT NOT NULL, PRIMARY KEY(kind,entity_id))")
                self._db.execute("CREATE TABLE IF NOT EXISTS events (sequence INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, entity_id TEXT NOT NULL, payload TEXT NOT NULL)")
                existing = self._db.execute("SELECT payload FROM campaign WHERE singleton=1").fetchone()
                if existing is None:
                    self._db.execute("INSERT INTO campaign VALUES (1,?)", (_json({
                        "campaign_id": campaign_id, "cap_usd": cap, "mode": None,
                        "halted": False, "halt_reason": None}),))
                    self._event("campaign_created", campaign_id, self._campaign())
                elif (json.loads(existing[0])["campaign_id"] != campaign_id
                      or json.loads(existing[0])["cap_usd"] != cap):
                    raise LedgerError("campaign_authority_conflict")
        except BaseException:
            self._db.close()
            raise

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise

    def _campaign(self) -> dict:
        return json.loads(self._db.execute("SELECT payload FROM campaign WHERE singleton=1").fetchone()[0])

    def _save_campaign(self, row: dict) -> None:
        self._db.execute("UPDATE campaign SET payload=? WHERE singleton=1", (_json(row),))

    def _mode(self, mode: str) -> None:
        if mode not in ("sample", "live"):
            raise LedgerError("invalid_mode")
        row = self._campaign()
        if row["mode"] is not None and row["mode"] != mode:
            raise LedgerError("mixed_mode")
        if row["mode"] is None:
            row["mode"] = mode
            self._save_campaign(row)
            self._event("mode_bound", self.campaign_id, row)

    def _event(self, kind: str, entity_id: str, payload: dict) -> int:
        cursor = self._db.execute("INSERT INTO events(kind,entity_id,payload) VALUES (?,?,?)",
                                  (kind, entity_id, _json(payload)))
        return cursor.lastrowid

    def _get(self, kind: str, entity_id: str) -> tuple[dict, dict] | None:
        row = self._db.execute("SELECT payload,request FROM records WHERE kind=? AND entity_id=?",
                               (kind, entity_id)).fetchone()
        return None if row is None else (json.loads(row[0]), json.loads(row[1]))

    def _rows(self, kind: str) -> list[dict]:
        return [json.loads(row[0]) for row in self._db.execute(
            "SELECT payload FROM records WHERE kind=? ORDER BY entity_id", (kind,))]

    def _save(self, kind: str, entity_id: str, row: dict, request: dict) -> None:
        self._db.execute("INSERT INTO records VALUES (?,?,?,?) ON CONFLICT(kind,entity_id) DO UPDATE SET payload=excluded.payload, request=excluded.request",
                         (kind, entity_id, _json(row), _json(request)))

    @staticmethod
    def _replay(existing: tuple[dict, dict] | None, request: dict) -> dict | None:
        if existing is None:
            return None
        if existing[1] != request:
            raise LedgerError("conflicting_replay")
        return existing[0]

    def _halt(self, reason: str) -> None:
        row = self._campaign()
        if not row["halted"]:
            row.update(halted=True, halt_reason=reason)
            self._save_campaign(row)
            self._event("halted", self.campaign_id, row)

    def _admit(self, additional: int = 0) -> None:
        view = self._snapshot()
        if view["halted"]:
            raise LedgerError("campaign_halted")
        if view["committed_upper_usd"] is None or additional > _units(view["available_usd"]):
            raise LedgerError("insufficient_headroom")

    def fund(self, funding_id: str, amount_usd: str) -> dict:
        funding_id = _identifier(funding_id)
        row = {"funding_id": funding_id, "campaign_id": self.campaign_id,
               "amount_usd": _amount(amount_usd)}
        with self._transaction():
            prior = self._replay(self._get("funding", funding_id), row)
            if prior is not None:
                return prior
            total = sum(_units(r["amount_usd"]) for r in self._rows("funding"))
            if total + _units(row["amount_usd"]) > _units(self._campaign()["cap_usd"]):
                raise LedgerError("funding_exceeds_cap")
            self._save("funding", funding_id, row, row)
            self._event("funded", funding_id, row)
            return row.copy()

    def reserve(self, attempt_id: str, *, run_id: str, stage: str,
                mode: str, reservation_usd: str, requested_model: str,
                price_policy_id: str, retry_of: str | None = None) -> dict:
        attempt_id, run_id = _identifier(attempt_id), _identifier(run_id)
        if stage not in ("draft", "revise"):
            raise LedgerError("invalid_stage")
        request = {"attempt_id": attempt_id, "run_id": run_id, "stage": stage,
                   "mode": mode, "reservation_usd": _amount(reservation_usd),
                   "requested_model": _identifier(requested_model),
                   "price_policy_id": _identifier(price_policy_id),
                   "retry_of": None if retry_of is None else _identifier(retry_of)}
        with self._transaction():
            self._mode(mode)
            prior = self._replay(self._get("attempt", attempt_id), request)
            if prior is not None:
                return prior
            self._admit(_units(request["reservation_usd"]))
            peers = [r for r in self._rows("attempt") if r["run_id"] == run_id and r["stage"] == stage]
            if retry_of is None and peers:
                raise LedgerError("duplicate_logical_call")
            if retry_of is not None:
                parent = self._get("attempt", retry_of)
                if (parent is None or parent[0]["run_id"] != run_id
                    or parent[0]["stage"] != stage or parent[0]["mode"] != mode
                    or parent[0]["retry_of"] is not None
                    or parent[0]["state"] != "settled"
                    or parent[0]["dispatch_state"] != "not_dispatched"
                    or parent[0]["usage_state"] != "confirmed_zero"
                    or any(r["retry_of"] == retry_of for r in self._rows("attempt"))):
                    raise LedgerError("retry_not_proven_undispatched")
            row = dict(request, campaign_id=self.campaign_id, state="reserved",
                       known_cost_usd=None, lower_bound_usd="0",
                       upper_bound_usd=request["reservation_usd"], usage_state="pending",
                       returned_model=None, dispatch_state="not_started", usage={},
                       reserve_sequence=None, begin_sequence=None, settle_sequence=None)
            row["reserve_sequence"] = self._event("reserved", attempt_id, row)
            self._save("attempt", attempt_id, row, request)
            return row.copy()

    def begin_attempt(self, attempt_id: str) -> dict:
        attempt_id = _identifier(attempt_id)
        with self._transaction():
            existing = self._get("attempt", attempt_id)
            if existing is None or existing[0]["state"] != "reserved":
                raise LedgerError("attempt_not_fresh")
            self._admit()
            row, request = existing
            row.update(state="started", dispatch_state="ambiguous")
            row["begin_sequence"] = self._event("started", attempt_id, row)
            self._save("attempt", attempt_id, row, request)
            return row.copy()

    @staticmethod
    def _cost(known_cost_usd: str | None, usage_state: str,
              lower_bound_usd: str, upper_bound_usd: str | None) -> dict:
        lower = _amount(lower_bound_usd)
        upper = None if upper_bound_usd is None else _amount(upper_bound_usd)
        known = None if known_cost_usd is None else _amount(known_cost_usd)
        if usage_state in ("priced", "confirmed_zero"):
            if known is None or (usage_state == "confirmed_zero" and known != "0"):
                raise LedgerError("invalid_known_cost")
            if _units(lower) > _units(known) or (upper is not None and _units(known) > _units(upper)):
                raise LedgerError("inconsistent_cost_bounds")
            lower = upper = known
        elif usage_state in ("unknown", "unpriced"):
            if known is not None:
                raise LedgerError("partial_unknown_not_supported")
            if upper is not None and _units(lower) > _units(upper):
                raise LedgerError("inconsistent_cost_bounds")
        else:
            raise LedgerError("invalid_usage_state")
        return {"known_cost_usd": known, "usage_state": usage_state,
                "lower_bound_usd": lower, "upper_bound_usd": upper}

    def settle(self, attempt_id: str, *, known_cost_usd: str | None,
               usage_state: str, returned_model: str | None = None,
               lower_bound_usd: str = "0", upper_bound_usd: str | None = None,
               usage: dict | None = None, dispatch_state: str = "dispatched") -> dict:
        attempt_id = _identifier(attempt_id)
        counts = {} if usage is None else usage
        if (type(counts) is not dict or set(counts) - _USAGE
            or any(type(v) is not int or not 0 <= v <= 2**63-1 for v in counts.values())):
            raise LedgerError("invalid_usage")
        if dispatch_state not in ("dispatched", "unknown", "not_dispatched"):
            raise LedgerError("invalid_dispatch_state")
        request = dict(self._cost(known_cost_usd, usage_state, lower_bound_usd, upper_bound_usd),
                       returned_model=None if returned_model is None else _identifier(returned_model),
                       usage=dict(counts), dispatch_state=dispatch_state)
        with self._transaction():
            existing = self._get("attempt", attempt_id)
            if existing is None:
                raise LedgerError("unknown_attempt")
            row, reservation_request = existing
            if row["state"] in ("settled", "unresolved"):
                if row["settlement_request"] != request:
                    raise LedgerError("conflicting_settlement")
                return row
            if dispatch_state == "not_dispatched":
                if (row["state"] != "reserved" or usage_state != "confirmed_zero"
                    or request["known_cost_usd"] != "0" or counts or returned_model is not None):
                    raise LedgerError("nondispatch_not_proven")
            elif row["state"] != "started":
                raise LedgerError("attempt_not_started")
            row.update(request)
            row["state"] = "settled" if request["known_cost_usd"] is not None else "unresolved"
            row["settlement_request"] = request
            row["settle_sequence"] = self._event("settled", attempt_id, row)
            self._save("attempt", attempt_id, row, reservation_request)
            charge = request["known_cost_usd"]
            if charge is not None and _units(charge) > _units(row["reservation_usd"]):
                self._halt("bound_breach")
            self._check_observed_totals()
            return json.loads(_json(row))

    def record_non_model(self, cost_id: str, *, mode: str,
                         known_cost_usd: str | None, usage_state: str,
                         run_id: str | None = None, lower_bound_usd: str = "0",
                         upper_bound_usd: str | None = None,
                         description_code: str = "other") -> dict:
        cost_id = _identifier(cost_id)
        row = dict(self._cost(known_cost_usd, usage_state, lower_bound_usd, upper_bound_usd),
                   cost_id=cost_id, campaign_id=self.campaign_id, mode=mode,
                   run_id=None if run_id is None else _identifier(run_id),
                   description_code=_identifier(description_code))
        with self._transaction():
            self._mode(mode)
            prior = self._replay(self._get("non_model", cost_id), row)
            if prior is not None:
                return prior
            self._save("non_model", cost_id, row, row)
            self._event("non_model_recorded", cost_id, row)
            self._check_observed_totals()
            return row.copy()

    def _check_observed_totals(self) -> None:
        view = self._snapshot()
        if view["committed_upper_usd"] is None:
            self._halt("unbounded_liability")
        elif _units(view["committed_upper_usd"]) > min(_units(view["cap_usd"]), _units(view["funded_usd"])):
            self._halt("cap_breach")

    def _snapshot(self) -> dict:
        campaign = self._campaign()
        attempts, non_model = self._rows("attempt"), self._rows("non_model")
        known = future = active = unresolved = 0
        unbounded = False
        for row in attempts:
            if row["state"] == "reserved":
                future += _units(row["reservation_usd"])
            elif row["state"] == "started":
                active += _units(row["reservation_usd"])
            elif row["known_cost_usd"] is not None:
                known += _units(row["known_cost_usd"])
            else:
                upper = row["upper_bound_usd"]
                unbounded |= upper is None
                unresolved += max(_units(row["reservation_usd"]),
                                  _units(row["lower_bound_usd"] if upper is None else upper))
        for row in non_model:
            if row["known_cost_usd"] is not None:
                known += _units(row["known_cost_usd"])
            else:
                upper = row["upper_bound_usd"]
                unbounded |= upper is None
                unresolved += _units(row["lower_bound_usd"] if upper is None else upper)
        funded = sum(_units(r["amount_usd"]) for r in self._rows("funding"))
        committed = known + future + active + unresolved
        available = max(0, min(_units(campaign["cap_usd"]), funded) - committed)
        return dict(campaign, funded_usd=_money(funded), known_spend_usd=_money(known),
                    future_holds_usd=_money(future), active_holds_usd=_money(active),
                    unresolved_liability_usd=_money(unresolved),
                    committed_upper_usd=None if unbounded else _money(committed),
                    available_usd="0" if unbounded or campaign["halted"] else _money(available),
                    attempts=attempts, non_model_costs=non_model)

    def snapshot(self) -> dict:
        with self._transaction():
            return self._snapshot()

    def export_jsonl(self, output_path: str | Path) -> None:
        """Exclusive new output only; never overwrite the authority or old evidence.

        Caller must assign a safe output location. Existing paths (including the
        database and links) fail exclusive creation; no directories are created.
        """
        with self._transaction():
            rows = list(self._db.execute("SELECT sequence,kind,entity_id,payload FROM events ORDER BY sequence"))
        with Path(output_path).open("x", encoding="utf-8", newline="\n") as stream:
            for sequence, kind, entity_id, payload in rows:
                stream.write(_json({"record_type": kind, "event_sequence": sequence,
                                    "entity_id": entity_id, "payload": json.loads(payload)}) + "\n")

    def close(self) -> None:
        self._db.close()
