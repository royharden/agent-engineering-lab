# Agent Engineering Lab

Agent Engineering Lab is a keyless Python research prototype for exploring whether bounded validation feedback changes the outcome of a two-step JSON transformation. It runs paired sample policies, records every simulated attempt, and produces reports and a failure clinic from saved evidence.

The included sample is **simulated, not measured research**. Six authored tasks yield 36 policy runs and 72 simulated generation attempts; repeated runs replay authored responses rather than querying a model. The live mode is disabled. Results do not establish real-world model performance or a causal effect.

## Run the sample

On Windows, install `uv`, then from this directory run:

```powershell
.\scripts\bootstrap.ps1
.\.venv\Scripts\m9.exe demo --mode sample --out .\sample-output
```

Use a fresh output path. The bootstrap installs the locked Python 3.12.13 environment and dependencies; it may download packages. The sample itself does not require API keys or provider calls. Its output includes a run schedule, an attempt ledger, verdicts, reports and a reconstructed failure clinic.

To run the repository's checks:

```powershell
.\.venv\Scripts\python.exe .\scripts\check.py --target .
```

The project includes a separate development task set and public evaluation tooling. See [limitations](docs/LIMITATIONS.md) and [validation status](docs/DEFERRED-VALIDATION.md) for the boundaries of the current evidence. A held-out research campaign, live provider transport and research acceptance remain future work.
