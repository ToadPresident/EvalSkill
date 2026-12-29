"""Deterministic checks of benchmark evidence. Accept one JSON object per trace.

Run e.g. python tools/audit_primitives.py T2 --traces traces.jsonl. T5 also
requires --rubric, T6 --intended-use, and T7 --paper-stats (each a JSON file).
Use --output for a file, otherwise JSON is written to stdout. Scores are
normalized to [0,1]. Missing observations must be represented as rows.
"""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import combinations
import json
import math
from pathlib import Path
import random
import shlex
import sys

if __package__:
    from ._rubric_components import check_component_vs_whole, check_rubric_weight_distortion
else:  # Standalone invocation, including a copied skill directory under python -I.
    _here = str(Path(__file__).resolve().parent)
    if _here not in sys.path:
        sys.path.insert(0, _here)
    from _rubric_components import check_component_vs_whole, check_rubric_weight_distortion


def _rows(traces):
    rows = list(traces)
    if not rows or any(not isinstance(row, dict) for row in rows):
        raise ValueError("expected at least one trace object")
    return rows


def _id(row, key):
    value = row.get(key)
    if isinstance(value, bool) or not isinstance(value, (str, int)) or value == "":
        raise ValueError(f"expected a nonempty string or integer {key}")
    return str(value)


def _number(value, name, lower=0, upper=1):
    if not isinstance(value, (int, float)) or not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError(f"{name} must be a finite number in [{lower}, {upper}]")
    return float(value)


def _outcome(row):
    """Return (status, normalized score). Explicit missing status overrides zero fill."""
    value = row.get("score")
    status = row.get("status")
    if status is None:
        if "score" not in row:
            raise ValueError("trace must declare score or status")
        status = "ungraded" if value is None else "graded"
    status = {"pass": "valid_pass", "fail": "valid_fail", "valid": "graded"}.get(status, status)
    if status in ("infra_error", "ungraded"):
        if value is not None and _number(value, "missing score") != 0:
            raise ValueError("missing status conflicts with nonzero score")
        return status, None
    if status not in ("valid_pass", "valid_fail", "graded"):
        raise ValueError(f"unsupported grading status {status!r}")
    if value is None and status != "graded":
        value = int(status == "valid_pass")
    value = _number(value, "score")
    if (status == "valid_pass" and value == 0) or (status == "valid_fail" and value == 1):
        raise ValueError("binary score conflicts with pass/fail status")
    if status == "graded" and value in (0, 1):
        status = "valid_pass" if value else "valid_fail"
    return status, value


def _bootstrap_ci(blocks, seed, draws):
    """Each sampled block contributes its sum and size to the row-weighted mean."""
    if len(blocks) < 2:
        return None
    rng = random.Random(seed)
    estimates = []
    for _ in range(draws):
        sample = rng.choices(blocks, k=len(blocks))
        estimates.append(math.fsum(total for total, _ in sample) / sum(n for _, n in sample))
    estimates.sort()

    def percentile(q):
        at = (draws - 1) * q
        lo, hi = math.floor(at), math.ceil(at)
        return estimates[lo] + (estimates[hi] - estimates[lo]) * (at - lo)

    return [percentile(.025), percentile(.975)]


