#!/usr/bin/env python3
"""Recompute one externally specified future-event comparison on the same tasks."""
from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction
import hashlib
import json
from math import comb
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))

import answer_question as host
from measurement_tools import digest
from metric_artifacts import stdout_values
from validate_audit_summary import parse_json
from verify_question_target import same_fields

SIDES = ("left", "right")


def validate(target):
    keys = {"scope", "condition", "left", "right", "event", "k", "model", "attempts"}
    if not isinstance(target, dict) or set(target) != keys:
        raise ValueError("Future target requires exactly " + ", ".join(sorted(keys)))
    if target["scope"] != "future_attempts" or target["event"] not in ("any", "all"):
        raise ValueError("Choose any or all for future_attempts only")
    if target["model"] not in ("none", "beta_1_1"):
        raise ValueError("Specify none or explicitly adopt beta_1_1")
    if type(target["k"]) is not int:
        raise ValueError("Specify the requested number of future attempts as an integer")
    counts = target["attempts"]
    if (not isinstance(counts, dict) or set(counts) != set(SIDES)
            or any(type(v) is not int or v < 1 for v in counts.values())):
        raise ValueError("Specify positive integer historical attempts per task for left and right")
    # Reuse the host's identifier, event and integer constraints, not a historical estimator.
    request = {key: target[key] for key in (*SIDES, "condition", "k")}
    request["metrics"] = [target["event"]]
    host.validate_request(request)
    prefix = "future" if target["model"] == "beta_1_1" else "unidentified"
    return request, f"{prefix}_{target['event']}_{target['k']}"


def checked_counts(rows, profile, target):
    design = profile["repeat_design"]
    if (design["stopping"] != "fixed" or design["order"] not in ("none", "trial_numeric")
            or design["missing"] not in ("bounds", "exclude", "failure")):
        raise ValueError("Use a declared fixed attempt design and valid ordering and missingness policies")
    if not profile["columns"].get("trial"):
        raise ValueError("Explicit trial identifiers required")
    cells, _, items = host.repeats._group(rows, profile, [target[s] for s in SIDES])
    counts = {}
    for side in SIDES:
        hist = Counter()
        for item in items:
            trials = cells[target[side]].get(item, {})
            if len(trials) != target["attempts"][side] or None in trials.values():
                raise ValueError("Both systems need the declared number of graded trials for every task")
            if design["order"] == "trial_numeric":
                if (any(not t.isascii() or not t.isdecimal() for t in trials)
                        or len(set(map(int, trials))) != len(trials)):
                    raise ValueError("Expected distinct numeric trial identifiers")
            hist[int(sum(trials.values()))] += 1
        counts[side] = hist
    return counts, len(items)


def forecast(hist, n, event, k):
    """Integrate the joint event over Beta(1+s, 1+n-s) for each task."""
    # E[p^k | s] = C(s+k,k) / C(n+k+1,k). For 'any', subtract all-failure mass.
    total = sum(hist.values()) * comb(n + k + 1, k)
    mass = sum(count * comb((s if event == "all" else n - s) + k, k)
               for s, count in hist.items())
    return Fraction(mass if event == "all" else total - mass, total)


def replay(packet, target, *, selection=None, allow_demo=False):
    request, key = validate(target)
    if selection is not None and selection != key:
        raise ValueError(f"Selected result differs from requested {key}")
    profile, inputs, mode, _, rows = host.read_packet(packet, request, allow_demo)
    if mode != "records":
        raise ValueError("Future comparisons require individual trial records")
    counts, size = checked_counts(rows, profile, target)
    # Bind the full prospective question, including model and historical counts.
    del inputs["request_sha256"]
    canonical = json.dumps(target, sort_keys=True, separators=(",", ":")).encode()
    inputs["target_sha256"] = hashlib.sha256(canonical).hexdigest()
    for name in ("verify_future_target.py", "verify_question_target.py"):
        inputs["code_sha256"][name] = digest(HERE / name)
    result = dict(kind="future_comparison_v1", benchmark=profile["benchmark"],
                  data_origin=profile["data_origin"], inputs=inputs, target=target,
                  selection=key, weighting="equal_matched_tasks", design=profile["repeat_design"],
                  coverage=dict(tasks=size, basis="declared_item_inventory" if "item_inventory" in profile
                                else "pair_observed_union"))
    if target["model"] == "none":
        return dict(result, status="unidentified", values=None,
                    reason="Recorded outcomes alone do not determine future success probabilities.")
    estimates = {s: forecast(counts[s], target["attempts"][s], target["event"], target["k"])
                 for s in SIDES}
    estimates["difference_left_minus_right"] = estimates["left"] - estimates["right"]
    return dict(result, status="conditional",
                assumptions="Independent Beta(1,1) priors per system and task. Past and future trials "
                            "are iid Bernoulli conditional on the same rate within each cell.",
                exact={key: str(x) for key, x in estimates.items()},
                values={key: float(x) for key, x in estimates.items()})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True, help="Trusted profile and observations.csv")
    parser.add_argument("--target", type=Path, required=True, help="Host-controlled future comparison")
    parser.add_argument("--selection", help="Optional proposed event key, e.g. future_any_2")
    parser.add_argument("--claim", type=Path, help="Optional full JSON answer for exact comparison")
    parser.add_argument("--allow-demo", action="store_true")
    args = parser.parse_args(argv)
    try:
        target = parse_json(args.target.read_text(encoding="utf-8"))
        result = replay(args.packet, target, selection=args.selection, allow_demo=args.allow_demo)
        if args.claim is not None:
            proposed = stdout_values(args.claim.read_text(encoding="utf-8"))
            if not same_fields(proposed, result):
                raise ValueError("Claim differs from the future target or its evidence")
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except (KeyError, TypeError, AttributeError, OSError, ValueError, RecursionError, ArithmeticError) as exc:
        parser.exit(1, f"Future verification failed: {exc}\n")


if __name__ == "__main__":
    main()
