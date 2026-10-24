# Authored sample semantic scorer

SAMPLE / SIMULATED — not measured research

`from scorer import load_sample_tasks, score_artifact` exposes the two approved
dictionary interfaces. `load_sample_tasks('sample')` returns `(public_rows,
private_by_task_id)`; `'dev'` selects twelve development examples instead of six
sample examples. Only CLI/scoring loads private inputs. Give the runner only
`public_rows`. Packaging and the integrated CLI belong to INT.

`score_artifact(public_row, private_row, artifact)` returns the shared Verdict
dictionary. Artifacts contain `run_id`, `mode='sample'`, `draft_text`, `final_text`
and `termination_code`, optionally `artifact_hash` and `state`. Scoring uses final
text only. Object key order is irrelevant; exact scalar types, string codepoints,
array order, complete key sets and unrelated data preservation all matter. No
coercion, normalization, generated code execution or alternate-answer selection.
The public validator is neither imported nor reimplemented here. Shared parsing
is neutral wire parsing; W1 owns public schema predicate execution.

Private assertions annotate exact-answer, type, key, order and preservation
checks. Every task has a mandatory root equality assertion. Diagnostics contain
codes, paths, assertion IDs and authored catchability flags/counts, without gold
values. Root equality is not validator-catchable. Counts describe overlapping
assertions, not independent samples; false catchability tags are conservative
annotations and require independent later review. INT may relabel only an
`oracle_failed` verdict after independently validating the final submission.

Absent final text never passes: verdict identity uses `artifact_hash(None)`,
the empty UTF-8 sentinel, and `final_artifact_absent` distinguishes it from an
empty present string. Run join hashes remain null for absence. Ordinary model
termination is a failure; administrative, missing metadata, corpus defects,
identity conflicts and scorer faults are unscorable. Analysis must preserve the
authoritative scheduled/run state and suppress inference for invalid studies.

Each task's scorer identity binds canonical private specification and the bytes
of all three scorer Python sources plus neutral contracts.py. Different tasks
may have different scorer hashes; conditions/repetitions of one task must agree.
The grouped identity and future immutable seal are INT responsibilities. Source
changes after dispatch are prohibited in the later live protocol; this sample
loader is not a custody/sealing mechanism or a live scoring entrypoint.

The fixed-path loader bounds reads and rejects symlink/junction traversal, extra
public/private fields, duplicate membership, unbalanced strata and invalid
assertion pointers. Public constraints use the agreed closed schema vocabulary;
nullable/type-varying fields may be intentionally broad. Complete expected
answers supply the private semantics. Fixtures are synthetic, explicitly authored
sources, never reports of executed runs. No held-out tasks or independent gold
certificates exist here.

Dirty Mode: source construction only. Deferred validation includes imports and
distribution paths, known-good/bad/adversarial semantic and strict-parser probes,
path/membership/privacy failures, hash/termination joins, exact tokenizer bounds,
independent hand-worked gold/catchability/dependence/leakage review, sample CLI
integration/reproducibility and real custody/provider/research acceptance.
