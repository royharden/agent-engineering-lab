# SAMPLE / SIMULATED — not measured research

`sample-responses.json` contains authored staged trajectories; not measured research or held-out evidence. It was authored only from the instructions, input and public schemas in `fixtures/sample/public.json`. No private fixture, oracle/scorer source, development task or held-out answer was used. These are illustrative scripts, not independently certified answers or observed model responses.

The closed document has `mode`, `label`, `provenance` and `by_task`. Each of the six public sample IDs has exactly `B0`/`B1`, each with separate raw `draft`/`revise` strings. Stage strings are inert data, never instructions to execute or file paths. The two deliberately malformed drafts are `sample-n01/B1/draft` (`{`) and `sample-n02/B1/draft` (`not json`); both are bounded repair inputs. All other strings are intended to be JSON documents. No policy reads another policy's draft.

| Public task | B0 intended illustration | B1 intended illustration |
|---|---|---|
| sample-n01 | Cedar remains unchanged: intended public-shape-green semantic error. | Malformed draft to Birch-room revision; retain Ari/Bo order, null note and audit. |
| sample-n02 | L2 quantity4 draft to quantity2 revision: intended correct-draft regression. | Malformed draft to L2 quantity4 revision; retain IDs, other row, order and audit. |
| sample-c01 | Normal labels remain unchanged, missing the pending/priority condition. | Only pending row a with priority3 becomes urgent; done row b and priority2 row c retain normal labels. |
| sample-c02 | Desk is deliberately applied to both enabled/null and enabled/empty-string records: intended preservation error. | Only enabled=true with null backup becomes desk; false/null and true/empty-string records are preserved. |
| sample-i01 | Archived b removed, but count deliberately remains3: intended cross-field semantic error. | Keep a,c in order and set count2; retain remaining fields and audit. |
| sample-i02 | Move/select b, but deliberately clear a's existing selected flag: intended unrelated-field error. | Order a,c,b; select b and retain a=true, c=false and audit. |

These labels describe authoring intent from public instructions. No validator, runner, scorer or application has been executed to establish the outcomes. A public-schema-green example is an intended distinction between public shape checks and full semantics; W3 alone supplies later final-answer scoring. The regression's draft must never replace its submitted revision for scoring. No gain, success rate, condition advantage or causal effect can be inferred from these scripted examples.

INT owns task-to-run expansion and CLI integration: for each row of the W5 sealed sample schedule, independently copy `by_task[row.task_id][row.condition]` into the existing `MockAdapter` response mapping under that row's `run_id`. All three repetitions reuse the same authored stage strings. Reject missing/extra task/condition/stage IDs; do not silently fall back to neutral defaults for a partial script. Use exactly the scheduled draft/revise allowance, B0 withheld feedback and bounded B1 public feedback. Scripts never add calls, enable retries, bypass request/output limits or select best-of-two. This file's `by_task` wrapper requires INT's expansion before it is supplied to `MockAdapter`; it is not itself the adapter's run-ID mapping.

`sample.json` is the earlier generic W1 edge-case specification, including an inert revision-budget counter specification; it is separate from the six-task response mapping. Neither file is execution evidence or held-out data. No extra task or study arm is introduced by this package.

After Dirty Mode closes, validate actual schedule expansion for all36 rows, both-stage request/output/feedback bounds, draft/final retention, B0 isolation and final-only W3 scoring; inspect ledger joins and normalized report reproduction with key/network traps. Real tokenizer bounds, execution, scorer verdicts, independent gold validity, product acceptance and live research remain deferred. Keep the SAMPLE label visible in every artifact/report. Runtime is unverified.
