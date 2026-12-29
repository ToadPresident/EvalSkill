"""Absolute-decision G study of task scores, conditional on the systems studied.

Each row identifies task_id, judge_id, optional system_id, and attempt_id (a
generated output nested within that system/task). An explicit output_id can
stand in for attempt_id and, if supplied, must consistently identify the same
fixed output within its system. Scores are finite numbers. A binary passed
field can supply the score or the decision for a continuous score. To derive
decisions for continuous scores, supply pass_threshold (score >= threshold).

Expected mean squares require a balanced panel with the same tasks and judge
runs in each system. Attempts need equal counts, not globally shared labels.
Each system is a fixed block; mean squares are pooled within systems. Assumes
exchangeable random facets. A separate task×judge interaction permits correlated
judge error across a task's attempts. The residual includes that interaction
and the output×judge interaction (confounded with observation error). Raw
method-of-moments estimates are retained; negative components are set to zero
for variance shares and the absolute D-study coefficient at the observed R,J.
With R=1, task and attempt are confounded; Phi concerns fixed outputs.

The rank bootstrap samples J entire judge columns with replacement, pairing
the same panel for both systems. Scores and generated outputs stay fixed.
Reversals are strict; a tie in the observed ranking has no defined reversal.
"""

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import random
import sys

import numpy as np


def _identifier(value, name):
    if isinstance(value, bool) or not isinstance(value, (str, int)) or value == "":
        raise ValueError(f"{name} must be a nonempty string or integer")
    return str(value)


def _fixed_outputs(traces, threshold):
    outputs = defaultdict(dict)
    explicit_ids = {}
    owners = {}
    for index, row in enumerate(traces):
        if not isinstance(row, dict):
            raise ValueError(f"trace {index} must be an object")
        system = _identifier(row.get("system_id", "default"), "system_id")
        task = _identifier(row.get("task_id"), "task_id")
        judge = _identifier(row.get("judge_id"), "judge_id")
        attempt = _identifier(row.get("attempt_id", row.get("output_id", "1")), "attempt_id")
        key = (system, task, attempt)
        if "output_id" in row:
            output = _identifier(row["output_id"], "output_id")
            if explicit_ids.setdefault(key, output) != output or owners.setdefault((system, output), key) != key:
                raise ValueError("inconsistent output_id across fixed outputs")
        if judge in outputs[key]:
            raise ValueError(f"duplicate rating for system/task/attempt/judge {(*key, judge)}")
        passed = row.get("passed")
        if passed is not None and (not isinstance(passed, (int, float, bool)) or passed not in (0, 1)):
            raise ValueError(f"trace {index}: passed must be boolean or 0/1")
        score = row.get("score", passed)
        if not isinstance(score, (float, int)) or not math.isfinite(score):
            raise ValueError(f"trace {index}: a finite score or binary passed is required")
        outputs[key][judge] = (float(score), None if passed is None else bool(passed))

    # A continuous scale can also contain isolated 0 and 1 values. Infer a
    # binary decision scale only if EVERY observed score is binary.
    binary = all(score in (0, 1) for panel in outputs.values() for score, _ in panel.values())
    for panel in outputs.values():
        for judge, (score, passed) in panel.items():
            if passed is None:
                if threshold is not None:
                    passed = score >= threshold
                elif binary:
                    passed = bool(score)
                panel[judge] = score, passed
    return outputs


def _panel(outputs, systems):
    """Array axes are system, task, nested attempt, judge; preserve paired judge IDs."""
    by_task = defaultdict(list)
    judge_ids = None
    for (system, task, attempt), ratings in sorted(outputs.items()):
        if system not in systems:
            continue
        judges = sorted(ratings)
        if judge_ids is None:
            judge_ids = judges
        if judge_ids != judges:
            return None, "Fixed outputs have different judge panels."
        by_task[system, task].append([ratings[j][0] for j in judges])
    tasks = sorted({task for _, task in by_task})
    if not tasks or not systems:
        return None, "No observed outputs."
    sizes = {len(by_task[s, t]) for s in systems for t in tasks}
    if len(sizes) != 1 or 0 in sizes:
        return None, "Systems must cover the same tasks with equal attempt counts."
    return np.array([[by_task[s, t] for t in tasks] for s in systems]), None


