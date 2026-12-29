"""Recompute configuration-level IRT on one frozen CORE-Bench attempts export.

Run from any directory with a CSV, an output JSON path, and --cohort main|repeat.
The frozen exports have 26×39×1 and 7×39×5 configuration/task/attempt
panels, respectively. The two panels are analyzed separately.
"""

import argparse
import csv
import hashlib
import io
import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evalskill.core.tools.irt_diagnostics import fit_irt


# Configuration panels in the project's frozen attempts exports.
COHORT_SHAPES = {"main": (26, 39, 1), "repeat": (7, 39, 5)}
FIELDS = {"config_id", "task_id", "repeat_id", "successful"}


def check_cohort(source, cohort):
    raw = source.read_bytes()
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    columns = reader.fieldnames or []
    if len(set(columns)) != len(columns) or not FIELDS.issubset(columns):
        raise ValueError("Expected unique headers including " + ", ".join(sorted(FIELDS)))

    scores = {}
    pass_count = 0
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"Malformed CSV at line {reader.line_num}")
        system, task = row["config_id"], row["task_id"]
        if any(not value or value != value.strip() for value in (system, task)):
            raise ValueError(f"Missing or ambiguous observation ID at line {reader.line_num}")
        repeat = row["repeat_id"]
        if not repeat.isascii() or not repeat.isdecimal() or str(int(repeat)) != repeat:
            raise ValueError(f"Invalid repeat_id at line {reader.line_num}")
        if row["successful"] not in ("0", "1"):
            raise ValueError(f"Expected binary successful at line {reader.line_num}")
        key = (system, task, int(repeat))
        if key in scores:
            raise ValueError(f"Duplicate configuration/task/repeat key at line {reader.line_num}")
        scores[key] = int(row["successful"])
        pass_count += scores[key]

    systems = sorted({key[0] for key in scores})
    tasks = sorted({key[1] for key in scores})
    repeats = sorted({key[2] for key in scores})
    m, n, r = COHORT_SHAPES[cohort]
    if (len(systems), len(tasks), len(repeats)) != (m, n, r):
        raise ValueError(f"{cohort} expects {m} configurations, {n} tasks, {r} repeats")
    if repeats != list(range(r)) or len(scores) != m * n * r:
        raise ValueError(f"Incomplete Cartesian panel or unexpected repeat IDs for {cohort}")

    responses = [
        [scores[system, task, 0] if r == 1 else [scores[system, task, k] for k in repeats]
         for task in tasks]
        for system in systems
    ]
    diagnostics = fit_irt(responses, model_ids=systems, item_ids=tasks, top_k=5)
    if diagnostics["irt_eligible"] != (m >= 10 and n >= 15):
        raise ValueError("IRT eligibility disagrees with the cohort dimensions")
    return {
        "benchmark": "CORE-Bench",
        "cohort": cohort,
        "source_file": source.name,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "unit": "system configuration (model, scaffold and settings)",
        "outcome": "observed binary whole-task successful",
        "scope": "Inference is restricted to the observed configuration and task panel.",
        "n_configurations": m,
        "n_tasks": n,
        "n_repeats": r,
        "n_observations": len(scores),
        "n_pass": pass_count,
        "n_fail": len(scores) - pass_count,
        "observed_pass_rate": pass_count / len(scores),
        "top_k_requested": 5,
        "diagnostics": diagnostics,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Frozen attempts.csv")
    parser.add_argument("output", type=Path, help="JSON diagnostic output")
    parser.add_argument("--cohort", choices=COHORT_SHAPES, required=True)
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("Source and output must use separate paths")
    try:
        result = check_cohort(args.source, args.cohort)
        serialized = json.dumps(result, indent=2, allow_nan=False) + "\n"
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.output.parent,
                                delete=False) as temporary:
            temporary.write(serialized)
        Path(temporary.name).replace(args.output)
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(1, f"CORE-Bench check failed: {exc}\n")


if __name__ == "__main__":
    main()