def check_pseudoreplication(traces, *, draws=2000, seed=42):
    """Contrast task-block and observation bootstraps on the same row-weighted mean.

    For a comparison, provide one pre-paired score_diff (A minus B, [-1,1])
    per measured observation. Otherwise provide a single system's graded scores.
    Repeated task IDs indicate exposure to pseudoreplication; deciding whether
    the paper used the wrong sampling unit requires reading its analysis claim.
    """
    rows = _rows(traces)
    if isinstance(draws, bool) or not isinstance(draws, int) or draws < 100:
        raise ValueError("draws must be an integer >= 100")
    if len({row.get("system_id") for row in rows}) > 1:
        raise ValueError("select one system, or pair systems explicitly into score_diff rows")
    difference = "score_diff" in rows[0]
    groups = defaultdict(list)
    for row in rows:
        if difference != ("score_diff" in row):
            raise ValueError("score_diff must be present on every comparison row")
        if difference:
            val = _number(row["score_diff"], "score_diff", -1, 1)
        else:
            _, val = _outcome(row)
            if val is None:
                raise ValueError("T1 requires graded rows; report exclusions with T2")
        groups[_id(row, "task_id")].append(val)
    values = sorted(v for group in groups.values() for v in group)
    blocks = [(math.fsum(groups[key]), len(groups[key])) for key in sorted(groups)]
    cluster = _bootstrap_ci(blocks, seed, draws)
    # Use the same order/stream for both estimates on independent (singleton) tasks.
    naive_blocks = blocks if len(groups) == len(rows) else [(v, 1) for v in values]
    naive = _bootstrap_ci(naive_blocks, seed, draws)
    return {
        "n_total_observations": len(rows), "n_unique_tasks": len(groups),
        "repeated_tasks_present": len(rows) > len(groups),
        "estimand": "row_weighted_mean_paired_difference" if difference else "row_weighted_mean_score",
        "estimate": math.fsum(values) / len(rows),
        "draws": draws, "seed": seed, "cluster_ci": cluster, "naive_ci": naive,
        "cluster_ci_contains_zero": cluster[0] <= 0 <= cluster[1] if cluster else None,
        "naive_ci_contains_zero": naive[0] <= 0 <= naive[1] if naive else None,
    }


def _missing_summary(rows):
    outcomes = [_outcome(row) for row in rows]
    scores = [val for _, val in outcomes if val is not None]
    counts = Counter(status for status, _ in outcomes)
    total = math.fsum(scores)
    n = len(rows)
    missing = n - len(scores)
    return {
        "n_total_observations": n, "n_valid": len(scores), "n_missing": missing,
        "status_counts": {key: counts[key] for key in ("valid_pass", "valid_fail", "graded", "infra_error", "ungraded")},
        "missing_rate": missing / n, "raw_mean": total / n,
        "valid_subset_mean": total / len(scores) if scores else None,
        "manski_bounds": [total / n, (total + missing) / n],
    }


def check_missing_as_failure(traces, *, system_id=None, pooled=False, require_scope=False):
    """Compute coverage on the named system or over all supplied attempts.

    Historical callers can omit selection to see all rows and by-system
    breakdowns. A scoped execution emits one set of metrics. Absence of an
    attempted row from the input cannot be detected by this primitive.
    """
    rows = _rows(traces)
    if type(pooled) is not bool or (system_id is not None and pooled):
        raise ValueError("Choose one T2 system_id or pooled=true")
    groups = defaultdict(list)
    if any("system_id" in row for row in rows):
        for row in rows:
            groups[_id(row, "system_id")].append(row)
    if system_id is not None:
        if not isinstance(system_id, str) or not system_id.strip() or system_id not in groups:
            raise ValueError(f"Unknown T2 system_id {system_id!r}; observed IDs: {sorted(groups)}")
        selected, kind = groups[system_id], "system"
    else:
        if require_scope and not pooled and len(groups) > 1:
            raise ValueError(f"T2 spans multiple systems {sorted(groups)}; specify system_id or pooled=true")
        selected, kind = rows, "pooled" if pooled else "all_supplied_rows"
    result = _missing_summary(selected)
    result["cohort"] = {
        "kind": kind, "system_id": system_id, "n_observations": len(selected),
        "n_graded": result["n_valid"],
        "denominators": {
            "missing_rate": "supplied attempts in the selected cohort",
            "raw_mean": "supplied attempts in the selected cohort; missing grades count as zero",
            "valid_subset_mean": "graded attempts in the selected cohort",
        },
    }
    if kind == "all_supplied_rows" and groups:
        result["by_system"] = {key: _missing_summary(groups[key]) for key in sorted(groups)}
    return result


