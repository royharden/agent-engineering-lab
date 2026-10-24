# Agent Engineering Lab

Source construction for a bounded study of validation feedback in matched two-call JSON transformation policies: sample public tasks → draft → bounded public validation → revise → separate final scorer → all-attempt ledger → paired report.

**SAMPLE / SIMULATED — not measured research.** Nothing in this project has ever run. Construction is underway under source-only Dirty Mode: no dependency installation, tests, builds or live calls. Source inspection cannot establish working behavior or research results.

Mock/sample mode is designed to read no keys and make no network calls. Live execution is disabled pending separate approval, immutable model/tokenizer/price/bound proof, independent fresh held-out custody and scoring review. A USD30 future ceiling is not spend permission. A sample cannot satisfy the required 30-task, three-repeat, two-condition real study.

No leaderboard, generic harness UI, server, coding sandbox or model judge is included. See [deferred validation](docs/DEFERRED-VALIDATION.md) for activation and evidence still required. Local source commits only; no remote or publication is authorized.

The source defines B0/B1 with equal draft/revise allowances. B0 receives withheld validation; B1 receives bounded public codes/paths. Each policy's final artifact alone is scored. Twelve authored development tasks and six sample tasks occupy separate public/private JSON files. Sample gold is not a held-out custody boundary or independently certified research gold. The mock uses authored staged response strings, including intended repairs, regressions and public-schema-green semantic mistakes. Three repeats replay the same scripts; any resulting difference is simulated and cannot estimate a causal model benefit.

[API-contract task cards](docs/protocol/API-CONTRACT-TASK-CARDS.md) frame the same six public transformations as synthetic integration migrations. They introduce no endpoint, new task or extra experimental factor. The [future live profile](docs/provider/FUTURE-LIVE-PROFILE.json) records the delegated provider/model/control and USD3/22/5 tranches; all activation flags remain disabled. Availability, tokenizer, tariff and full bounds still need later evidence, and no keys may be requested before an explicit live-phase start.

A sample engineering seal binds public membership, seeded counterbalanced schedule and optional source annotations. Its six tasks produce 36 planned policy rows. Each invocation has a separate monetary campaign UUID; deterministic study/schedule identity remains distinct. The SQLite ledger is the single accounting authority; final snapshot rows feed analysis once, while transition JSONL is an inspectable projection. Confirmed simulated zero, unknown liability and unpriced work have different meanings.

After Dirty Mode closes and dependency/runtime checks are authorized, the intended commands below run from the OUTER shell. They have not been run. Python 3.12, uv/Pydantic/Hatchling installation, lock generation, editable/wheel fixture packaging and import checks are all deferred. Output directories must be fresh; there is no automatic resume or overwrite.

```powershell
uv run --project ".\agent-engineering-lab" python ".\agent-engineering-lab\scripts\demo.py" --mode sample --out ".\agent-engineering-lab\runs\sample-a"
uv run --project ".\agent-engineering-lab" m9 study seal ".\agent-engineering-lab\docs\protocol\sample-protocol.json" --out ".\agent-engineering-lab\runs\seal-a"
```

The sample source writes `sample-seal.json`, `public-tasks.json`, `source-pins.json`, `provenance.json`, `run.json`, `ledger.json`, `ledger-events.jsonl` and `verdicts.json`. Evidence-only analysis reconstructs the complete canonical schedule from the sealed public tasks and protocol rather than trusting self-consistent hashes alone. Reports contain `results.json`, `results.jsonl`, `results.md`, `failures.md`, `report.html` and retained `bootstrap-draws.json`. Sample `normalized-results.json` separately normalizes only campaign identity while retaining substantive rows/costs/failures; its actual cross-invocation equality still requires later execution. No generated results are checked in or claimed here.

To reproduce a sample report later, use the exact study_id from its sealed schedule and fresh output directory:

```powershell
uv run --project ".\agent-engineering-lab" m9 eval --study "<exact-study-id>" --bundle ".\agent-engineering-lab\runs\sample-a\run.json" --ledger ".\agent-engineering-lab\runs\sample-a\ledger.json" --verdicts ".\agent-engineering-lab\runs\sample-a\verdicts.json" --seal ".\agent-engineering-lab\runs\sample-a\sample-seal.json" --tasks ".\agent-engineering-lab\runs\sample-a\public-tasks.json" --out ".\agent-engineering-lab\runs\reproduced-a"
```

Analysis source retains every planned row, reports task-level paired uncertainty, counts all attributed attempts and common costs, and preserves zero-pass/unknown/infinite cost states. These are unverified source behaviors. A future two-minute walkthrough should trace seal → independent B0/B1 draft/revision → separate verdict → ledger → failure/report, then compare normalized sample outputs. The rehearsal and independent finished-product acceptance remain deferred.

The sample failure clinic is separate from those primary results. Only after final submission, the source scores draft documents diagnostically through the same separate scorer and reconstructs public checks/feedback with explicit postsubmission provenance. It writes `draft-verdicts.json`, `public-checks.json` and `clinic/clinic.json`, `clinic.md`, `clinic.html`. Clinic code/path display lists are bounded with explicit truncation/path-omission markers; actual pass/fail and reconstructed feedback use the full validation diagnostics. Rescues, regressions, stable outcomes and public-green semantic failures are classifications of supplied simulated artifacts, including absent/missing/unscorable cases; categories are not promised or fabricated. Reconstructed feedback is not a captured request trace. Draft correctness never replaces the final verdict, changes a denominator, introduces another model call or creates a new estimate. To reproduce the clinic without private gold, add both saved `--draft-verdicts` and `--public-checks` paths to the evidence-only `eval` command. No clinic has actually run.

`m9 run --mode live` always refuses in this phase, including with an approval argument. The preflight is a refusal checklist, not an implemented proof verifier. No provider SDK/transport or key lookup exists. A real study still requires 30 fresh independently held-out tasks, three repeats in both conditions, full immutable model/tokenizer/tariff/request-bound evidence, the `720b+q<=30` affordability proof, separate spend authorization, and outside-lineage scorer/statistical/product acceptance. Null or negative live findings are valid; a sample or incomplete campaign cannot satisfy that study.
