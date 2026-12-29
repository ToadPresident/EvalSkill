#!/usr/bin/env python3
"""Replay a comparison bundle and bind one answer to an independently fixed target."""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import answer_question as host
from metric_artifacts import stdout_values
from validate_audit_summary import parse_json


def target_key(target, request):
    """The caller supplies a trusted, single-row target separately from the answer."""
    fields = {"scope", "mode", "condition", "left", "right", "metric", "k"}
    if not isinstance(target, dict) or set(target) != fields:
        raise ValueError("Target requires exactly " + ", ".join(sorted(fields)))
    if target["scope"] != "recorded_attempts":
        raise ValueError("This evidence supports recorded attempts only")
    if target["mode"] not in ("records", "aggregates"):
        raise ValueError("Specify records or aggregates")
    if any(target[field] != request[field] for field in ("condition", "left", "right")):
        raise ValueError("Condition or ordered systems differ from the fixed request")
    k, metric = target["k"], target["metric"]
    if type(k) is not int or not 1 <= k <= 1024:
        raise ValueError("Choose one positive integer depth in the question schema")
    if metric not in request["metrics"]:
        raise ValueError("Target metric absent from the fixed request")
    depth = 1 if metric == "single" else request["k"]
    if depth != "common" and depth != k:
        raise ValueError("Target depth differs from the fixed request")
    return f"{metric}_{k}"


def replay(packet, request, output, target, *, selection=None, allow_demo=False):
    host.validate_request(request)
    key = target_key(target, request)
    if selection is not None and selection != key:
        raise ValueError(f"Selected comparison differs from requested {key}")
    # Use the same recomputation, byte comparisons and pointer checks as --verify.
    # Read the selected result from that recomputation, never from a model's summary.
    payload = host.compute(packet, request, allow_demo)
    identifier = host.check_bundle(output, host.files_for(payload))
    if payload["mode"] != target["mode"] or payload["target"] != target["scope"]:
        raise ValueError("Evidence mode or scope differs from the fixed target")
    if key not in payload["results"]:
        raise ValueError("Target depth absent from the executed table")
    row = payload["results"][key]
    if row["status"] == "unavailable":
        raise ValueError(f"Requested comparison is unavailable: {row['reason']}")
    if payload["mode"] == "records":
        cov = row["coverage"]
        used, total, basis = cov["common_items"], cov["total_items"], cov["basis"]
        bounds = row["bounds"]
    else:
        used = total = row["tasks"]
        basis = "declared_complete_matched_tasks"
        bounds = {label: [row[field]["lower"], row[field]["upper"]] for label, field in (
            ("left", "left"), ("right", "right"), ("difference_left_minus_right", "difference"))}
    return dict(artifact_id=identifier, result_pointer=f"/results/{key}",
                benchmark=payload["benchmark"], data_origin=payload["data_origin"],
                target=target, design=payload["design"], weighting=payload["weighting"],
                coverage=dict(eligible=used, total=total, basis=basis),
                status=row["status"], bounds=bounds)


def same_fields(actual, expected):
    """Reject extra keys, booleans posing as counts, and rounded decimal claims."""
    if isinstance(expected, dict):
        return (isinstance(actual, dict) and actual.keys() == expected.keys()
                and all(same_fields(actual[k], v) for k, v in expected.items()))
    if isinstance(expected, list):
        return (isinstance(actual, list) and len(actual) == len(expected)
                and all(same_fields(a, e) for a, e in zip(actual, expected)))
    if isinstance(expected, float):
        return type(actual) in (int, Decimal) and actual == Decimal(str(expected))
    return type(actual) is type(expected) and actual == expected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--request", type=Path, required=True, help="Original table request")
    parser.add_argument("--output", type=Path, required=True, help="Existing answer_question bundle")
    parser.add_argument("--target", type=Path, required=True, help="Host-controlled comparison target")
    parser.add_argument("--selection", help="Optional proposed row key, e.g. all_2")
    parser.add_argument("--claim", type=Path, help="Optional proposed structured answer to compare in full")
    parser.add_argument("--allow-demo", action="store_true")
    args = parser.parse_args(argv)
    try:
        request = parse_json(args.request.read_text(encoding="utf-8"))
        target = parse_json(args.target.read_text(encoding="utf-8"))
        result = replay(args.packet, request, args.output, target,
                        selection=args.selection, allow_demo=args.allow_demo)
        if args.claim is not None:
            proposed = stdout_values(args.claim.read_text(encoding="utf-8"))
            if not same_fields(proposed, result):
                raise ValueError("Claim differs from the selected comparison or its evidence")
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except (KeyError, TypeError, AttributeError, OSError, ValueError, OverflowError,
            RecursionError, ArithmeticError) as exc:
        parser.exit(1, f"Target verification failed: {exc}\n")


if __name__ == "__main__":
    main()
