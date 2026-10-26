# Agent Engineering Lab

A bounded study of validation feedback in matched two-call JSON transformations:
public task → draft → bounded public validation → revise → separate final semantic
score → all-attempt ledger → paired report.

**SAMPLE / SIMULATED — not measured research.** Sample/dev execution is keyless.
Six authored sample tasks produce 36 policy runs and 72 simulated generation
attempts. Twelve development tasks are separate. Repeats replay authored scripts;
repairs, regressions and apparent differences are illustrative, not measured effects.
Final artifacts alone determine primary success; diagnostic draft scores never
replace them. B0 withholds feedback; B1 receives bounded public checks. The clinic's
feedback is postsubmission reconstruction, never a captured request trace.

Engineering checkpoint, 2026-10-26, before final INT acceptance:

| Evidence owner and pinned scope | Observed result | Boundary |
|---|---|---|
| D6 packaging `b3b1aa7`, scoped independent review; INT locked bootstrap/build | Python 3.12.13, Pydantic 2.12.5, canonical lock, editable fixtures, sdist/wheel build passed | Installation/build evidence, not product acceptance |
| INT combined product/test `f23d4af` | 62 core pytest cases and scoped Ruff passed, including detached-wheel coverage | Final committed-tree rerun after eval integration remains pending at this checkpoint |
| INT isolated installed-wheel console entrypoint | Sample: 36 rows, 72 attempts, 36 verdicts; saved-evidence replay: seven report plus three clinic files byte-identical | Actual installed `m9.exe` execution; not inferred from editable imports |
| D8 producer `9e72baf` + D9 consumer `eac5ba0`, independent HIGH seam review | Unscorable artifact binding and strict consumer joins passed | No relaxation of forged-hash rejection or research scorer certification |
| RV2 public eval `8f26c50` against product `f23d4af`, RV1 independent XHIGH review | 33 source + 2 extracted-wheel tests passed in both dependency-only and canonical editable environments; original 28 source cases retained, five controls added | Public dev/sample and exact target/provenance checks only; final corrected Docker batch pending |
| D9 agent-run terminal rehearsal on `f23d4af`, reconciled by INT | 35.812 seconds excluding setup; ten replay files byte-identical | Not human pacing, browser layout QA or independent product acceptance |

The earlier colocated Docker diagnostic passed 28 cases on an older eval candidate;
it does not establish that the corrected Docker batch passed. Final committed-tree
validation, corrected Docker evidence and INT acceptance remain separate. See
[validation status](docs/DEFERRED-VALIDATION.md) and [limitations](docs/LIMITATIONS.md).
No live calls, key requests, spend, publication or real devices are authorized.

Run from OUTER with the exact combined checkout containing reviewed setup,
product, tests and evals. This example targets the integration checkout; use the
actual assigned checkout for another authorized run. Keep outputs fresh and retain
existing evidence. `uv` 0.11.19 is the tested prerequisite; `uv.lock` is dependency
authority, not `tests/requirements.txt`.

```powershell
$m9Project = 'C:\Worktrees\PortfolioBuilder\agent-engineering-lab\R03-INT-integration'
$m9Evidence = Join-Path $m9Project ('.agent-work\readme-' + [Guid]::NewGuid().ToString('N'))
& "$m9Project\scripts\bootstrap.ps1" -Build
& "$m9Project\.venv\Scripts\python.exe" "$m9Project\scripts\check.py" --target $m9Project
& "$m9Project\.venv\Scripts\python.exe" "$m9Project\evals\run.py" --product-root $m9Project --out "$m9Evidence\public-evals" --copy-artifacts
& "$m9Project\.venv\Scripts\m9.exe" demo --mode sample --out "$m9Evidence\sample"
```

Check each exit code before continuing. Bootstrap synchronizes the locked local
environment, checks six sample/twelve dev fixtures and builds with locked tools
without build isolation. An uncached install may download dependencies; this is
separate from keyless sample execution. The core runner retains JUnit in a fresh
`.agent-work/checks/<id>/`; evals retain `eval-summary.json` and copied artifacts.
Read actual collected/passed/failed/skipped counts: zero collected is not a pass.
The core Ruff invocation is scoped to its tests and check runner. For extracted-wheel
public evals, invoke `evals/check_wheel.py --wheel <exact-built-wheel> --out
<fresh-output>` using the same locked Python. Actual isolated installed-console
execution remains a distinct distribution check. See [bootstrap details](docs/dependencies/BOOTSTRAP.md).

Saved-evidence report and clinic replay needs public evidence and diagnostic
scores, not private gold:

```powershell
$m9Sample = Join-Path $m9Evidence 'sample'
$m9Study = (Get-Content -Raw -LiteralPath "$m9Sample\run.json" | ConvertFrom-Json).schedule[0].study_id
& "$m9Project\.venv\Scripts\m9.exe" eval --study $m9Study --bundle "$m9Sample\run.json" --ledger "$m9Sample\ledger.json" --verdicts "$m9Sample\verdicts.json" --seal "$m9Sample\sample-seal.json" --tasks "$m9Sample\public-tasks.json" --draft-verdicts "$m9Sample\draft-verdicts.json" --public-checks "$m9Sample\public-checks.json" --out "$m9Evidence\replay"
```

The sample writes seal/public tasks/source pins/provenance, run artifacts, a SQLite
ledger with final JSON snapshot and transition JSONL, final and diagnostic draft
verdicts, and reconstructed public checks. Reports contain `results.json`,
`results.jsonl`, `results.md`, `failures.md`, `report.html`, exact
`bootstrap-draws.json` and sample-only `normalized-results.json`. The separate
clinic emits JSON/Markdown/HTML. Normalization changes only campaign provenance
and derived hashes; fresh campaigns retain their raw identities. Two fresh local
runs matched normalized results and draw indices. All planned rows and attempt
costs remain visible; missing/invalid evidence suppresses inference. Zero passes
has an undefined cost/pass estimate and explicit infinite bootstrap ratios.

Mock execution reads no keys and makes no provider calls. Guarded CLI tests use
an allowlisted child environment and selected network/credential-access traps;
they are bounded regression checks, not an OS sandbox or universal egress/secret
API guarantee. SQLite transition/restart tests do not prove host power-loss safety.
No listener, leaderboard, generic harness UI, coding sandbox or model judge is included.

[API-contract task cards](docs/protocol/API-CONTRACT-TASK-CARDS.md) preserve the
same task semantics and single feedback factor. Relevance, overlap boundary,
factor and future provider candidate are resolved choices, not new approval
questions. The [disabled future profile](docs/provider/FUTURE-LIVE-PROFILE.json)
records the adopted OpenAI immutable candidate, temperature and USD3 dev / USD22
acceptance / USD5 reserve allocations. This is not verified access, price or spend
permission. `m9 run --mode live` still refuses, even with an approval argument;
provider transport, key lookup and a live-proof verifier are not implemented.

Before real research, independently author and review 30 fresh held-out tasks,
custody/exposure/dependence and scorer/statistical evidence, then seal and execute
the complete 30 × 3 × 2 = 180-run campaign. Recheck candidate access/current docs
and the recorded pre-2027-01-14 sunset condition; any replacement needs approval
before sealing. Prove exact tokenizer eligibility and full all-billable-dimension
bounds: `720b+q<=22` for acceptance and `720b+q<=30` overall. Reserve release and
actual live/key/spend authority are separate decisions. Null/negative findings
are valid; a sample or incomplete campaign is not completed research. Independent
product/research acceptance and manual publication remain separate gates.