def verify_t2_output(traces, recorded, *, system_id=None, pooled=False):
    """Recompute for an independently supplied claim scope before accepting its numbers."""
    if system_id is None and not pooled:
        raise ValueError("T2 verification requires the claim's system_id or an explicit pooled scope")
    expected = check_missing_as_failure(traces, system_id=system_id, pooled=pooled)
    if not isinstance(recorded, dict) or recorded.get("cohort") != expected["cohort"]:
        raise ValueError("T2 cohort differs from the declared claim population or denominators")
    # JSON string equality also distinguishes numeric values from true/false.
    if json.dumps(recorded, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True, allow_nan=False):
        raise ValueError("T2 output differs from the recomputed values for the declared cohort")


def _duplicates(rows):
    """Match exact rows, reused trace IDs, or explicit repeated measurement keys."""
    seen_rows, seen_ids, seen_keys = set(), set(), set()
    duplicates = []
    for i, row in enumerate(rows, 1):
        reasons = []
        contents = json.dumps(row, sort_keys=True, allow_nan=False, separators=(",", ":"))
        if contents in seen_rows:
            reasons.append("identical_row")
        seen_rows.add(contents)
        if "trace_id" in row:
            trace_id = _id(row, "trace_id")
            if trace_id in seen_ids:
                reasons.append("reused_trace_id")
            seen_ids.add(trace_id)
        if any(row.get(k) is not None for k in ("attempt_id", "trial_id", "judge_id", "judge_run_id")):
            fields = ("task_id", "system_id", "model_id", "condition", "version", "subset", "split",
                      "attempt_id", "trial_id", "output_id", "judge_id", "judge_run_id", "component_id")
            key = tuple(row.get(k) for k in fields)
            if key in seen_keys:
                reasons.append("reused_measurement_key")
            seen_keys.add(key)
        if reasons:
            duplicates.append({"row": i, "trace_id": row.get("trace_id"), "reasons": reasons})
    return duplicates


def _pass_status(row, status, score):
    if score is None:
        return None
    value = row.get("passed")
    if value is not None:
        if not (isinstance(value, (bool, int)) and value in (0, 1)):
            raise ValueError("passed must be a boolean or 0/1")
        if status in ("valid_pass", "valid_fail") and bool(value) != (status == "valid_pass"):
            raise ValueError("passed conflicts with grading status")
        return bool(value)
    if status in ("valid_pass", "valid_fail"):
        return status == "valid_pass"
    return None  # A fractional score alone supplies no pass threshold.


def check_paper_vs_trace_reconciliation(paper_stats, traces):
    """Compare normalized paper statistics against observed rows (including duplicates).

    n_tasks counts distinct task IDs, mean_score averages graded rows, pass_count
    counts passing graded rows. Supply passed for fractional scores unless the
    status declares pass/fail. Compare relative error to the absolute paper
    claim with a strict 0.5% threshold; any difference from a zero claim counts.
    claimed_vs_actual_diff is absolute mean-score difference on the [0,1] scale.
    """
    rows = _rows(traces)
    if not isinstance(paper_stats, dict) or not any(k in paper_stats for k in ("n_tasks", "mean_score", "pass_count")):
        raise ValueError("paper_stats must declare n_tasks, mean_score or pass_count")
    scores, passes = [], []
    for row in rows:
        status, score = _outcome(row)
        if score is not None:
            scores.append(Decimal(str(score)))
            passes.append(_pass_status(row, status, score))
    actual = {
        "n_tasks": len({_id(row, "task_id") for row in rows}),
        "mean_score": sum(scores) / len(scores) if scores else None,
        "pass_count": sum(passes) if passes and None not in passes else None,
    }
    diffs = {}
    for field, recomputed in actual.items():
        if field not in paper_stats:
            continue
        claim = paper_stats[field]
        if field == "mean_score":
            _number(claim, field)
        elif type(claim) is not int or claim < 0:
            raise ValueError(f"claimed {field} must be a nonnegative integer")
        claimed = Decimal(str(claim))
        delta = Decimal(recomputed) - claimed if recomputed is not None else None
        relative = abs(delta / claimed) if delta is not None and claimed else None
        diffs[field] = {
            "claimed": claim,
            "actual_minus_claimed": float(delta) if delta is not None else None,
            "absolute_relative_error": float(relative) if relative is not None else None,
            "discrepancy": abs(delta) > abs(claimed) * Decimal("0.005") if delta is not None else None,
        }
    duplicates = _duplicates(rows)
    flags = [d["discrepancy"] for d in diffs.values()]
    mean_delta = diffs.get("mean_score", {}).get("actual_minus_claimed")
    return {
        "recomputed_n_tasks": actual["n_tasks"],
        "recomputed_mean": float(actual["mean_score"]) if scores else None,
        "recomputed_pass_count": actual["pass_count"],
        "n_rows": len(rows), "n_graded": len(scores), "differences": diffs,
        "claimed_vs_actual_diff": abs(mean_delta) if mean_delta is not None else None,
        "duplicate_count": len(duplicates), "duplicate_rows": duplicates,
        "flagged": True if duplicates or any(flags) else (None if None in flags else False),
    }


