"""Static reports from normalized analysis; never evaluate model output."""

from __future__ import annotations

import html
from copy import deepcopy
from pathlib import Path

from m9.contracts import bounded_local_path, canonical_json, content_hash


class ReportError(ValueError):
    """Safe report construction failure."""


_FILES = {"json": "results.json", "jsonl": "results.jsonl", "markdown": "results.md",
          "failures": "failures.md", "html": "report.html", "draws": "bootstrap-draws.json"}


def _normalized_sample(bundle: dict) -> dict:
    """Normalize only the v1 analysis schema's campaign provenance fields.

    analyze has already validated one campaign across final snapshot rows. Raw
    results retain those exact IDs/hashes; this independent copy is for comparing
    two fresh keyless invocations, never for accounting authority or live data.
    """
    if bundle.get("mode") != "sample":
        raise ReportError("sample_normalization_only")
    # Do not silently carry new provenance/hash fields through a normalization
    # version that has no declared recomputation rule for them.
    expected = {"schema_version", "mode", "label", "input_hashes", "scorer_mapping",
                "inference_state", "inference_reasons", "counts", "schedule_rows", "task_effects",
                "success_summary", "cost_summary", "failures", "attempts", "non_model_costs",
                "bootstrap", "reproduce", "limitations", "result_hash"}
    if set(bundle) != expected:
        raise ReportError("unsupported_normalization_schema")
    campaigns = set()
    for family in ("attempts", "non_model_costs"):
        for row in bundle[family]:
            campaign = row.get("campaign_id")
            if row.get("mode") != "sample" or type(campaign) is not str:
                raise ReportError("invalid_normalization_campaign")
            campaigns.add(campaign)
    if len(campaigns) > 1:
        raise ReportError("mixed_normalization_campaigns")
    normalized = deepcopy(bundle)
    for family in ("attempts", "non_model_costs"):
        for row in normalized[family]:
            row["campaign_id"] = "sample-campaign"
    # These are the only campaign-bearing projections in analysis schema v1.
    # Schedule, artifact/scorer identities, seeds, failures, costs and exact draws
    # are untouched. Never retain their raw campaign-dependent input hashes.
    normalized["input_hashes"]["attempts"] = content_hash(normalized["attempts"])
    normalized["input_hashes"]["non_model_costs"] = content_hash(normalized["non_model_costs"])
    normalized["normalization"] = {
        "rule_version": "sample-campaign-v1", "scope": "sample_only",
        "fields": ["attempts[].campaign_id", "non_model_costs[].campaign_id"],
        "replacement": "sample-campaign",
        "raw_identity_location": "results.json",
        "note": "Fresh invocation provenance remains in raw results and parent provenance.json; not research evidence.",
    }
    del normalized["result_hash"]
    normalized["result_hash"] = content_hash(normalized)
    return normalized


def _display(value: object) -> str:
    return canonical_json(value) if isinstance(value, (dict, list)) else str(value)


def _markdown(value: object) -> str:
    # Numeric character references keep arbitrary metadata inert even in Markdown
    # engines that permit raw HTML. Encode all punctuation, spaces and newlines;
    # only ASCII letters/digits remain syntactic Markdown characters.
    return "".join(c if c.isascii() and c.isalnum() else f"&#{ord(c)};" for c in _display(value))


def _failures(bundle: dict) -> list[tuple[str, str]]:
    rows = [("Label", bundle["label"]), ("Inference state", bundle["inference_state"]),
            ("Suppression reasons", bundle["inference_reasons"])]
    for row in bundle["failures"]:
        rows.append(("Failure or administrative row", row))
    if not bundle["failures"]:
        rows.append(("Present scored rows", "No failures among present scored rows; this does not imply a complete study."))
    return rows


def _sections(bundle: dict) -> list[tuple[str, object]]:
    return [("Label", bundle["label"]), ("Mode", bundle["mode"]),
            ("Result identity", bundle["result_hash"]),
            ("Inference state", bundle["inference_state"]),
            ("Suppression reasons", bundle["inference_reasons"]),
            ("Planned / executed / scored / passed counts", bundle["counts"]),
            ("Success and difference", bundle["success_summary"]),
            ("All-attempt costs and liabilities", bundle["cost_summary"]),
            ("Approximate paired intervals", bundle["bootstrap"]["intervals"]),
            ("Analysis seed", bundle["bootstrap"]["seed"]),
            ("Retained draws", bundle["bootstrap"]["retained_draws"]),
            ("Quantile method", bundle["bootstrap"]["quantile_rule"]),
            ("Task index / strata", bundle["bootstrap"]["task_index"]),
            ("Task effects", bundle["task_effects"]),
            ("All planned rows", bundle["schedule_rows"]),
            ("All attempt snapshots", bundle["attempts"]),
            ("Nonmodel cost snapshots", bundle["non_model_costs"]),
            ("Failures and administrative rows", bundle["failures"]),
            ("Input identities", bundle["input_hashes"]),
            ("Reproduction", bundle["reproduce"]),
            ("Limitations", bundle["limitations"])]


