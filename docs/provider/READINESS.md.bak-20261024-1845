# Provider and study construction readiness

Source construction only. Runtime behavior has not been verified.

`m9.study.seal_sample(protocol, public_tasks)` returns `(manifest, schedule)` for
exactly six public sample tasks, two per stratum, three repeats and two arms:
36 planned rows. This is `SAMPLE / SIMULATED — not measured research`.
The sample entrypoint refuses dev/held-out-sized collections and live mode.
Membership counts do not certify provenance; the caller must supply sample data.

Protocol fields are closed: `mode` (sample), `schedule_seed` (integer, default0),
optional `policy_hash`/`scorer_hash` source annotations, and `tokenizer_identity`.
The sole tokenizer identity is `mock_utf8_bytes_v1`, W1's simulated UTF-8 byte
counter; `mock-v1` is the mock MODEL identity. Neither proves live token bounds.
Absent source pins remain null. Supplied pins do not certify independent review.

Canonical sorted public tasks feed the core hash. The core determines study ID;
the schedule derives run IDs from study/task/condition/repeat. A separate seal
hash binds core, study ID and full schedule hash, excluding itself, timestamps
and approvals. Fresh campaign/invocation IDs remain outside the study identity.
No task, source, outcome or cost difference may be normalized away.

`sha256-counterbalance-v1` hash-orders task/repeat blocks inside each stratum,
alternates the first arm (three blocks each), then hash-orders blocks globally
without separating the two arms. Rows start `not_executed`; generating a seal
does not dispatch or create execution evidence.

CLI integration owned by INT:

```python
manifest, schedule = seal_sample({"schedule_seed": seed}, public_tasks)
# Persist manifest as sample-seal.json; retain fresh campaign provenance.
bundle = run_sample(public_tasks, ledger, mock_adapter, seed=seed, schedule=schedule)
```

`validate_live_preflight(...)` always returns `eligible=false` and
`dispatch_allowed=false`. Its unresolved gates are a checklist, not an operative
proof verifier. Supplied evidence is never examined or trusted. `RefusingProvider`
always raises `ProviderUnavailable` with code `live_disabled_source_only`, before
inspecting a request. No provider/model/endpoint, SDK, retries, environment lookup,
credential loading, network transport or held-out corpus exists in this package.

Later approved work must establish independent custody/exposure/scorer/statistical
acceptance, immutable source/model/control/tokenizer identities, full request/gold
eligibility, current tariff and all billable dimension bounds, spend approval and
the exact sealed 30-task/three-repeat/two-arm schedule (180 policy runs). The
conservative envelope is `720b+q<=30` USD, not permission to spend. Separate
finished-product/research acceptance and manual publication remain deferred.

After Dirty Mode closes, validate actual imports and CLI joins, deterministic
seals/counterbalance, changed inputs and source pins, closed/private/mixed-mode
refusals, and provider no-env/no-file/no-network behavior. Forged complete evidence
must still refuse live in this phase. No such runtime checks have run here.
