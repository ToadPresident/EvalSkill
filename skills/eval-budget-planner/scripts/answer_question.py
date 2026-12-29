#!/usr/bin/env python3
"""Compute and independently replay a scoped question on archived binary outcomes."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

# Support python -I from a trusted, copied skill regardless of the working directory.
HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))

import disclosure
import measurement_tools as mt
import metric_artifacts as artifacts
import question_report
import repeat_analysis as repeats
from validate_audit_summary import parse_json

SCHEMA = HERE.parent / "schema" / "question.schema.json"
MAX_DEPTHS = 16
SCRIPT_FILES = ("answer_question", "question_report", "measurement_tools", "repeat_analysis",
                "disclosure", "metric_artifacts", "validate_audit_summary")


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def validate_request(request):
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:
        raise ValueError("Host validation requires jsonschema>=4.18. Run on the trusted host.") from exc
    validator = Draft202012Validator(parse_json(SCHEMA.read_text(encoding="utf-8")))
    for issue in validator.iter_errors(request):
        raise ValueError(f"{issue.json_path}: {issue.message}")
    for name in ("left", "right", "condition"):
        if request[name].strip() != request[name]:
            raise ValueError(f"Untrimmed {name}")
    if request["left"] == request["right"]:
        raise ValueError("Supply two different system identifiers")
    if request["k"] != "common" and type(request["k"]) is not int:
        raise ValueError("Use a positive integer k or 'common'")


def read_packet(packet, request, allow_demo):
    """Paths are host selected. No evaluable expressions or file names in requests."""
    profile_path = packet / "profile.json"
    profile_bytes = profile_path.read_bytes()
    profile = parse_json(profile_bytes.decode("utf-8"))
    if not isinstance(profile, dict) or profile.get("schema_version") != 1:
        raise ValueError("Expected a version 1 profile")
    if profile.get("data_origin") not in (["observed", "synthetic"] if allow_demo else ["observed"]):
        raise ValueError("Expected observed data. Synthetic examples require --allow-demo")
    for key in ("name", "version"):
        value = profile["benchmark"][key]
        if not isinstance(value, str) or not value.strip() or not value.isprintable():
            raise ValueError("Invalid benchmark identity")
    design = profile["repeat_design"]
    if not isinstance(design, dict) or set(design) != {"stopping", "missing", "order"}:
        raise ValueError("Declare stopping, missing and order in repeat_design")
    csv_path, aggregate = packet / "observations.csv", packet / "aggregates.json"
    if csv_path.exists() == aggregate.exists():
        raise ValueError("Supply exactly one of observations.csv or aggregates.json")
    source = csv_path if csv_path.exists() else aggregate
    source_hash = mt.digest(source)
    if profile.get("source", {}).get("sha256", source_hash) != source_hash:
        raise ValueError("Source SHA256 differs from the frozen input")
    inputs = {"data_sha256": source_hash, "profile_sha256": hashlib.sha256(profile_bytes).hexdigest(),
              "request_sha256": hashlib.sha256(encoded(request)).hexdigest(),
              "code_sha256": {p.name: mt.digest(p) for p in [SCHEMA, *(HERE / (m + ".py") for m in SCRIPT_FILES)]}}
    condition = request["condition"]
    if profile.get("condition", condition) != condition:
        raise ValueError("Requested condition conflicts with the declared condition")
    if source == csv_path:
        mt.require_profile(profile)
        columns = [value for key, value in profile["columns"].items()
                   if key in ("system", "item", "trial", "score", "status")]
        if len(columns) != len(set(columns)):
            raise ValueError("Different response roles must refer to distinct CSV columns")
        column = profile["columns"].get("condition")
        filters = dict(profile.get("filters", {}))
        if column:
            if column in filters and filters[column] != condition:
                raise ValueError("Requested condition conflicts with frozen filters")
            filters[column] = condition
        profile = {**profile, "condition": condition, "filters": filters}
        audit, data = mt.inspect(csv_path, profile)
        if not audit["binary_diagnostics_eligible"]:
            raise ValueError("Cannot compare panel: " + ", ".join(audit["errors"] or audit["warnings"]))
        if not {request["left"], request["right"]} <= {row["system"] for row in data}:
            raise ValueError("Requested system absent from the selected condition")
        del audit["source"]["path"]  # Keep the bundle relocatable.
        mode = "records"
    else:
        if profile.get("condition") != condition or profile.get("filters"):
            raise ValueError("Declare the single aggregate condition without filters")
        if profile.get("score_scale", {}).get("kind") != "binary" or profile.get("complete_matched_tasks") is not True:
            raise ValueError("Aggregates require binary scores and complete_matched_tasks=true")
        if profile.get("resampling", {}).get("unit", "none") != "none" or "item_inventory" in profile:
            raise ValueError("Aggregates do not support inventory checks or resampling")
        mode, audit = "aggregates", None
        data = parse_json(aggregate.read_text(encoding="utf-8"))
    if mt.digest(source) != source_hash:
        raise ValueError("Source changed during calculation")
    return profile, inputs, mode, audit, data


def compute(packet, request, allow_demo=False):
    validate_request(request)
    profile, inputs, mode, audit, data = read_packet(packet, request, allow_demo)
    design = profile["repeat_design"]
    sampling = profile.get("resampling", {})
    results = {}
    for metric in request["metrics"]:
        spec = dict(left=request["left"], right=request["right"], metric=metric, **design)
        k = 1 if metric == "single" else request["k"]
        if k == "common":
            if mode == "records":
                largest = repeats.feasible_k(data, profile, spec)["max_common_k"]
            else:
                largest = min(data["systems"][spec[key]]["repeats"] for key in ("left", "right"))
            if type(largest) is not int or largest > MAX_DEPTHS:
                raise ValueError("For more than 16 depths, name a prespecified integer k")
            depths = range(1, max(1, largest) + 1)
        else:
            depths = [k]
        for depth in depths:
            operation = {**spec, "k": depth}
            result = (repeats.compare(data, profile, operation, draws=sampling.get("draws", 2000),
                                      seed=sampling.get("seed", 17)) if mode == "records"
                      else disclosure.analyze(data, operation))
            results[f"{metric}_{depth}"] = result
    return {"kind": "repeat_question_v1", "benchmark": profile["benchmark"], "data_origin": profile["data_origin"], "inputs": inputs,
            "mode": mode, "request": request, "design": design, "audit": audit,
            "weighting": "equal_common_tasks", "target": "recorded_attempts", "results": results}


def numeric_fields(value, path=()):
    """Enumerate headline numbers by semantic result name, excluding row-level arrays."""
    if type(value) in (int, float):
        yield path, value
    elif isinstance(value, dict):
        for key in sorted(value):
            if key not in {"per_item", "excluded_items", "witnesses", "bootstrap"}:
                yield from numeric_fields(value[key], (*path, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from numeric_fields(item, (*path, str(index)))


def files_for(payload):
    """Create the table and its references exclusively from this operation's result."""
    benchmark_id = payload["benchmark"]["name"]
    raw = artifacts.artifact_bytes(benchmark_id, ["answer_question", payload["inputs"]["request_sha256"]],
                                   encoded(payload).decode())
    identifier = artifacts.artifact_id(raw)
    values, refs = {}, {}
    for path, value in numeric_fields(payload["results"]):
        name = ".".join(path)
        values[name] = value
        refs[name] = {"artifact_id": identifier, "metric_key": "/results/" + "/".join(path)}
    summary = {key:payload[key] for key in ("benchmark", "mode", "design", "request", "data_origin",
                                           "weighting", "target", "inputs")}
    summary.update(benchmark_id=benchmark_id, artifact_id=identifier, verified_metrics=values,
                   metric_sources=refs)
    report = question_report.render(payload).encode("utf-8")
    page = question_report.as_html(report.decode("utf-8")).encode("utf-8")
    summary["report_sha256"] = hashlib.sha256(report).hexdigest()
    summary["html_sha256"] = hashlib.sha256(page).hexdigest()
    return {"question_summary.json": encoded(summary), "report.md": report, "report.html": page,
            f"metric_artifacts/{identifier}.json":raw}