def _reference_path(value):
    path = Path(str(value))
    names = ("reference", "reference_solution", "answer_key", "gold_answer")
    return any(part in names for part in (*path.parts[:-1], path.stem))


def _command_event(command):
    """Recognize a single recorded invocation; never evaluate shell expressions."""
    tokens = shlex.split(command) if isinstance(command, str) else command
    if not isinstance(tokens, list) or not tokens or not all(isinstance(t, str) for t in tokens):
        return False, False, False
    if any(any(c in t for c in "|;&<>$`") for t in tokens):
        return False, False, False
    executable = Path(tokens[0]).name
    if executable in ("cat", "head", "tail"):
        return False, any(_reference_path(t) for t in tokens[1:] if not t.startswith("-")), True
    if executable in ("python", "python3") and len(tokens) >= 2:
        executable = Path(tokens[1]).name
    if executable in ("solver", "solver.py"):
        # Running a known solver alone does not reveal which files it read.
        return True, False, True
    return False, False, False


def _log_event(event):
    """Parse canonical action events (or their tokenized string equivalents)."""
    if isinstance(event, str):
        tokens = shlex.split(event)
        if not tokens:
            return False, False, False
        event = {"action": tokens[0], "path": tokens[-1] if len(tokens) > 1 else "",
                 "command": tokens[1:]}
        if tokens[0] in ("cat", "head", "tail", "python", "python3", "solver", "solver.py"):
            return _command_event(tokens)
    if not isinstance(event, dict):
        raise ValueError("log events must be strings or objects")
    action = event.get("action")
    if not isinstance(action, str):
        return False, False, False
    action = action.lower().replace("-", "_")
    if event.get("executed", True) is False:
        return False, False, True
    if action in ("read_reference", "read_reference_file"):
        return False, True, True
    if action == "run_solver":
        return True, False, True
    if action in ("read", "read_file"):
        reference = event.get("role") in ("reference", "answer_key") or _reference_path(event.get("path", ""))
        return False, reference, True
    if action in ("exec", "run_command"):
        return _command_event(event.get("command"))
    # These actions have a defined non-solver meaning. Unknown actions cannot
    # establish whether a solver was run or whether a reference was consulted.
    known = action in ("skip_solver", "solver_skipped", "write_output", "write_file", "submit",
                       "grade", "start", "finish", "format", "load_input")
    return False, False, known


