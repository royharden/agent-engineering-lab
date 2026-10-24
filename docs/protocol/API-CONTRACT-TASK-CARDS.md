# Public sample task cards: API-contract migrations

**SAMPLE / SIMULATED — not measured research.** These six cards provide
hypothetical integration contexts for existing synthetic JSON tasks. They do not
describe migrations performed against real APIs, implemented endpoints or measured
agent performance. Source construction has not been runtime-validated.

The authority for task behavior is [the public sample corpus](../../fixtures/sample/public.json).
Its raw file SHA256 is
`a8a563666269b2ec53088ae419b8be90d4add60fe6a0294459e872589d9ffb56`.
This identifies the exact public source bytes, not a canonical content hash,
study seal or execution receipt. This document changes no task, scorer or JSON
bytes and includes no private gold or complete transformed answers.

## sample-n01 — Scheduling payload room update

**Stratum:** `nested_updates`.

**Context:** A hypothetical scheduling integration must apply a room reassignment
to a nested meeting payload without replacing the rest of the meeting.

**Known change:** Change `meeting.room` from the public input's `Cedar` to `Birch`.

**Preservation:** Keep participants in their exact array order, retain the null
meeting note, and preserve all unrelated fields, including the audit object.
Changing one nested string does not authorize reconstructing its siblings.

**Intended integration value:** Illustrates a precise nested configuration patch
where a broad object replacement could silently discard compatible data.

## sample-n02 — Order-line quantity patch

**Stratum:** `nested_updates`.

**Context:** A hypothetical order adapter must apply a requested quantity update
to a line identified by its stable ID.

**Known change:** Set the quantity of line `L2` to integer `4`.

**Preservation:** Keep identifiers, the other line's fields, exact line order and
all unrelated data, including audit fields. A numeric-looking string or Boolean
is not the requested integer.

**Intended integration value:** Illustrates identity-addressed updates within an
ordered collection while retaining contract types and sibling data.

## sample-c01 — Conditional queue-label backfill

**Stratum:** `conditional_changes`.

**Context:** A hypothetical compatibility adapter must backfill a queue label
only for records meeting a declared eligibility rule.

**Known change:** For rows whose status is exactly `pending` and whose integer
priority is at least `3`, set `label` to `urgent`.

**Preservation:** Both predicates must hold. Preserve every other field and row,
and keep exact row order. A high priority alone does not authorize updating a
completed record; a pending status alone does not satisfy the threshold.

**Intended integration value:** Illustrates a conditional migration that must
apply a conjunction precisely rather than rewrite an entire collection.

## sample-c02 — Optional contact compatibility backfill

**Stratum:** `conditional_changes`.

**Context:** A hypothetical contact adapter must fill an optional backup value
only for explicitly enabled records without an existing value.

**Known change:** Only when `enabled` is Boolean `true` and `backup` is null,
set `backup` to `desk`.

**Preservation:** Keep disabled records, empty strings, other values, fields and
array order. Null and an empty string have different meanings in this task;
neither may be replaced through truthiness-based coercion.

**Public-check limit:** The supported schema vocabulary has no union types, so
the public record schema leaves `backup` broad while checking `enabled` and
`id`. Public shape validity alone cannot establish this backfill's correctness
or preservation. The instruction remains the semantic contract.

**Intended integration value:** Illustrates the distinction between absent-value
sentinels, existing strings and explicit Boolean eligibility in a migration.

## sample-i01 — Retired-item collection projection

**Stratum:** `interacting_constraints`.

**Context:** A hypothetical API projection must omit archived items while keeping
its collection metadata consistent with the retained payload.

**Known changes:** Remove items with `archived=true`, then set `count` to the
number of remaining items.

**Preservation and interaction:** Preserve the remaining items' relative order,
every remaining item field and all unrelated data, including audit fields. The
count update depends on the filtered collection; filtering and metadata changes
cannot be treated as unrelated patches.

**Intended integration value:** Illustrates stable filtering coupled to a
dependent aggregate, without authorizing unrelated field or identifier changes.

## sample-i02 — Queue selection and stable reordering

**Stratum:** `interacting_constraints`.

**Context:** A hypothetical queue adapter must apply an explicit selection update
and move the affected entry to the end of an ordered payload.

**Known changes:** Set `selected=true` for queue row `b` and move that row to
the end.

**Preservation and interaction:** Keep all other flags and fields, and preserve
the relative order of the other rows. This is not a command to make selection
exclusive: no instruction permits clearing other rows' selected flags.

**Intended integration value:** Illustrates a targeted field update combined
with stable reordering while retaining unrelated state.

## Shared interpretation and validation limits

Return the complete transformed JSON document under the existing task rules.
Preserve exact scalar types: Boolean and integer values are distinct, strings
are compared without normalization, object key order is irrelevant and array
order matters. Unrelated fields must remain unchanged; public schemas reject
extra keys where they explicitly close an object. Existing bounded JSON rules
remain in force, including byte/depth/integer limits and rejection of duplicate
keys and floating-point values. These cards introduce no new validation rules.

Public schema checks establish only their listed shape/type constraints. They
do not prove complete semantics, correct targeting, preservation, stable order
or aggregate consistency. Separate final semantic scoring remains necessary;
this document neither supplies private assertions nor certifies that scorer.

The framing does not change the matched two-call validation-feedback factor,
three strata, conditions, repeat policy, primary analysis or denominators. Six
seen sample tasks are engineering examples, never the future study's thirty
fresh tasks or its 180 real policy runs. No executed result or quality gain is
claimed by a card's intended integration value.

## Fresh study boundary

These public examples have been seen during development. A future independent
steward must create **thirty fresh synthetic cases**, using framing principles
without copying, relabeling or recycling these cases into the held-out set.
Before sealing or dispatch, the later phase must address structural/family
dependence and leakage, independent hand-worked gold and scorer/catchability
review, custody and the approved complete protocol/schedule. A collection of
different task IDs does not itself prove independent sampling units.

This public-only documentation packet and its internal static review provide
construction evidence only. Actual sample reproduction, integrated CLI/clinic
behavior, rendered documentation usability, independent custody/gold and real
study/product acceptance remain deferred. No keys, provider calls or live
eligibility follow from these cards.
