#!/usr/bin/env python3
"""Plan a finite benchmark comparison from a balanced pilot, without target scores."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))

from answer_question import SCRIPT_FILES, check_bundle, numeric_fields
import design_report
import design_study
import metric_artifacts
from validate_audit_summary import parse_json


def encode(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def _text(x):
    return isinstance(x, str) and bool(x) and x.isprintable() and x.strip() == x


def _number(x):
    return type(x) in (int, float) and math.isfinite(x)


def validate(profile, data, request, allow_demo):
    if (not isinstance(request, dict) or set(request) != {"kind", "budget", "setup", "unit"}
            or request["kind"] != "design" or len(encode(request)) > 8192):
        raise ValueError("Expected a design request with budget, setup and unit")
    if any(type(request[k]) is not int or request[k] < minimum
           for k, minimum in (("budget", 1), ("setup", 0), ("unit", 1))):
        raise ValueError("Use positive integer budget and unit, and nonnegative integer setup")
    if request["budget"] < 2 * (request["setup"] + request["unit"]):
        raise ValueError("Budget must cover at least two target tasks per system")
    keys = {"schema_version", "kind", "benchmark", "context", "source", "data_origin", "observations_sha256",
            "score_scale", "design", "target_tasks", "target_depth"}
    if (not isinstance(profile, dict) or set(profile) != keys or profile["kind"] != "design"
            or type(profile["schema_version"]) is not int or profile["schema_version"] != 1):
        raise ValueError("Expected an exact version 1 design profile")
    b = profile["benchmark"]
    if not isinstance(b, dict) or set(b) != {"name", "version"} or not all(map(_text, b.values())):
        raise ValueError("Invalid benchmark name or version")
    if not _text(profile["context"]) or not _text(profile["source"]):
        raise ValueError("Specify the pilot source and comparison context")
    if profile["data_origin"] != "observed" and not (allow_demo and profile["data_origin"] == "synthetic"):
        raise ValueError("Observed pilot required. Use --allow-demo for a declared synthetic example")
    if sha256(data).hexdigest() != profile["observations_sha256"]:
        raise ValueError("Pilot fingerprint differs from the frozen observations")
    if profile["design"] not in ("nested", "crossed"):
        raise ValueError("Select nested runs or crossed judges")
    if any(type(profile[k]) is not int or profile[k] < limit for k, limit in (("target_tasks", 2), ("target_depth", 1))):
        raise ValueError("Specify at least two target tasks and positive target depth")
    scale = profile["score_scale"]
    if (not isinstance(scale, dict) or set(scale) != {"min", "max"} or not all(map(_number, scale.values()))
            or scale["min"] >= scale["max"] or not math.isfinite(scale["max"] - scale["min"])):
        raise ValueError("Invalid finite score scale")


def panel(rows, design, scale):
    """A run ID is local to its cell. A judge ID refers to the same column across cells."""
    import numpy as np

    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty list of pilot observations")
    cells, systems, items = {}, set(), set()
    low, high = scale["min"], scale["max"]
    for index, row in enumerate(rows):
        if (not isinstance(row, dict) or set(row) != {"system", "item", "repeat", "score"}
                or not all(_text(row[k]) for k in ("system", "item", "repeat"))):
            raise ValueError(f"Invalid pilot row or identity at index {index}")
        s, i, r, x = (row[k] for k in ("system", "item", "repeat", "score"))
        if not _number(x) or not low <= x <= high:
            raise ValueError(f"Missing or out-of-scale pilot score at index {index}")
        cell = cells.setdefault((s, i), {})
        if r in cell:
            raise ValueError(f"Duplicate system, item and repeat at index {index}")
        cell[r] = (x - low) / (high - low)
        systems.add(s)
        items.add(i)
    first = next(iter(cells.values()))
    if (min(len(systems), len(items), len(first)) < 2 or len(cells) != len(systems) * len(items)
            or any(len(c) != len(first) for c in cells.values())):
        raise ValueError("Balanced pilot required with at least two systems, items and repeats")
    if len({" ".join(s.split()) for s in systems}) != len(systems):
        raise ValueError("System labels collide in the rendered report")
    if design == "crossed" and any(c.keys() != first.keys() for c in cells.values()):
        raise ValueError("Crossed designs require the same judges on every item and system")
    names, tasks = sorted(systems), sorted(items)
    scores = np.array([[[cells[s, i][r] for r in sorted(cells[s, i])] for i in tasks] for s in names])
    return names, scores


def compute(packet, request, allow_demo=False):
    profile_bytes = (packet / "profile.json").read_bytes()
    data = (packet / "observations.json").read_bytes()
    profile = parse_json(profile_bytes.decode())
    validate(profile, data, request, allow_demo)
    systems, scores = panel(parse_json(data.decode()), profile["design"], profile["score_scale"])
    result = design_study.plan(scores, profile["design"], profile["target_tasks"], profile["target_depth"],
                               request["budget"], request["setup"], request["unit"])
    code = (*SCRIPT_FILES, "plan_measurement", "design_study", "design_report")
    inputs = {k: profile[k] for k in ("design", "target_tasks", "target_depth", "observations_sha256")}
    inputs.update(profile_sha256=sha256(profile_bytes).hexdigest(), request_sha256=sha256(encode(request)).hexdigest(),
                  pilot_shape=list(scores.shape),
                  scripts={name: sha256((HERE / (name + ".py")).read_bytes()).hexdigest() for name in code})
    return dict(kind="design_study_v1", inputs=inputs, benchmark=profile["benchmark"], context=profile["context"],
                source=profile["source"], data_origin=profile["data_origin"], score_scale=profile["score_scale"],
                systems=systems, request=request, results={"design": result})


def files_for(payload):
    benchmark = payload["benchmark"]["name"]
    command = ["plan_measurement", payload["inputs"]["request_sha256"]]
    raw = metric_artifacts.artifact_bytes(benchmark, command, encode(payload).decode())
    identifier = metric_artifacts.artifact_id(raw)
    summary = {k: v for k, v in payload.items() if k != "results"}
    values, refs = {}, {}
    for path, value in numeric_fields(payload["results"]):
        key = ".".join(path)
        values[key] = value
        refs[key] = dict(artifact_id=identifier, metric_key="/results/" + "/".join(path))
    report, page = design_report.render(payload)
    files = {"report.md": report.encode(), "report.html": page.encode(), f"metric_artifacts/{identifier}.json": raw}
    summary.update(benchmark_id=benchmark, artifact_id=identifier, status=payload["results"]["design"]["status"],
                   verified_metrics=values, metric_sources=refs,
                   files_sha256={k: sha256(v).hexdigest() for k, v in files.items()})
    files["question_summary.json"] = encode(summary)
    return files


def run(packet, request, output, *, verify=False, allow_demo=False):
    if not verify and output.exists():
        raise ValueError("Use a fresh output directory, or --verify for an existing run")
    files = files_for(compute(packet, request, allow_demo))
    if verify:
        return check_bundle(output, files)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        bundle = Path(tmp) / "run"
        (bundle / "metric_artifacts").mkdir(parents=True)
        for name, content in files.items():
            (bundle / name).write_bytes(content)
        identifier = check_bundle(bundle, files)
        bundle.rename(output)
    return identifier


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("packet", "request", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--verify", action="store_true", help="Recompute the allocation and check every delivered file")
    parser.add_argument("--allow-demo", action="store_true", help="Allow explicitly labelled synthetic pilots")
    args = parser.parse_args(argv)
    try:
        request = parse_json(args.request.read_text(encoding="utf-8"))
        identifier = run(args.packet, request, args.output, verify=args.verify, allow_demo=args.allow_demo)
    except (KeyError, TypeError, OSError, ValueError, OverflowError, RecursionError, ImportError) as exc:
        parser.exit(1, f"Design study failed: {exc}\n")
    print(json.dumps(dict(status="verified" if args.verify else "computed", artifact_id=identifier)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