def _variance(panel):
    s, t, r, j = panel.shape
    # System intercepts cancel from every contrast. Removing them up front
    # keeps constant decimal scores exactly constant in the sum of squares.
    panel = panel - panel[:, :1, :1, :1]
    grand = panel.mean(axis=(1, 2, 3), keepdims=True)
    task = panel.mean(axis=(2, 3), keepdims=True)
    judge = panel.mean(axis=(1, 2), keepdims=True)
    task_judge = panel.mean(axis=2, keepdims=True)
    output = panel.mean(axis=3, keepdims=True)

    def ms(effect, repetitions, df):
        return float(np.square(effect).sum() * repetitions / (s * df))

    ms_task = ms(task - grand, r * j, t - 1)
    ms_judge = ms(judge - grand, t * r, j - 1)
    ms_task_judge = ms(task_judge - task - judge + grand, r, (t - 1) * (j - 1))
    raw = {"judge": (ms_judge - ms_task_judge) / (t * r)}
    if r > 1:
        ms_attempt = ms(output - task, j, t * (r - 1))
        ms_error = ms(panel - output - task_judge + task, 1, t * (r - 1) * (j - 1))
        raw.update(task=(ms_task - ms_attempt - ms_task_judge + ms_error) / (r * j),
                   attempt=(ms_attempt - ms_error) / j,
                   task_judge=(ms_task_judge - ms_error) / r, output_judge=ms_error)
        object_term = "task"
    else:
        raw.update(task_plus_attempt=(ms_task - ms_task_judge) / j, output_judge=ms_task_judge)
        object_term = "task_plus_attempt"
    v = {key: max(0.0, value) for key, value in raw.items()}
    residual = v.get("task_judge", 0.0) + v["output_judge"]
    denominator = (v[object_term] + v.get("attempt", 0.0) / r + v["judge"] / j
                   + v.get("task_judge", 0.0) / j + v["output_judge"] / (r * j))
    return {
        "variance_eligible": True,
        "design": {"systems": s, "tasks": t, "attempts_per_task": r, "judges": j},
        "raw_variance_components": raw,
        "variance_components": {"task": v.get("task"), "attempt": v.get("attempt"),
                                "judge": v["judge"], "residual": residual,
                                **({"task_plus_attempt": v[object_term]} if r == 1 else {})},
        "judge_variance_share": v["judge"] / sum(v.values()) if sum(v.values()) else None,
        "reliability_phi": v[object_term] / denominator if denominator else None,
        "phi_object": "task_within_system" if r > 1 else "fixed_output_within_system",
        "variance_note": ("Task and attempt are confounded with one attempt per task." if r == 1
                          else "Pooled within-system expected mean squares."),
    }


def _rank_bootstrap(outputs, systems, draws, seed):
    result = {"rank_flip_prob": None, "compared_systems": systems, "bootstrap_draws": draws,
              "bootstrap_seed": seed}
    if len(systems) != 2:
        return {**result, "rank_note": "Select exactly two observed systems for a pairwise ranking."}
    panel, reason = _panel(outputs, systems)
    if reason or panel.shape[-1] < 2:
        return {**result, "rank_note": reason or "At least two matched judge runs are required."}
    # Pre-aggregate each matched judge's system gap. This is algebraically
    # the same draw as resampling the entire shared judge column of scores.
    gaps = (panel[0] - panel[1]).mean(axis=(0, 1)).tolist()
    observed = math.fsum(gaps)
    tolerance = max(abs(x) for x in gaps) * len(gaps) * 8 * sys.float_info.epsilon
    result["observed_mean_difference"] = observed / len(gaps)
    if abs(observed) <= tolerance:
        return {**result, "rank_note": "Observed system means are tied."}
    rng = random.Random(seed)
    reversals = 0
    for _ in range(draws):
        sampled = math.fsum(rng.choices(gaps, k=len(gaps)))
        if (observed > 0 and sampled < -tolerance) or (observed < 0 and sampled > tolerance):
            reversals += 1
    return {**result, "rank_flip_prob": reversals / draws, "bootstrap_reversals": reversals}


def analyze_g_theory(traces, *, systems=None, pass_threshold=None, n_bootstrap=2000, seed=42):
    """Audit graded outputs. Optional systems selects a pair only for rank_flip_prob."""
    if isinstance(n_bootstrap, bool) or not isinstance(n_bootstrap, int) or n_bootstrap < 1:
        raise ValueError("n_bootstrap must be a positive integer")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")
    if pass_threshold is not None and (not isinstance(pass_threshold, (int, float))
                                       or not math.isfinite(pass_threshold)):
        raise ValueError("pass_threshold must be finite")
    outputs = _fixed_outputs(traces, pass_threshold)
    observed = sorted({s for s, _, _ in outputs})
    pair = observed
    if systems is not None:
        pair = [_identifier(s, "system_id") for s in systems]
        if len(pair) != 2 or len(set(pair)) != 2 or not set(pair).issubset(observed):
            raise ValueError("systems must identify two distinct observed systems")

    counted = 0
    flips = 0
    for ratings in outputs.values():
        statuses = {passed for _, passed in ratings.values()}
        if len(ratings) >= 2 and None not in statuses:
            counted += 1
            flips += len(statuses) > 1
    result = {"n_fixed_outputs": len(outputs), "n_outputs_with_repeated_decisions": counted,
              "flip_count": flips if counted else None, "flip_rate": flips / counted if counted else None}
    panel, reason = _panel(outputs, observed)
    if reason or panel.shape[1] < 2 or panel.shape[3] < 2:
        result.update(variance_eligible=False, variance_components=None, judge_variance_share=None,
                      reliability_phi=None, variance_note=reason or "At least two tasks and judges are required.")
    else:
        result.update(_variance(panel))
    result.update(_rank_bootstrap(outputs, pair, n_bootstrap, seed))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", help="JSONL rows or JSON array; '-' reads stdin")
    parser.add_argument("--systems", nargs=2)
    parser.add_argument("--pass-threshold", type=float)
    parser.add_argument("--n-bootstrap", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    try:
        content = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
        if content.lstrip().startswith("["):
            rows = json.loads(content)
        else:
            rows = [json.loads(line) for line in content.splitlines() if line.strip()]
        result = analyze_g_theory(rows, systems=args.systems, pass_threshold=args.pass_threshold,
                                  n_bootstrap=args.n_bootstrap, seed=args.seed)
        print(json.dumps(result, allow_nan=False, sort_keys=True))
    except (OSError, ValueError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