def check_bundle(path, expected):
    for name, content in expected.items():
        if (path / name).read_bytes() != content:
            raise ValueError(f"{name} differs from fresh execution with the supplied request and source")
    summary = parse_json((path / "question_summary.json").read_text(encoding="utf-8"))
    artifacts.check_bindings(summary, lambda ident: artifacts.stored_artifact(
        path / "metric_artifacts", summary["benchmark_id"], ident))
    return summary["artifact_id"]


def run(packet, request, output, *, verify=False, allow_demo=False):
    if not verify and output.exists():
        raise ValueError("Use a fresh output directory, or --verify for an existing run")
    payload = compute(packet, request, allow_demo)
    expected = files_for(payload)
    if verify:
        return check_bundle(output, expected)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        bundle = Path(tmp) / "run"
        (bundle / "metric_artifacts").mkdir(parents=True)
        for name, content in expected.items():
            (bundle / name).write_bytes(content)
        identifier = check_bundle(bundle, expected)
        bundle.rename(output)
    return identifier


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True, help="Trusted profile and one local data file")
    parser.add_argument("--request", type=Path, required=True, help="Independent JSON question, no paths or code")
    parser.add_argument("--output", type=Path, required=True, help="New result directory, or existing with --verify")
    parser.add_argument("--verify", action="store_true", help="Recompute from original inputs and compare delivered bytes")
    parser.add_argument("--allow-demo", action="store_true")
    args = parser.parse_args(argv)
    try:
        request = parse_json(args.request.read_text(encoding="utf-8"))
        ident = run(args.packet, request, args.output, verify=args.verify, allow_demo=args.allow_demo)
    except (KeyError, TypeError, AttributeError, OSError, ValueError, OverflowError) as exc:
        parser.exit(1, f"Question failed: {exc}\n")
    print(json.dumps({"status": "verified" if args.verify else "computed", "artifact_id": ident}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
