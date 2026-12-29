"""Zero-config wrappers around EvalSkill's deterministic verification engines.

Turn plain CSV, JSONL, Inspect AI, lm-eval, or SWE-bench files directly into
verified Markdown + HTML + follow-up diagnostic bundles without manually
constructing profile.json, request.json, or SHA-256 digests.

All underlying math and byte-level replay verification still execute through
the exact deterministic engines (benchmark_doctor, answer_question, plan_measurement).
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys
from typing import Any


def _import_core(name: str):
    """Import a deterministic core script lazily whether packaged or standalone."""
    import importlib

    here = Path(__file__).resolve().parent
    core_scripts = here / "core" / "scripts"
    if core_scripts.is_dir():
        if str(core_scripts) not in sys.path:
            sys.path.insert(0, str(core_scripts))
        if name == "adapters":
            from evalskill import adapters as mod
            return mod
        return importlib.import_module(name)
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    return importlib.import_module(name)


def _encode(obj: Any) -> bytes:
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _infer_pair(values: list[str], first: str | None, second: str | None, role: str) -> tuple[str, str]:
    unique = list(dict.fromkeys(v for v in values if v))
    if first and second:
        return first, second
    if len(unique) == 2:
        if first:
            other = unique[1] if unique[0] == first else unique[0]
            return first, other
        if second:
            other = unique[0] if unique[1] == second else unique[1]
            return other, second
        return unique[0], unique[1]
    raise ValueError(
        f"Found {len(unique)} {role}s ({', '.join(unique[:8]) or 'none'}). "
        f"Pass explicit --left/--right or --before/--after flags to choose two."
    )


def _infer_scale(scores: list[float | int | None], explicit: tuple[float, float] | None) -> tuple[float | int, float | int]:
    if explicit is not None:
        return explicit
    valid = [s for s in scores if s is not None]
    if not valid:
        return 0, 1
    lo, hi = min(valid), max(valid)
    if lo >= 0 and hi <= 1:
        return 0, 1
    if lo >= 1 and hi <= 5 and all(float(s).is_integer() for s in valid):
        return 1, 5
    if lo >= 1 and hi <= 10 and all(float(s).is_integer() for s in valid):
        return 1, 10
    if lo >= 0 and hi <= 100:
        return 0, 100
    return (lo, hi) if lo < hi else (lo, lo + 1)


def _prepare_output_dir(output: Path, overwrite: bool) -> Path:
    if output.exists():
        if not overwrite:
            raise ValueError(f"Output directory already exists: {output}. Pass --overwrite or choose a fresh path.")
        shutil.rmtree(output)
    return output


def run_quick_judge(
    inputs: list[str | Path],
    output: Path,
    *,
    left: str | None = None,
    right: str | None = None,
    before: str | None = None,
    after: str | None = None,
    scale: tuple[float, float] | None = None,
    benchmark: str = "Benchmark",
    version: str = "v1",
    context: str | None = None,
    data_origin: str = "observed",
    fmt: str = "auto",
    overwrite: bool = False,
    column_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    adp = _import_core("adapters")
    benchmark_doctor = _import_core("benchmark_doctor")
    rows, meta = adp.load_records(inputs, fmt=fmt, column_overrides=column_overrides)
    left_s, right_s = _infer_pair([r.get("system", "") for r in rows], left, right, "system")
    before_j, after_j = _infer_pair([r.get("judge", "") for r in rows], before, after, "judge")
    filtered = [
        r for r in rows
        if r.get("system") in (left_s, right_s) and r.get("judge") in (before_j, after_j)
    ]
    if not filtered:
        raise ValueError("No rows match the selected systems and judges.")
    smin, smax = _infer_scale([r.get("score") for r in filtered], scale)
    clean_rows = [
        {
            "system": str(r["system"]),
            "item": str(r["item"]),
            "judge": str(r["judge"]),
            "score": r.get("score"),
            "output_sha256": r.get("output_sha256"),
        }
        for r in filtered
    ]
    _prepare_output_dir(output, overwrite)
    packet_dir = output / "packet"
    packet_dir.mkdir(parents=True, exist_ok=True)
    obs_bytes = _encode(clean_rows)
    (packet_dir / "observations.json").write_bytes(obs_bytes)

    ctx = context or (
        "Auto-prepared from input records. Answer hashes computed from saved response text."
        if meta["hashed_from_text"]
        else "Auto-prepared from input records."
    )
    profile = {
        "schema_version": 1,
        "kind": "judge",
        "data_origin": data_origin,
        "benchmark": {"name": benchmark, "version": version},
        "source": ", ".join(meta["sources"]),
        "context": ctx,
        "observations_sha256": _sha256_bytes(obs_bytes),
        "score_scale": {"min": smin, "max": smax},
    }
    request = {
        "kind": "judge",
        "left": left_s,
        "right": right_s,
        "before": before_j,
        "after": after_j,
        "scale_min": smin,
        "scale_max": smax,
    }
    (packet_dir / "profile.json").write_bytes(_encode(profile))
    (packet_dir / "request.json").write_bytes(_encode(request))

    bundle_dir = output / "bundle"
    allow_demo = data_origin == "synthetic"
    artifact_id = benchmark_doctor.run(packet_dir, request, bundle_dir, verify=False, allow_demo=allow_demo)
    benchmark_doctor.run(packet_dir, request, bundle_dir, verify=True, allow_demo=allow_demo)

    for fname in ("report.md", "report.html", "follow_up.json", "question_summary.json"):
        shutil.copy2(bundle_dir / fname, output / fname)
    summary = json.loads((bundle_dir / "question_summary.json").read_text(encoding="utf-8"))
    report_md = (bundle_dir / "report.md").read_text(encoding="utf-8")
    return {
        "status": "verified",
        "kind": "judge",
        "artifact_id": artifact_id,
        "output": str(output),
        "report_md": str(output / "report.md"),
        "report_html": str(output / "report.html"),
        "follow_up": str(output / "follow_up.json"),
        "summary": summary,
        "markdown": report_md,
    }


def run_quick_version(
    inputs: list[str | Path],
    output: Path,
    *,
    before: str | None = None,
    after: str | None = None,
    benchmark: str = "Benchmark",
    version: str = "release-diff",
    context: str | None = None,
    data_origin: str = "observed",
    fmt: str = "auto",
    overwrite: bool = False,
    column_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    adp = _import_core("adapters")
    benchmark_doctor = _import_core("benchmark_doctor")
    rows, meta = adp.load_records(inputs, fmt=fmt, column_overrides=column_overrides)
    for r in rows:
        if not r.get("version") and r.get("_label"):
            r["version"] = r["_label"]
    before_v, after_v = _infer_pair([r.get("version", "") for r in rows], before, after, "version")
    filtered = [r for r in rows if r.get("version") in (before_v, after_v)]
    hash_fields = ("wording_sha256", "reference_sha256", "options_sha256", "environment_sha256", "grader_sha256")
    clean_rows = [
        {"version": str(r["version"]), "item": str(r["item"]), **{f: r.get(f) for f in hash_fields}}
        for r in filtered
    ]
    _prepare_output_dir(output, overwrite)
    packet_dir = output / "packet"
    packet_dir.mkdir(parents=True, exist_ok=True)
    obs_bytes = _encode(clean_rows)
    (packet_dir / "observations.json").write_bytes(obs_bytes)

    profile = {
        "schema_version": 1,
        "kind": "version",
        "data_origin": data_origin,
        "benchmark": {"name": benchmark, "version": version},
        "source": ", ".join(meta["sources"]),
        "context": context or f"Release comparison {before_v} -> {after_v}.",
        "observations_sha256": _sha256_bytes(obs_bytes),
    }
    request = {"kind": "version", "before": before_v, "after": after_v}
    (packet_dir / "profile.json").write_bytes(_encode(profile))
    (packet_dir / "request.json").write_bytes(_encode(request))

    bundle_dir = output / "bundle"
    allow_demo = data_origin == "synthetic"
    artifact_id = benchmark_doctor.run(packet_dir, request, bundle_dir, verify=False, allow_demo=allow_demo)
    benchmark_doctor.run(packet_dir, request, bundle_dir, verify=True, allow_demo=allow_demo)
    for fname in ("report.md", "report.html", "follow_up.json", "question_summary.json"):
        shutil.copy2(bundle_dir / fname, output / fname)
    return {
        "status": "verified",
        "kind": "version",
        "artifact_id": artifact_id,
        "output": str(output),
        "report_md": str(output / "report.md"),
        "report_html": str(output / "report.html"),
        "follow_up": str(output / "follow_up.json"),
        "summary": json.loads((bundle_dir / "question_summary.json").read_text(encoding="utf-8")),
        "markdown": (bundle_dir / "report.md").read_text(encoding="utf-8"),
    }


def run_quick_budget(
    inputs: list[str | Path],
    output: Path,
    *,
    left: str | None = None,
    right: str | None = None,
    cap: int | None = None,
    missing: str = "bounds",
    independent: bool | None = None,
    benchmark: str = "Benchmark",
    version: str = "v1",
    context: str | None = None,
    data_origin: str = "observed",
    fmt: str = "auto",
    overwrite: bool = False,
    column_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    adp = _import_core("adapters")
    benchmark_doctor = _import_core("benchmark_doctor")
    rows, meta = adp.load_records(inputs, fmt=fmt, column_overrides=column_overrides)
    left_s, right_s = _infer_pair([r.get("system", "") for r in rows], left, right, "system")
    filtered = [r for r in rows if r.get("system") in (left_s, right_s)]
    caps = sorted({int(r["cap"]) for r in filtered if r.get("cap") is not None})
    chosen_cap = cap if cap is not None else (caps[0] if len(caps) == 1 else None)
    if chosen_cap is None:
        raise ValueError(f"Specify --cap (found caps in data: {caps or 'none'}).")
    seen_trials: dict[tuple[str, str], int] = {}
    clean_rows = []
    for r in filtered:
        s, item = str(r["system"]), str(r["item"])
        trial = r.get("trial")
        if trial is None or str(trial).strip() == "":
            idx = seen_trials.get((s, item), 0)
            seen_trials[(s, item)] = idx + 1
            trial = str(idx)
        ind = independent if independent is not None else (bool(r["independent"]) if r.get("independent") is not None else True)
        score = r.get("score")
        if score is not None:
            score = int(score)
        clean_rows.append({
            "system": s,
            "item": item,
            "trial": str(trial),
            "cap": int(r["cap"]) if r.get("cap") is not None else chosen_cap,
            "independent": ind,
            "submitted": r.get("submitted"),
            "steps": r.get("steps"),
            "score": score,
        })
    _prepare_output_dir(output, overwrite)
    packet_dir = output / "packet"
    packet_dir.mkdir(parents=True, exist_ok=True)
    obs_bytes = _encode(clean_rows)
    (packet_dir / "observations.json").write_bytes(obs_bytes)

    profile = {
        "schema_version": 1,
        "kind": "budget",
        "data_origin": data_origin,
        "benchmark": {"name": benchmark, "version": version},
        "source": ", ".join(meta["sources"]),
        "context": context or f"Capped execution comparison at cap={chosen_cap}.",
        "observations_sha256": _sha256_bytes(obs_bytes),
    }
    request = {
        "kind": "budget",
        "left": left_s,
        "right": right_s,
        "cap": chosen_cap,
        "missing": missing,
    }
    (packet_dir / "profile.json").write_bytes(_encode(profile))
    (packet_dir / "request.json").write_bytes(_encode(request))

    bundle_dir = output / "bundle"
    allow_demo = data_origin == "synthetic"
    artifact_id = benchmark_doctor.run(packet_dir, request, bundle_dir, verify=False, allow_demo=allow_demo)
    benchmark_doctor.run(packet_dir, request, bundle_dir, verify=True, allow_demo=allow_demo)
    for fname in ("report.md", "report.html", "follow_up.json", "question_summary.json"):
        shutil.copy2(bundle_dir / fname, output / fname)
    return {
        "status": "verified",
        "kind": "budget",
        "artifact_id": artifact_id,
        "output": str(output),
        "report_md": str(output / "report.md"),
        "report_html": str(output / "report.html"),
        "follow_up": str(output / "follow_up.json"),
        "summary": json.loads((bundle_dir / "question_summary.json").read_text(encoding="utf-8")),
        "markdown": (bundle_dir / "report.md").read_text(encoding="utf-8"),
    }


def run_quick_repeats(
    inputs: list[str | Path],
    output: Path,
    *,
    left: str | None = None,
    right: str | None = None,
    condition: str | None = None,
    metrics: list[str] | None = None,
    k: int | str = "common",
    missing: str = "bounds",
    order: str = "auto",
    stopping: str = "fixed",
    resampling: str = "item",
    benchmark: str = "Benchmark",
    version: str = "v1",
    data_origin: str = "observed",
    fmt: str = "auto",
    metric_name: str | None = None,
    overwrite: bool = False,
    column_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    adp = _import_core("adapters")
    answer_question = _import_core("answer_question")
    rows, meta = adp.load_records(inputs, fmt=fmt, metric=metric_name, column_overrides=column_overrides)
    conditions = sorted({str(r.get("condition") or "default") for r in rows})
    chosen_cond = condition or (conditions[0] if len(conditions) == 1 else None)
    if chosen_cond is None:
        raise ValueError(f"Multiple conditions found ({', '.join(conditions)}). Pass --condition.")
    scoped = [r for r in rows if str(r.get("condition") or "default") == chosen_cond]
    left_s, right_s = _infer_pair([r.get("system", "") for r in scoped], left, right, "system")
    scoped = [r for r in scoped if r.get("system") in (left_s, right_s)]

    seen_trials: dict[tuple[str, str], int] = {}
    all_numeric_trials = True
    normalized = []
    for r in scoped:
        s, item = str(r["system"]), str(r["item"])
        trial = r.get("trial")
        if trial is None or str(trial).strip() == "":
            idx = seen_trials.get((s, item), 0)
            seen_trials[(s, item)] = idx + 1
            trial_str = str(idx)
            all_numeric_trials = False
        else:
            trial_str = str(trial).strip()
            if not trial_str.isdigit():
                all_numeric_trials = False
        score = r.get("score")
        status = r.get("status") or ("ungraded" if score is None else "graded")
        if status == "ungraded":
            score_cell = ""
        else:
            if score not in (0, 1, 0.0, 1.0):
                raise ValueError(f"Repeat comparison requires binary 0/1 scores, got {score!r} for ({s}, {item}).")
            score_cell = str(int(score))
        normalized.append({
            "system": s,
            "item": item,
            "trial": trial_str,
            "score": score_cell,
            "status": status,
            "condition": chosen_cond,
        })

    resolved_order = order
    if order == "auto":
        resolved_order = "trial_numeric" if (meta["has_explicit_trial"] and all_numeric_trials) else "none"

    chosen_metrics = list(metrics) if metrics else (
        ["single", "any", "all", "first_all"] if resolved_order == "trial_numeric" else ["single", "any", "all"]
    )

    _prepare_output_dir(output, overwrite)
    packet_dir = output / "packet"
    packet_dir.mkdir(parents=True, exist_ok=True)
    csv_path = packet_dir / "observations.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["system", "item", "trial", "score", "status", "condition"])
        writer.writeheader()
        writer.writerows(normalized)

    resampling_cfg: dict[str, Any] = {"unit": resampling}
    if resampling != "none":
        resampling_cfg["justification"] = "Paired task-level resampling conditional on recorded attempts."

    profile = {
        "schema_version": 1,
        "data_origin": data_origin,
        "benchmark": {"name": benchmark, "version": version},
        "source": {"sha256": _sha256_bytes(csv_path.read_bytes())},
        "columns": {
            "system": "system",
            "item": "item",
            "trial": "trial",
            "score": "score",
            "status": "status",
            "condition": "condition",
        },
        "units": {
            "system": "evaluated system configuration",
            "item": "benchmark task",
            "score": "binary attempt outcome",
        },
        "score_scale": {"kind": "binary"},
        "repeat_design": {
            "missing": missing,
            "order": resolved_order,
            "stopping": stopping,
        },
        "resampling": resampling_cfg,
    }
    parsed_k: int | str = k
    if isinstance(k, str) and k != "common":
        parsed_k = int(k)
    request = {
        "condition": chosen_cond,
        "left": left_s,
        "right": right_s,
        "metrics": chosen_metrics,
        "k": parsed_k,
    }
    (packet_dir / "profile.json").write_bytes(_encode(profile))
    (packet_dir / "request.json").write_bytes(_encode(request))

    bundle_dir = output / "bundle"
    allow_demo = data_origin == "synthetic"
    artifact_id = answer_question.run(packet_dir, request, bundle_dir, verify=False, allow_demo=allow_demo)
    answer_question.run(packet_dir, request, bundle_dir, verify=True, allow_demo=allow_demo)
    for fname in ("report.md", "report.html", "question_summary.json"):
        shutil.copy2(bundle_dir / fname, output / fname)
    return {
        "status": "verified",
        "kind": "repeats",
        "artifact_id": artifact_id,
        "output": str(output),
        "report_md": str(output / "report.md"),
        "report_html": str(output / "report.html"),
        "summary": json.loads((bundle_dir / "question_summary.json").read_text(encoding="utf-8")),
        "markdown": (bundle_dir / "report.md").read_text(encoding="utf-8"),
    }


def run_quick_plan(
    input_path: str | Path,
    output: Path,
    *,
    budget: int,
    setup: int = 0,
    unit: int = 1,
    design: str = "nested",
    target_tasks: int | None = None,
    target_depth: int | None = None,
    scale: tuple[float, float] | None = None,
    benchmark: str = "Benchmark",
    version: str = "v1",
    context: str | None = None,
    data_origin: str = "observed",
    fmt: str = "auto",
    overwrite: bool = False,
    column_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    adp = _import_core("adapters")
    plan_measurement = _import_core("plan_measurement")
    rows, meta = adp.load_records([input_path], fmt=fmt, column_overrides=column_overrides)
    seen_repeats: dict[tuple[str, str], int] = {}
    clean_rows = []
    for r in rows:
        s, item = str(r["system"]), str(r["item"])
        rep = r.get("judge") if (design == "crossed" and r.get("judge")) else r.get("trial")
        if rep is None or str(rep).strip() == "":
            idx = seen_repeats.get((s, item), 0)
            seen_repeats[(s, item)] = idx + 1
            rep = str(idx)
        score = r.get("score")
        if score is None:
            raise ValueError(f"Balanced pilot required: missing score for ({s}, {item}, {rep}).")
        clean_rows.append({"system": s, "item": item, "repeat": str(rep), "score": score})

    smin, smax = _infer_scale([r["score"] for r in clean_rows], scale)
    n_pilot_tasks = len({r["item"] for r in clean_rows})
    n_pilot_depth = len({r["repeat"] for r in clean_rows})
    chosen_target_tasks = target_tasks or max(budget // max(setup + unit, 1), n_pilot_tasks * 2, 20)
    chosen_target_depth = target_depth or max(n_pilot_depth, 3)

    _prepare_output_dir(output, overwrite)
    packet_dir = output / "packet"
    packet_dir.mkdir(parents=True, exist_ok=True)
    obs_bytes = _encode(clean_rows)
    (packet_dir / "observations.json").write_bytes(obs_bytes)

    profile = {
        "schema_version": 1,
        "kind": "design",
        "design": design,
        "benchmark": {"name": benchmark, "version": version},
        "context": context or f"Pilot-based {design} budget allocation.",
        "source": ", ".join(meta["sources"]),
        "data_origin": data_origin,
        "observations_sha256": _sha256_bytes(obs_bytes),
        "score_scale": {"min": smin, "max": smax},
        "target_tasks": int(chosen_target_tasks),
        "target_depth": int(chosen_target_depth),
    }
    request = {"kind": "design", "budget": int(budget), "setup": int(setup), "unit": int(unit)}
    (packet_dir / "profile.json").write_bytes(_encode(profile))
    (packet_dir / "request.json").write_bytes(_encode(request))

    bundle_dir = output / "bundle"
    allow_demo = data_origin == "synthetic"
    artifact_id = plan_measurement.run(packet_dir, request, bundle_dir, verify=False, allow_demo=allow_demo)
    plan_measurement.run(packet_dir, request, bundle_dir, verify=True, allow_demo=allow_demo)
    for fname in ("report.md", "report.html", "question_summary.json"):
        shutil.copy2(bundle_dir / fname, output / fname)
    return {
        "status": "verified",
        "kind": "design",
        "artifact_id": artifact_id,
        "output": str(output),
        "report_md": str(output / "report.md"),
        "report_html": str(output / "report.html"),
        "summary": json.loads((bundle_dir / "question_summary.json").read_text(encoding="utf-8")),
        "markdown": (bundle_dir / "report.md").read_text(encoding="utf-8"),
    }


def run_budget_only(
    *,
    design: str,
    target_tasks: int,
    target_depth: int,
    budget: int,
    setup: int = 0,
    unit: int = 1,
) -> dict[str, Any]:
    design_study = _import_core("design_study")
    dominant = design_study.budget_only(design, target_tasks, target_depth, budget, setup, unit)
    return {
        "design": design,
        "target_tasks": target_tasks,
        "target_depth": target_depth,
        "budget": budget,
        "setup": setup,
        "unit": unit,
        "pilot_needed": dominant is None,
        "dominant_allocation": dominant,
        "recommendation": (
            f"Skip the pilot: {dominant['n']} tasks x {dominant['k']} per task (cost {dominant['cost']}) "
            f"weakly dominates every other balanced option under this cost model."
            if dominant is not None
            else "No single design dominates across all variance decompositions; a balanced pilot can help."
        ),
    }
