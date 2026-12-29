#!/usr/bin/env python3
"""Compare fixed prefix and rotation risk on a complete archive of shared judges."""
import argparse
import csv
from decimal import Decimal, InvalidOperation
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path


def panel(path, left, right):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if len(reader.fieldnames or []) != 4 or set(reader.fieldnames) != {"system", "item", "repeat", "score"}:
            raise ValueError("Expected system,item,repeat,score")
        for row in reader:
            if None in row or any(not v or v != v.strip() for v in row.values()):
                raise ValueError("Require complete, trimmed rows")
            key = row["system"], row["item"], row["repeat"]
            if key in rows:
                raise ValueError("Duplicate system, item and judge")
            value = Decimal(row["score"])
            if not value.is_finite() or not 0 <= value <= 1:
                raise ValueError("Scores must be finite in [0,1]")
            if abs(value.as_tuple().exponent) > 1024:
                raise ValueError("Score precision exceeds 1024 decimal places")
            rows[key] = F(value)
    systems = {s for s, _, _ in rows}
    items = sorted({i for _, i, _ in rows})
    judges = sorted({j for _, _, j in rows})
    if left == right or not {left, right} <= systems:
        raise ValueError("Choose two distinct systems in the archive")
    if min(len(items), len(judges)) < 2 or len(rows) != len(systems)*len(items)*len(judges):
        raise ValueError("Require a complete crossed panel with at least two tasks and two judges")
    digest = sha256()
    for key in sorted(rows):
        digest.update(json.dumps([*key, str(rows[key])]).encode() + b"\n")
    return [[rows[left, i, j] - rows[right, i, j] for j in judges] for i in items], digest.hexdigest()


def calculate(path, left, right, pilot, depth, extra, *, fixed_answers):
    if fixed_answers is not True:
        raise ValueError("Confirm fixed answers across judges")
    table, digest = panel(path, left, right)
    t, r = len(table), len(table[0])
    n = pilot + len(extra)
    if pilot < 1 or not extra or n > t or any(not 1 <= h <= r for h in [depth, *extra]):
        raise ValueError("Require pilot and additional tasks fitting the task and judge counts")
    depths = [depth]*pilot + extra
    means = [sum(row)/r for row in table]
    gap = sum(means)/t
    tasks = sum((m-gap)**2 for m in means)/(t-1)
    z = [[v-m for v in row] for row, m in zip(table, means)]
    ss = sum(v*v for row in z for v in row)
    # Average off-diagonal covariance without forming all pairs of tasks.
    gamma = (sum(sum(col)**2 for col in zip(*z)) - ss)/(t*(t-1)*(r-1))
    residual = ss/(t*(r-1)) - gamma
    cells = sum(F(1, n*n*h) for h in depths)

    def design(rotate):
        weights = [F(0)]*r
        cursor = depth
        for i, h in enumerate(depths):
            start = cursor if rotate and i >= pilot else 0
            for j in range(h):
                weights[(start+j) % r] += F(1, n*h)
            if i >= pilot:
                cursor += h
        w2 = sum(w*w for w in weights)
        mse = tasks*(F(1, n)-F(1, t)) + gamma*(w2-F(1, r)) + residual*(cells-F(1, n*r))
        if mse < 0 or sum(weights) != 1:
            raise ArithmeticError("Invalid finite risk")
        return dict(judge_weights=list(map(float, weights)), judge_weight_sq=float(w2),
                    mse=float(mse), rmse=100*float(mse)**.5), mse, w2

    prefix, a, wa = design(False)
    rotation, b, wb = design(True)
    if b-a != gamma*(wb-wa) or wb > wa:
        raise ArithmeticError("Design identity failed")
    return dict(scope="fixed_archive_random_assignments", panel_sha256=digest,
                left=left, right=right, tasks=t, judges=r, pilot=pilot, pilot_depth=depth,
                extra_depths=extra, fixed_answers=True, sampled_tasks=n, ratings_per_system=sum(depths),
                archive_gap=float(gap), gamma=float(gamma), cell_weight_sq=float(cells),
                prefix=prefix, rotation=rotation, mse_delta=float(b-a),
                rotation_risk="lower" if b < a else "higher" if b > a else "equal",
                rmse_scale=100, limits="Random task and judge permutations, fixed depths, same judges "
                "per task across systems. No conditioning on a realized pilot or prediction of future risk.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", type=Path, required=True)
    p.add_argument("--left", required=True)
    p.add_argument("--right", required=True)
    p.add_argument("--pilot", type=int, required=True)
    p.add_argument("--pilot-depth", type=int, required=True)
    p.add_argument("--depths", required=True, help="Comma-separated depths for subsequent tasks")
    p.add_argument("--fixed-answers", action="store_true", required=True,
                   help="Confirm each system's answer to each task was fixed across judges")
    args = p.parse_args()
    try:
        result = calculate(args.panel, args.left, args.right, args.pilot, args.pilot_depth,
                           [int(v) for v in args.depths.split(",")], fixed_answers=args.fixed_answers)
        print(json.dumps(result, allow_nan=False))
    except (OSError, ValueError, InvalidOperation, csv.Error, ArithmeticError) as exc:
        p.exit(1, f"Judge comparison failed: {exc}\n")


if __name__ == "__main__":
    main()
