# Offline regression gate

Use Python 3.12 and a project-local virtual environment. The canonical dependency
authority is D6's repository `uv.lock`: after its packaging commit is integrated,
run `scripts/bootstrap.ps1` from the OUTER shell using its absolute project path,
then run that checkout's `.venv` Python with `scripts/check.py` (PowerShell:
`scripts/check.ps1`). `tests/requirements.txt` is only a commented historical
record of RV1's original pre-integration environment; do not install from it.
The runner installs nothing, uses a fresh
`.agent-work/checks/<id>/` directory and retains its JUnit results and artifacts.
Do not reuse a pytest `--basetemp`: pytest removes an existing directory.

From the OUTER shell, after the reviewed packaging and test commits are integrated:

```powershell
$project = (Resolve-Path '.\agent-engineering-lab').Path
& (Join-Path $project 'scripts\bootstrap.ps1')
& (Join-Path $project '.venv\Scripts\python.exe') (Join-Path $project 'scripts\check.py')
```

For an INT-assigned worktree, set `$project` to that exact absolute checkout path
instead. Keep the shell in OUTER; the runner records its fresh evidence directory.

The suite covers strict JSON, exact types and public schema rejection, feedback
bounds, public-only requests, two-call isolation, pre-dispatch accounting order,
budget/no-retry stops, sealed membership/counterbalance, permanently closed live
dispatch, fresh CLI samples, evidence-only replay, mode/identity/overwrite refusal,
and a built wheel's detached fixture-backed CLI. Sample results are simulated,
never measured research or held-out evaluation evidence.

CLI children run with a small allowlisted environment and guards against network
connect/bind/DNS, sensitive-file opens and API-key lookups. Negative controls prove
those guards trip before execution. This is a bounded regression check, not an OS
sandbox or a claim to block every possible network/secret API. It never reads real
credential files, uses keys or calls a provider. The wheel build uses installed
build dependencies with `--no-isolation`; it does not download dependencies.

RV1 owns these tests; RV2 independently cross-reviews them. Statistical evaluator
and Docker evidence are separate packages. The runner's `--target` checks an exact
checkout containing this test package; it does not copy tests or change branches.