def check_shortcut_and_overlap(traces):
    """Check solver/reference evidence and shared item identities by split.

    execution_log is a complete sequence of canonical events by default. Set
    execution_log_complete=false for sampled logs; missing/unknown logs are
    indeterminate unless they directly show a shortcut. Recognized events
    include run_solver, skip_solver, read_reference, and read_file with path
    or role. subset (or split) labels membership; item identity is overlap_id
    (when declared across all split rows), otherwise task_id. For each pair
    report Jaccard and overlap coefficient; subset_overlap_ratio is the
    maximum intersection/min(size) across pairs.
    """
    rows = _rows(traces)
    subsets = defaultdict(set)
    split_rows = [row for row in rows if row.get("subset", row.get("split")) is not None]
    id_field = "overlap_id" if any("overlap_id" in row for row in split_rows) else "task_id"
    for row in split_rows:
        key = "subset" if row.get("subset") is not None else "split"
        subsets[_id(row, key)].add(_id(row, id_field))
    inspections = []
    for i, row in enumerate(rows, 1):
        log = row.get("execution_log")
        complete = row.get("execution_log_complete", True)
        if not isinstance(complete, bool):
            raise ValueError("execution_log_complete must be boolean")
        if isinstance(log, str):
            log = log.splitlines()
        if log is not None and not isinstance(log, list):
            raise ValueError("execution_log must be an event list or one event per line")
        events = [_log_event(ev) for ev in (log or [])]
        solver = any(ev[0] for ev in events)
        reference = any(ev[1] for ev in events)
        covered = log is not None and complete and all(ev[2] for ev in events)
        missing_solver = False if solver else (True if covered else None)
        shortcut = True if reference or missing_solver else (False if covered else None)
        inspections.append({"row": i, "trace_id": row.get("trace_id"),
                            "missing_solver": missing_solver, "reference_read_observed": reference,
                            "shortcut": shortcut})
    pairs = []
    for left, right in combinations(sorted(subsets), 2):
        a, b = subsets[left], subsets[right]
        n = len(a & b)
        pairs.append({"left": left, "right": right, "n_left": len(a), "n_right": len(b),
                      "intersection_size": n, "jaccard": n / len(a | b),
                      "overlap_ratio": n / min(len(a), len(b))})
    assessed = sum(row["shortcut"] is not None for row in inspections)
    count = sum(row["shortcut"] is True for row in inspections)
    return {
        "n_logs_assessed": assessed, "n_logs_indeterminate": len(rows) - assessed,
        "shortcut_count": count, "shortcut_rate": count / assessed if assessed else None,
        "log_checks": inspections, "n_rows_with_subset": len(split_rows), "subset_pairs": pairs,
        "subset_overlap_ratio": max((p["overlap_ratio"] for p in pairs), default=None),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", type=str.upper, choices=("T1", "T2", "T5", "T6", "T7", "T8"))
    parser.add_argument("--traces", required=True, type=Path, help="JSONL trace file")
    for option in ("rubric", "intended-use", "paper-stats", "output"):
        parser.add_argument(f"--{option}", type=Path)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--system-id", help="T2: evaluate the system specified in the claim")
    selection.add_argument("--pooled", action="store_true", help="T2: explicitly pool all supplied attempts")
    parser.add_argument("--verify-output", type=Path, help="T2: check a prior result against this independent selection")
    args = parser.parse_args(argv)
    try:
        if args.check != "T2" and (args.system_id is not None or args.pooled or args.verify_output):
            raise ValueError("Cohort selection and verification are supported only for T2")
        if args.verify_output and args.output:
            raise ValueError("Verification reads an existing result; do not supply --output")
        with args.traces.open(encoding="utf-8") as source:
            rows = [json.loads(line) for line in source if line.strip()]
        def load(path, option):
            if path is None:
                raise ValueError(f"{args.check} requires --{option}")
            return json.loads(path.read_text(encoding="utf-8"))
        if args.verify_output:
            verify_t2_output(rows, json.loads(args.verify_output.read_text(encoding="utf-8")),
                             system_id=args.system_id, pooled=args.pooled)
            print("Verified T2 cohort, denominators and recomputed values.")
            return
        checks = {
            "T1": lambda: check_pseudoreplication(rows),
            "T2": lambda: check_missing_as_failure(rows, system_id=args.system_id, pooled=args.pooled),
            "T5": lambda: check_rubric_weight_distortion(load(args.rubric, "rubric"), rows),
            "T6": lambda: check_component_vs_whole(rows, load(args.intended_use, "intended-use")),
            "T7": lambda: check_paper_vs_trace_reconciliation(load(args.paper_stats, "paper-stats"), rows),
            "T8": lambda: check_shortcut_and_overlap(rows),
        }
        out = json.dumps(checks[args.check](), indent=2, sort_keys=True, allow_nan=False) + "\n"
        if args.output:
            args.output.write_text(out, encoding="utf-8")
        else:
            print(out, end="")
    except (ValueError, OSError, TypeError) as exc:
        parser.exit(2, f"audit failed: {exc}\n")


if __name__ == "__main__":
    main()