def _jsonl(bundle: dict) -> str:
    records = [{"record_type": "summary", **{key: bundle[key] for key in (
        "schema_version", "mode", "label", "result_hash", "inference_state", "inference_reasons",
        "counts", "success_summary", "cost_summary", "input_hashes", "limitations", "reproduce")},
        "bootstrap": {k: v for k, v in bundle["bootstrap"].items() if k != "draw_indices"}}]
    for key, kind in (("schedule_rows", "planned_run"), ("task_effects", "task_effect"),
                      ("attempts", "attempt"), ("non_model_costs", "non_model"), ("failures", "failure")):
        records.extend({"record_type": kind, "mode": bundle["mode"], "label": bundle["label"],
                        "row": row} for row in bundle[key])
    return "\n".join(canonical_json(record) for record in records) + "\n"


def render_report(bundle: dict, output_dir: str | Path) -> dict[str, str]:
    """Write six raw files plus sample-only normalized-results.json, exclusively.

    Caller must serialize report writers; symlink checks are a local filesystem
    boundary, not protection against a hostile concurrent directory replacement.
    """
    if type(bundle) is not dict or bundle.get("schema_version") != 1:
        raise ReportError("invalid_bundle")
    # Canonical hash also rejects nonfinite numbers and unserializable objects.
    core = {k: v for k, v in bundle.items() if k != "result_hash"}
    if bundle.get("result_hash") != content_hash(core):
        raise ReportError("bundle_hash_mismatch")
    normalized = _normalized_sample(bundle) if bundle.get("mode") == "sample" else None
    directory = Path(output_dir).absolute()
    filenames = dict(_FILES)
    if normalized is not None:
        filenames["normalized"] = "normalized-results.json"
    paths = {key: bounded_local_path(directory, name) for key, name in filenames.items()}
    if any(path.exists() for path in paths.values()):
        raise ReportError("output_exists")
    sections = _sections(bundle)
    markdown = "# M9 analysis\n\n" + "\n\n".join(
        f"## {title}\n\n{_markdown(value)}" for title, value in sections) + "\n"
    failure_md = "# M9 failure report\n\n" + "\n\n".join(
        f"## {title}\n\n{_markdown(value)}" for title, value in _failures(bundle)) + "\n"
    body = "".join(f"<section><h2>{html.escape(title)}</h2><pre>{html.escape(_display(value))}</pre></section>"
                   for title, value in sections)
    normalized_link = ('<p><a href="normalized-results.json">Sample normalized comparison JSON</a> '
                       '(sample-campaign-v1; raw provenance preserved)</p>' if normalized is not None else '')
    page = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; '
            'base-uri &#39;none&#39;; form-action &#39;none&#39;; frame-src &#39;none&#39;">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>M9 static analysis</title></head><body><h1>M9 static analysis</h1>'
            '<p>Independent product and research acceptance are not established by this report.</p>'
            '<p><a href="results.json">JSON</a> | <a href="results.jsonl">JSONL</a> | '
            '<a href="results.md">Markdown</a> | <a href="failures.md">Failures</a> | '
            '<a href="bootstrap-draws.json">Exact draws</a></p>' + normalized_link + body + '</body></html>\n')
    draws = {"schema_version": 1, "mode": bundle["mode"], "label": bundle["label"],
             "result_hash": bundle["result_hash"], "bootstrap": bundle["bootstrap"]}
    payloads = {"json": canonical_json(bundle) + "\n", "jsonl": _jsonl(bundle),
                "markdown": markdown, "failures": failure_md,
                "html": page, "draws": canonical_json(draws) + "\n"}
    if normalized is not None:
        payloads["normalized"] = canonical_json(normalized) + "\n"
    # Payload construction finishes before the first write. Exclusive creation
    # refuses races and leaves any partially written files for operator inspection.
    directory.mkdir(parents=True, exist_ok=True)
    for key, path in paths.items():
        bounded_local_path(directory, filenames[key])
        with path.open("x", encoding="utf-8", newline="\n") as target:
            target.write(payloads[key])
    return {key: str(path) for key, path in paths.items()}
