"""Validate a serialized audit against the installed skill's summary schema."""

import argparse
import json
import math
from decimal import Decimal
from pathlib import Path


SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schema" / "audit_summary.schema.json"


def unique_object(pairs):
    obj = {}
    for name, value in pairs:
        if name in obj:
            raise ValueError(f"duplicate key {name!r}")
        obj[name] = value
    return obj


def finite_float(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError(f"non-finite number {token!r}")
    return value


def parse_json(text):
    return json.loads(text, object_pairs_hook=unique_object,
                      parse_float=finite_float, parse_constant=finite_float)


def archive_schema(schema):
    """Original shape-only scoring remains available for immutable historical runs."""
    return {key: value for key, value in schema.items() if key != "allOf"}


def main():
    from metric_artifacts import check_bindings, stored_artifact, tool_artifacts
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--artifacts", type=Path, help="Directory of captured measurement outputs (default: metric_artifacts next to summary)")
    source.add_argument("--tool-log", type=Path, help="Native harness tools.jsonl, next to its case.json")
    source.add_argument("--archive-structure-only", action="store_true", help="Read a historical summary without certifying its numbers")
    args = parser.parse_args()
    try:
        raw = args.summary.read_text(encoding="utf-8")
        parse_json(raw)  # Reject duplicate keys and non-finite values before exact-decimal comparison.
        summary = json.loads(raw, parse_float=Decimal)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Invalid audit summary: {exc}\n")
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        parser.exit(1, "Validation requires jsonschema>=4.18 on the trusted host. Validation did not run.\n")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    if args.archive_structure_only:
        schema = archive_schema(schema)
    for error in Draft202012Validator(schema).iter_errors(summary):
        parser.exit(1, f"{error.json_path}: {error.message}\n")
    if args.archive_structure_only:
        print("Historical structure valid; measurement outputs were not checked.")
        return
    try:
        benchmark_id = summary["benchmark_id"]
        if args.tool_log:
            case = parse_json((args.tool_log.parent / "case.json").read_text(encoding="utf-8"))
            if benchmark_id != case["benchmark_id"]:
                raise ValueError("Tool log belongs to a different benchmark")
            events = [parse_json(line) for line in args.tool_log.read_text(encoding="utf-8").splitlines()]
            check_bindings(summary, tool_artifacts(events).__getitem__)
        else:
            directory = args.artifacts or args.summary.parent / "metric_artifacts"
            check_bindings(summary, lambda key: stored_artifact(directory, benchmark_id, key))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Metric binding failed: {exc}\n")
    print(f"Audit structure valid; checked {len(summary['verified_metrics'])} executed metric bindings.")


if __name__ == "__main__":
    main()
