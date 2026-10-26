# Local reproducible setup

The packaging baseline pins CPython **3.12.13**, Pydantic **2.12.5**,
Pytest **8.3.5**, Ruff **0.14.10**, Hatchling **1.27.0** and build **1.2.2.post1**.
`uv.lock` pins their complete resolved dependency closure and artifact hashes.
The tested uv version is **0.11.19**; uv is a prerequisite, not installed globally
by this project. No provider SDK is needed for sample/dev mode.

From the outer shell, use the exact assigned checkout:

```powershell
& 'C:\Worktrees\PortfolioBuilder\agent-engineering-lab\R03-DL1\scripts\bootstrap.ps1' -Build
```

For another authorized checkout, invoke its own script, or supply
`-ProjectRoot '<absolute-checkout>'`. The script keeps the current directory,
uses a checkout-local Python installation/cache under `.agent-work/`, synchronizes
the locked editable environment at `.venv/`, checks imports and the six sample
and twelve development fixtures, and optionally builds an sdist and wheel under
`.agent-work/dist/`. It does not install Python executables into a user bin folder
or register an interpreter globally. Existing incompatible environments are
preserved and reported. Installation needs network access on an uncached machine;
sample execution uses no provider/network access. No credential files are read.

Use the environment's executable directly after bootstrap:

```powershell
$project = 'C:\Worktrees\PortfolioBuilder\agent-engineering-lab\R03-DL1'
& "$project\.venv\Scripts\python.exe" -m pytest '<reviewer-assigned-test-path>' --junitxml '<fresh-receipt-path>.xml'
& "$project\.venv\Scripts\ruff.exe" check '<assigned-source-path>'
& "$project\.venv\Scripts\m9.exe" demo --mode sample --out "$project\.agent-work\sample-unique-name"
& "$project\.venv\Scripts\m9.exe" study seal "$project\docs\protocol\sample-protocol.json" --out "$project\.agent-work\seal-unique-name"
```

Reviewer suites/evals are independently owned. Zero collected tests is not a
pass. Choose fresh evidence directories for each execution; do not delete or
overwrite prior outputs. Sample figures remain simulated engineering evidence.
Live research, spend and product acceptance remain outside packaging validation.

The wheel contains sibling `m9/`, `scorer/` and `fixtures/` directories at the
installation root. Both fixture strata include their public/private authored
sample data; these are not held-out research gold. Staged response strings are
in `fixtures/trajectories/sample-responses.json`. Runtime code must use installed
`m9/contracts.py`, rather than assume a source checkout's `src/m9/contracts.py`.

Build with the locked build tools (`python -m build --no-isolation`) after sync.
An isolated build pins Hatchling itself but can resolve its transitive build
requirements independently; the bootstrap's nonisolated build uses the lock.
To validate distribution closure, install the produced wheel in a separate
project-local venv and run sample commands from the outer shell with that venv's
executable. Do not set `PYTHONPATH` or rely on the editable checkout for this check.
