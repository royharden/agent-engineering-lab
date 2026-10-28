"""Static reports from normalized analysis; never evaluate model output."""

from __future__ import annotations

import html
from pathlib import Path

from m9.contracts import bounded_local_path, canonical_json, content_hash


class ReportError(ValueError):
    """Safe report construction failure."""


_FILES = {"json": "results.json", "jsonl": "results.jsonl", "markdown": "results.md",
          "failures": "failures.md", "html": "report.html", "draws": "bootstrap-draws.json"}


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
    """Write six fixed filenames to a fresh local directory without overwriting.

    Caller must serialize report writers; symlink checks are a local filesystem
    boundary, not protection against a hostile concurrent directory replacement.
    """
    if type(bundle) is not dict or bundle.get("schema_version") != 1:
        raise ReportError("invalid_bundle")
    # Canonical hash also rejects nonfinite numbers and unserializable objects.
    core = {k: v for k, v in bundle.items() if k != "result_hash"}
    if bundle.get("result_hash") != content_hash(core):
        raise ReportError("bundle_hash_mismatch")
    directory = Path(output_dir).absolute()
    paths = {key: bounded_local_path(directory, name) for key, name in _FILES.items()}
    if any(path.exists() for path in paths.values()):
        raise ReportError("output_exists")
    sections = _sections(bundle)
    markdown = "# M9 analysis\n\n" + "\n\n".join(
        f"## {title}\n\n{_markdown(value)}" for title, value in sections) + "\n"
    failure_md = "# M9 failure report\n\n" + "\n\n".join(
        f"## {title}\n\n{_markdown(value)}" for title, value in _failures(bundle)) + "\n"
    body = "".join(f"<section><h2>{html.escape(title)}</h2><pre>{html.escape(_display(value))}</pre></section>"
                   for title, value in sections)
    page = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; '
            'base-uri &#39;none&#39;; form-action &#39;none&#39;; frame-src &#39;none&#39;">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>M9 static analysis</title></head><body><h1>M9 static analysis</h1>'
            '<p>Source construction; runtime and independent acceptance unverified.</p>'
            '<p><a href="results.json">JSON</a> | <a href="results.jsonl">JSONL</a> | '
            '<a href="results.md">Markdown</a> | <a href="failures.md">Failures</a> | '
            '<a href="bootstrap-draws.json">Exact draws</a></p>' + body + '</body></html>\n')
    draws = {"schema_version": 1, "mode": bundle["mode"], "label": bundle["label"],
             "result_hash": bundle["result_hash"], "bootstrap": bundle["bootstrap"]}
    payloads = {"json": canonical_json(bundle) + "\n", "jsonl": _jsonl(bundle),
                "markdown": markdown, "failures": failure_md,
                "html": page, "draws": canonical_json(draws) + "\n"}
    # Payload construction finishes before the first write. Exclusive creation
    # refuses races and leaves any partially written files for operator inspection.
    directory.mkdir(parents=True, exist_ok=True)
    for key, path in paths.items():
        bounded_local_path(directory, _FILES[key])
        with path.open("x", encoding="utf-8", newline="\n") as target:
            target.write(payloads[key])
    return {key: str(path) for key, path in paths.items()}
