"""EvalSkill X-Ray: unified deterministic benchmark linter (`evalskill check`).

Automatically inspects CSV, JSONL, JSON, Inspect AI, lm-eval, or SWE-bench logs
and runs every applicable deterministic check (judge drift, missing-grade bounds,
delivery-cap reversal, pass@k vs pass^k flips, unequal depths, pseudoreplication,
ceiling saturation, score-field disagreement, and budget hints).
"""
from __future__ import annotations

from collections import defaultdict
import importlib
import json
import math
from pathlib import Path
import random
import shutil
import sys
from typing import Any


def _import_mod(name: str):
    here = Path(__file__).resolve().parent
    core_scripts = here / "core" / "scripts"
    if core_scripts.is_dir():
        if str(core_scripts) not in sys.path:
            sys.path.insert(0, str(core_scripts))
        if name in ("adapters", "xray_visual"):
            return importlib.import_module(f"evalskill.{name}")
        return importlib.import_module(name)
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    return importlib.import_module(name)


def _fmt_pp(val: float) -> str:
    return f"{val * 100:+.2f} pp"


def _fmt_pct(val: float) -> str:
    return f"{val * 100:.2f}%"


def _fmt_range_pp(lo: float, hi: float) -> str:
    if abs(lo - hi) < 1e-12:
        return _fmt_pp(lo)
    return f"[{lo * 100:+.2f}, {hi * 100:+.2f}] pp"


def _fmt_range_pct(lo: float, hi: float) -> str:
    if abs(lo - hi) < 1e-12:
        return _fmt_pct(lo)
    return f"[{lo * 100:.2f}%, {hi * 100:.2f}%]"


def _paired_bootstrap_compare(per_task_diffs: list[list[float]], *, draws: int = 2000, seed: int = 42) -> dict[str, Any] | None:
    """Compare task-clustered vs naive observation-level 95% bootstrap CIs on repeated tasks."""
    if len(per_task_diffs) < 3 or all(len(v) <= 1 for v in per_task_diffs):
        return None
    blocks = [(math.fsum(vals), len(vals)) for vals in per_task_diffs if vals]
    obs = [(x, 1) for vals in per_task_diffs for x in vals]
    if len(blocks) < 3 or len(obs) <= len(blocks):
        return None

    def ci(items: list[tuple[float, int]]) -> tuple[float, float]:
        rng = random.Random(seed)
        ests = []
        n = len(items)
        for _ in range(draws):
            sample = rng.choices(items, k=n)
            ests.append(math.fsum(t for t, _ in sample) / sum(c for _, c in sample))
        ests.sort()
        lo_idx = int(0.025 * (draws - 1))
        hi_idx = int(0.975 * (draws - 1))
        return ests[lo_idx], ests[hi_idx]

    c_lo, c_hi = ci(blocks)
    n_lo, n_hi = ci(obs)
    c_w, n_w = c_hi - c_lo, n_hi - n_lo
    shrink = (1.0 - n_w / c_w) if c_w > 1e-12 else 0.0
    cluster_spans_zero = c_lo <= 0.0 <= c_hi
    naive_spans_zero = n_lo <= 0.0 <= n_hi
    return {
        "n_tasks": len(blocks),
        "n_obs": len(obs),
        "cluster_ci": [c_lo, c_hi],
        "naive_ci": [n_lo, n_hi],
        "width_shrinkage": shrink,
        "false_significance": cluster_spans_zero and not naive_spans_zero,
    }


def _select_systems(rows: list[dict[str, Any]], left: str | None, right: str | None) -> tuple[str, str, list[str]]:
    counts: dict[str, int] = defaultdict(int)
    for r in rows:
        s = r.get("system")
        if s:
            counts[str(s)] += 1
    systems = sorted(counts.keys(), key=lambda s: (-counts[s], s))
    if left and right:
        if left not in counts or right not in counts:
            raise ValueError(f"Requested systems not found. Available: {', '.join(systems[:10])}")
        return left, right, systems
    if len(systems) < 2:
        raise ValueError(f"Need at least 2 systems to compare (found {len(systems)}: {', '.join(systems)}).")
    if left:
        other = next((s for s in systems if s != left), None)
        if not other:
            raise ValueError("Need two distinct systems.")
        return left, other, systems
    if right:
        other = next((s for s in systems if s != right), None)
        if not other:
            raise ValueError("Need two distinct systems.")
        return other, right, systems
    return systems[0], systems[1], systems


def _check_score_field_disagreement(rows: list[dict[str, Any]], adapters_mod) -> dict[str, Any] | None:
    """Detect conflicting binary score columns in the same table (e.g. successful vs harness_successful)."""
    if not rows:
        return None
    pairs = [("successful", "harness_successful"), ("passed", "harness_passed"), ("resolved", "harness_resolved")]
    keys = set(rows[0].keys())
    for col_a, col_b in pairs:
        if col_a in keys and col_b in keys:
            mismatched = []
            compared = 0
            for r in rows:
                va, sa = adapters_mod.parse_score(r.get(col_a))
                vb, sb = adapters_mod.parse_score(r.get(col_b))
                if sa == "graded" and sb == "graded":
                    compared += 1
                    if va != vb:
                        mismatched.append(f"{r.get('system', '?')}:{r.get('item', '?')}")
            if mismatched:
                return {
                    "col_a": col_a,
                    "col_b": col_b,
                    "compared": compared,
                    "disagreements": len(mismatched),
                    "sample_ids": list(dict.fromkeys(mismatched)),
                }
    return None


def _run_judge_lint(
    rows: list[dict[str, Any]],
    *,
    left: str | None,
    right: str | None,
    before: str | None,
    after: str | None,
    scale: tuple[float, float] | None,
    benchmark: str,
    source_desc: str,
) -> dict[str, Any]:
    doctor_judge = _import_mod("doctor_judge")
    left_s, right_s, _ = _select_systems(rows, left, right)
    judges = list(dict.fromkeys(str(r["judge"]) for r in rows if r.get("judge")))
    before_j = before or judges[0]
    after_j = after or next(j for j in judges if j != before_j)
    scoped = [r for r in rows if r.get("system") in (left_s, right_s) and r.get("judge") in (before_j, after_j)]
    valid_scores = [r["score"] for r in scoped if r.get("score") is not None]
    if scale is not None:
        smin, smax = scale
    elif valid_scores and min(valid_scores) >= 0 and max(valid_scores) <= 1:
        smin, smax = 0, 1
    elif valid_scores and min(valid_scores) >= 1 and max(valid_scores) <= 10:
        smin, smax = 1, 10
    else:
        smin = min(valid_scores) if valid_scores else 0
        smax = max(valid_scores) if valid_scores else 1
        if smin == smax:
            smax = smin + 1

    clean = [
        {"system": str(r["system"]), "item": str(r["item"]), "judge": str(r["judge"]),
         "score": r.get("score"), "output_sha256": r.get("output_sha256")}
        for r in scoped
    ]
    req = {"kind": "judge", "left": left_s, "right": right_s, "before": before_j, "after": after_j,
           "scale_min": smin, "scale_max": smax}
    res = doctor_judge.analyze(clean, req)

    findings: list[dict[str, Any]] = []
    follow_ids: list[str] = []
    for side in ("left", "right"):
        ids = res["item_ids"][side]
        for key in ("after_ungraded", "before_ungraded", "hash_changed", "hash_missing", "before_only"):
            for item in ids[key]:
                follow_ids.append(f"{req[side]}:{item} ({key})")
    follow_ids = list(dict.fromkeys(follow_ids))

    common_before = res["common"]["before"]["gap"]
    common_after = res["common"]["after"]["gap"]
    fixed_before = res["fixed"]["before"]["gap"]
    fixed_after = res["fixed"]["after"]["gap"]
    target = res["target"]
    n_changed = res["coverage"]["left"]["hash_changed"] + res["coverage"]["right"]["hash_changed"]
    n_missing = (
        res["coverage"]["left"]["after_ungraded"] + res["coverage"]["right"]["after_ungraded"]
        + res["coverage"]["left"]["before_ungraded"] + res["coverage"]["right"]["before_ungraded"]
    )
    n_nohash = res["coverage"]["left"]["hash_missing"] + res["coverage"]["right"]["hash_missing"]

    if n_changed > 0 or n_nohash > 0:
        flipped = (
            common_after is not None and fixed_after is not None
            and ((common_after < 0 < fixed_after) or (common_after > 0 > fixed_after))
        )
        changed_ids = sorted(set(res["item_ids"]["left"]["hash_changed"]) | set(res["item_ids"]["right"]["hash_changed"]))
        findings.append({
            "rule_id": "E002",
            "severity": "critical" if flipped or n_changed > 0 else "warning",
            "title": "Judge-switch illusion: regenerated answers mixed into regrading" if flipped else "Answer hashes do not match across judges",
            "detail": (
                f"Naive ID-matched gap under {after_j} is {common_after:+.3f} (n={res['common']['items']}), "
                f"but on hash-matched fixed answers (n={res['fixed']['items']}) the gap is {fixed_after:+.3f}. "
                f"{n_changed} system-item records changed answer bytes; {n_nohash} lack hashes."
            ),
            "sample_ids": changed_ids,
            "action": f"Rescore the original saved answers under {after_j} and verify identical UTF-8 output SHA-256 hashes.",
        })
    else:
        findings.append({
            "rule_id": "P002",
            "severity": "pass",
            "title": "All paired answers match by SHA-256 hash",
            "detail": f"Every paired item kept identical response bytes across {before_j} and {after_j}.",
        })

    if target and target["ordering"]["after"]["direction"] == "unresolved":
        after_lo, after_hi = target["after_gap"]
        miss_ids = sorted(set(target["ordering"]["after"]["missing_left"]) | set(target["ordering"]["after"]["missing_right"]))
        cut = target["ordering"]["after"]["left_minus_right_missing_sum_cutoff"]
        cut_val = cut["numerator"] / cut["denominator"]
        findings.append({
            "rule_id": "E001",
            "severity": "critical",
            "title": "Missing or drifted original-answer grades leave the new winner unresolved",
            "detail": (
                f"Across all {target['items']} items with original answers, {after_j}'s gap can lie anywhere in "
                f"[{after_lo:+.2f}, {after_hi:+.2f}] on the {smin}–{smax} scale (crossing 0). "
                f"{left_s} leads iff (missing {left_s} sum − missing {right_s} sum) > {cut_val:.2f}."
            ),
            "sample_ids": miss_ids,
            "action": f"Regrade the {len(miss_ids)} unresolved original-answer tasks listed in follow_up.json.",
        })
    elif n_missing > 0:
        findings.append({
            "rule_id": "W005",
            "severity": "warning",
            "title": "Missing grades widen uncertainty bounds (ordering preserved)",
            "detail": f"{n_missing} missing grade(s) affect the exact gap magnitude though the winner stays constant.",
            "sample_ids": follow_ids[:10],
        })

    gap_rows = []
    if common_before is not None:
        gap_rows.append({"label": f"Before ({before_j})", "sublabel": f"n = {res['common']['items']} ID-matched", "low": common_before, "high": common_before, "display": f"{common_before:+.2f} pts", "tone": "neutral"})
    if common_after is not None:
        gap_rows.append({"label": f"After ({after_j} · Naive ID)", "sublabel": f"n = {res['common']['items']} (includes drift)", "low": common_after, "high": common_after, "display": f"{common_after:+.2f} pts", "tone": "danger" if (fixed_after is not None and common_after * fixed_after < 0) else "warn"})
    if fixed_after is not None:
        gap_rows.append({"label": f"After ({after_j} · Fixed answers)", "sublabel": f"n = {res['fixed']['items']} hash-verified", "low": fixed_after, "high": fixed_after, "display": f"{fixed_after:+.2f} pts", "tone": "ok"})
    if target:
        lo, hi = target["after_gap"]
        crosses = lo <= 0 <= hi and lo != hi
        gap_rows.append({"label": f"After ({after_j} · All {target['items']} bounds)", "sublabel": "Exact completion range", "low": lo, "high": hi, "display": f"[{lo:+.2f}, {hi:+.2f}]", "tone": "danger" if crosses else "ok"})

    total_items = target["items"] if target else res["items"]
    n_fixed = res["fixed"]["items"]
    n_drifted_items = len(set(res["item_ids"]["left"]["hash_changed"]) | set(res["item_ids"]["right"]["hash_changed"]))
    n_ungraded_items = max(0, total_items - n_fixed - n_drifted_items)

    counts = {
        "critical": sum(1 for f in findings if f["severity"] == "critical"),
        "warning": sum(1 for f in findings if f["severity"] == "warning"),
        "pass": sum(1 for f in findings if f["severity"] == "pass"),
    }
    if counts["critical"]:
        verdict = (
            f"Ranking flip is NOT supported by fixed-answer evidence: naive {after_j} gap is {common_after:+.2f}, "
            f"fixed-answer gap stays {fixed_after:+.2f}, and missing/drifted items leave the full target unresolved."
            if (common_after is not None and fixed_after is not None)
            else f"Judge comparison on {before_j} -> {after_j} has unresolved critical issues."
        )
    else:
        verdict = f"Fixed-answer judge comparison ({before_j} -> {after_j}) verified across {n_fixed}/{total_items} items."

    return {
        "mode": "judge",
        "meta": {
            "benchmark": benchmark,
            "left": left_s,
            "right": right_s,
            "summary_line": f"Judge comparison {before_j} → {after_j} · {total_items} tasks · scale {smin}–{smax}",
            "source": source_desc,
        },
        "verdict": verdict,
        "counts": counts,
        "kpis": [
            {"label": f"Naive {after_j} Gap", "value": f"{common_after:+.2f}" if common_after is not None else "n/a",
             "note": f"n={res['common']['items']} by ID only", "tone": "danger" if (common_after is not None and fixed_after is not None and common_after * fixed_after < 0) else ""},
            {"label": "Fixed-Answer Gap", "value": f"{fixed_after:+.2f}" if fixed_after is not None else "n/a",
             "note": f"n={n_fixed} hash-matched", "tone": "ok"},
            {"label": "Full-Target Bounds", "value": f"[{target['after_gap'][0]:+.2f}, {target['after_gap'][1]:+.2f}]" if target else "n/a",
             "note": f"All {total_items} original tasks", "tone": "danger" if (target and target["ordering"]["after"]["direction"] == "unresolved") else "ok"},
            {"label": "Records to Check", "value": str(len(follow_ids)), "note": f"{n_changed} hash drift · {n_missing} missing", "tone": "warn" if follow_ids else "ok"},
        ],
        "gap_chart": {"left": left_s, "right": right_s, "unit": "pts", "caption": f"Gap = {left_s} minus {right_s} on the {smin}–{smax} scale.", "rows": gap_rows},
        "breakdown_bar": {"segments": [
            {"label": "Fixed-answer verified", "count": n_fixed, "color": "#10b981"},
            {"label": "Answer hash changed", "count": n_drifted_items, "color": "#dc2626"},
            {"label": "Missing / ungraded", "count": n_ungraded_items, "color": "#f59e0b"},
        ]},
        "findings": findings,
        "table": {
            "title": "Judge Comparison Summary",
            "headers": ["Evidence Subset", "Items", f"{before_j} Gap", f"{after_j} Gap", "Shift"],
            "rows": [
                ["Naive 4-grade ID match", res["common"]["items"], f"{common_before:+.3f}" if common_before is not None else "—", f"{common_after:+.3f}" if common_after is not None else "—", f"{res['common']['gap_change']:+.3f}" if res["common"]["gap_change"] is not None else "—"],
                ["Hash-matched fixed answers", res["fixed"]["items"], f"{fixed_before:+.3f}" if fixed_before is not None else "—", f"{fixed_after:+.3f}" if fixed_after is not None else "—", f"{res['fixed']['gap_change']:+.3f}" if res["fixed"]["gap_change"] is not None else "—"],
            ],
        },
        "follow_up_ids": follow_ids,
    }


def _run_budget_lint(
    rows: list[dict[str, Any]],
    *,
    left: str | None,
    right: str | None,
    cap: int | None,
    benchmark: str,
    source_desc: str,
) -> dict[str, Any]:
    doctor_budget = _import_mod("doctor_budget")
    left_s, right_s, _ = _select_systems(rows, left, right)
    scoped = [r for r in rows if r.get("system") in (left_s, right_s)]
    caps = sorted({int(r["cap"]) for r in scoped if r.get("cap") is not None})
    chosen_cap = cap if cap is not None else (caps[0] if len(caps) == 1 else 30)
    seen: dict[tuple[str, str], int] = {}
    clean = []
    for r in scoped:
        s, item = str(r["system"]), str(r["item"])
        trial = r.get("trial")
        if trial is None or str(trial).strip() == "":
            trial = str(seen.get((s, item), 0))
            seen[(s, item)] = seen.get((s, item), 0) + 1
        clean.append({
            "system": s, "item": item, "trial": str(trial),
            "cap": int(r["cap"]) if r.get("cap") is not None else chosen_cap,
            "independent": True if r.get("independent") is None else bool(r["independent"]),
            "submitted": r.get("submitted"),
            "steps": r.get("steps"),
            "score": None if r.get("score") is None else int(r["score"]),
        })
    res = doctor_budget.analyze(clean, {"kind": "budget", "left": left_s, "right": right_s, "cap": chosen_cap, "missing": "bounds"})
    d_gap = res["delivery"]["gap"]
    s_gap = res["state"]["gap"]
    findings = []
    if res["robust_reversal"]:
        findings.append({
            "rule_id": "E003",
            "severity": "critical",
            "title": "Delivery rule flips the leaderboard winner",
            "detail": (
                f"At cap={chosen_cap}, timely submission gap is {_fmt_range_pp(d_gap['lower'], d_gap['upper'])}, "
                f"while passing state at the stop flips to {_fmt_range_pp(s_gap['lower'], s_gap['upper'])}. "
                f"This reversal holds across every completion of missing fields."
            ),
            "action": "Report timely submission and workspace passing state separately; do not treat timeout states as delivered patches.",
        })
    else:
        findings.append({
            "rule_id": "P003",
            "severity": "pass",
            "title": "No strict delivery-vs-state reversal detected",
            "detail": f"Timely delivery gap {_fmt_range_pp(d_gap['lower'], d_gap['upper'])} vs passing state {_fmt_range_pp(s_gap['lower'], s_gap['upper'])}.",
        })
    counts = {
        "critical": sum(1 for f in findings if f["severity"] == "critical"),
        "warning": sum(1 for f in findings if f["severity"] == "warning"),
        "pass": sum(1 for f in findings if f["severity"] == "pass"),
    }
    return {
        "mode": "budget",
        "meta": {"benchmark": benchmark, "left": left_s, "right": right_s, "summary_line": f"Capped execution (cap={chosen_cap}) · {res['common_items']} common tasks", "source": source_desc},
        "verdict": findings[0]["title"] + ": " + findings[0]["detail"],
        "counts": counts,
        "kpis": [
            {"label": "Timely Submission Gap", "value": _fmt_range_pp(d_gap["lower"], d_gap["upper"]), "note": f"{left_s} − {right_s}", "tone": "warn" if res["robust_reversal"] else "ok"},
            {"label": "Passing State Gap", "value": _fmt_range_pp(s_gap["lower"], s_gap["upper"]), "note": "At step stop", "tone": "danger" if res["robust_reversal"] else "ok"},
            {"label": "Common Tasks", "value": f"{res['common_items']}/{res['items']}", "note": f"Cap = {chosen_cap}", "tone": "ok"},
        ],
        "gap_chart": {
            "left": left_s, "right": right_s, "unit": "pp",
            "caption": f"Gap = {left_s} minus {right_s} in percentage points at cap={chosen_cap}.",
            "rows": [
                {"label": "Submitted by cap & passed", "sublabel": "Strict delivery", "low": d_gap["lower"] * 100, "high": d_gap["upper"] * 100, "display": _fmt_range_pp(d_gap["lower"], d_gap["upper"]), "tone": "ok"},
                {"label": "Passing state at stop", "sublabel": "Includes undelivered", "low": s_gap["lower"] * 100, "high": s_gap["upper"] * 100, "display": _fmt_range_pp(s_gap["lower"], s_gap["upper"]), "tone": "danger" if res["robust_reversal"] else "neutral"},
            ],
        },
        "findings": findings,
        "follow_up_ids": [f"{u['system']}:{u['item']}" for u in res["unresolved_slots"]],
    }


def _run_binary_or_repeat_lint(
    rows: list[dict[str, Any]],
    meta: dict[str, Any],
    *,
    left: str | None,
    right: str | None,
    condition: str | None,
    benchmark: str,
    source_desc: str,
) -> dict[str, Any]:
    adapters_mod = _import_mod("adapters")
    repeats_mod = _import_mod("repeat_analysis")
    design_study = _import_mod("design_study")

    conditions = sorted({str(r.get("condition") or "default") for r in rows})
    if condition:
        if condition not in conditions:
            raise ValueError(f"Condition {condition!r} not found. Available: {', '.join(conditions)}")
        chosen_cond = condition
    elif len(conditions) == 1:
        chosen_cond = conditions[0]
    else:
        # Pick the condition with the most rows and mention it clearly.
        by_c = defaultdict(int)
        for r in rows:
            by_c[str(r.get("condition") or "default")] += 1
        chosen_cond = sorted(by_c.keys(), key=lambda c: (-by_c[c], c))[0]

    cond_rows = [r for r in rows if str(r.get("condition") or "default") == chosen_cond]
    disagree_info = _check_score_field_disagreement(cond_rows, adapters_mod)
    left_s, right_s, all_systems = _select_systems(cond_rows, left, right)

    # Check multi-system ceiling saturation across all systems in this condition
    sys_rates: dict[str, float] = {}
    for sys_name in all_systems:
        s_rows = [r for r in cond_rows if r.get("system") == sys_name and r.get("score") is not None]
        if s_rows:
            sys_rates[sys_name] = sum(float(r["score"]) for r in s_rows) / len(s_rows)
    saturated_systems = [s for s, v in sys_rates.items() if v >= 0.95]

    scoped = [r for r in cond_rows if r.get("system") in (left_s, right_s)]
    seen_trials: dict[tuple[str, str], int] = {}
    all_numeric = True
    records: list[dict[str, Any]] = []
    ungraded_ids: dict[str, list[str]] = {left_s: [], right_s: []}
    ungraded_reasons: dict[str, int] = defaultdict(int)
    per_sys_task: dict[str, dict[str, list[int | None]]] = {left_s: defaultdict(list), right_s: defaultdict(list)}

    for r in scoped:
        s, item = str(r["system"]), str(r["item"])
        trial = r.get("trial")
        if trial is None or str(trial).strip() == "":
            t_str = str(seen_trials.get((s, item), 0))
            seen_trials[(s, item)] = seen_trials.get((s, item), 0) + 1
            all_numeric = False
        else:
            t_str = str(trial).strip()
            if not t_str.isdigit():
                all_numeric = False
        sc = r.get("score")
        st = r.get("status") or ("ungraded" if sc is None else "graded")
        if st == "ungraded" or sc is None:
            score_val = None
            ungraded_ids[s].append(item)
            if r.get("_swebench_state"):
                ungraded_reasons[str(r["_swebench_state"])] += 1
        else:
            score_val = int(sc) if sc in (0, 1, 0.0, 1.0) else (1 if float(sc) >= 0.5 else 0)
        per_sys_task[s][item].append(score_val)
        records.append({
            "system": s, "item": item, "trial": t_str, "score": score_val,
            "status": "ungraded" if score_val is None else "graded",
            "version": "v1", "condition": chosen_cond, "cluster": item,
        })

    order_mode = "trial_numeric" if (meta.get("has_explicit_trial") and all_numeric) else "none"
    profile = {
        "benchmark": {"name": benchmark, "version": "v1"},
        "score_scale": {"kind": "binary"},
        "columns": {"trial": "trial"},
        "resampling": {"unit": "item", "justification": "Paired task resampling"},
    }
    base_spec = {"left": left_s, "right": right_s, "missing": "bounds", "order": order_mode, "stopping": "fixed"}
    fk = repeats_mod.feasible_k(records, profile, {**base_spec, "metric": "any"})
    max_common_k = min(fk["max_common_k"] or 1, 10)

    # Single-attempt exact bounds AND naive 0-filled surface comparison
    res_single_bounds = repeats_mod.compare(records, profile, {**base_spec, "metric": "single", "k": 1}, draws=2000, seed=17)
    res_single_zero = repeats_mod.compare(records, profile, {**base_spec, "missing": "failure", "metric": "single", "k": 1}, draws=2000, seed=17)

    cov = res_single_bounds["coverage"]
    common_tasks = cov["common_items"]
    total_tasks = cov["total_items"]
    left_ungraded = cov["left"]["ungraded_trials"]
    right_ungraded = cov["right"]["ungraded_trials"]
    total_ungraded = left_ungraded + right_ungraded

    # Surface (missing=0) vs Bounds
    s_lo, s_hi = res_single_bounds["bounds"]["difference_left_minus_right"]
    z_gap = res_single_zero["bounds"]["difference_left_minus_right"][0]
    z_left = res_single_zero["bounds"]["left"][0]
    z_right = res_single_zero["bounds"]["right"][0]
    b_left = res_single_bounds["bounds"]["left"]
    b_right = res_single_bounds["bounds"]["right"]
    ci_single = res_single_bounds["percentile_95_interval"]

    findings: list[dict[str, Any]] = []
    follow_up_ids = list(dict.fromkeys(ungraded_ids[left_s] + ungraded_ids[right_s]))

    # Rule E001 / W005: Missing grades
    if total_ungraded > 0:
        crosses_zero = (s_lo <= 0.0 <= s_hi) and (s_lo < s_hi)
        surface_claims_winner = abs(z_gap) > 1e-9
        reason_tag = f" ({', '.join(f'{k}={v}' for k, v in ungraded_reasons.items())})" if ungraded_reasons else ""
        if crosses_zero and surface_claims_winner:
            surface_winner = left_s if z_gap > 0 else right_s
            findings.append({
                "rule_id": "E001",
                "severity": "critical",
                "title": "Missing-grade illusion: treating ungraded tasks as 0 fakes a decisive winner",
                "detail": (
                    f"Scoring {total_ungraded} ungraded attempt(s){reason_tag} as 0 gives {surface_winner} a "
                    f"{_fmt_pp(abs(z_gap))} lead ({_fmt_pct(z_left)} vs {_fmt_pct(z_right)}). "
                    f"Keeping them ungraded yields exact completion bounds of {_fmt_range_pp(s_lo, s_hi)}, "
                    f"which cross 0 — the ranking is unresolved."
                ),
                "sample_ids": follow_up_ids,
                "action": f"Inspect or rerun the {len(follow_up_ids)} ungraded task IDs instead of silently scoring missing logs as failures.",
            })
        else:
            findings.append({
                "rule_id": "W005",
                "severity": "warning",
                "title": "Ungraded records widen the exact gap interval",
                "detail": (
                    f"{total_ungraded} ungraded attempt(s){reason_tag} shift the single-attempt gap from "
                    f"{_fmt_pp(z_gap)} (zero-filled) to {_fmt_range_pp(s_lo, s_hi)}."
                ),
                "sample_ids": follow_up_ids,
                "action": "Report completion bounds alongside zero-filled scores.",
            })

    # Rule E004: Denominator mismatch
    overlap_ratio = common_tasks / total_tasks if total_tasks else 0.0
    if total_tasks > 0 and overlap_ratio < 0.8:
        findings.append({
            "rule_id": "E004",
            "severity": "critical",
            "title": "Mismatched denominators: systems share fewer than 80% of tasks",
            "detail": f"Only {common_tasks}/{total_tasks} ({overlap_ratio*100:.1f}%) tasks have records for both systems. Comparing separate averages mixes task difficulty with model quality.",
            "sample_ids": [e["item"] for e in cov["excluded_items"][:10]],
            "action": "Restrict comparisons to the paired task intersection or complete missing runs.",
        })
    elif total_tasks > 0:
        findings.append({
            "rule_id": "P001",
            "severity": "pass",
            "title": "Matched task denominator verified",
            "detail": f"{common_tasks}/{total_tasks} ({overlap_ratio*100:.1f}%) tasks paired across both systems.",
        })

    # Repeat-depth checks (when max_common_k >= 2 or max attempts >= 2)
    l_min, l_max = cov["left"]["min_attempts"], cov["left"]["max_attempts"]
    r_min, r_max = cov["right"]["min_attempts"], cov["right"]["max_attempts"]
    if (l_min, l_max) != (r_min, r_max):
        findings.append({
            "rule_id": "W002",
            "severity": "warning",
            "title": "Unequal trial counts per task bias raw pass@k comparisons",
            "detail": f"{left_s} has {l_min}–{l_max} attempt(s)/task vs {right_s} with {r_min}–{r_max} attempt(s)/task. Compare only at matched common depths k ≤ {max_common_k}.",
            "action": f"Use unbiased without-replacement subset averages at matched depth k = {max_common_k}.",
        })

    repeat_chart = None
    table_rows = [
        ["One attempt (pass@1)", _fmt_range_pct(*b_left), _fmt_range_pct(*b_right), _fmt_range_pp(s_lo, s_hi),
         f"[{ci_single[0]*100:+.2f}, {ci_single[1]*100:+.2f}]" if ci_single else "—"],
    ]
    gap_rows = []
    if total_ungraded > 0:
        gap_rows.append({"label": "Surface (ungraded = 0)", "sublabel": "Naive leaderboard", "low": z_gap * 100, "high": z_gap * 100, "display": _fmt_pp(z_gap), "tone": "danger" if (s_lo <= 0 <= s_hi and abs(z_gap) > 1e-9) else "neutral"})
        gap_rows.append({"label": "Exact Completion Bounds", "sublabel": f"{total_ungraded} ungraded preserved", "low": s_lo * 100, "high": s_hi * 100, "display": _fmt_range_pp(s_lo, s_hi), "tone": "danger" if (s_lo <= 0 <= s_hi) else "ok"})
    else:
        lo_ci, hi_ci = (ci_single[0] * 100, ci_single[1] * 100) if ci_single else (z_gap * 100, z_gap * 100)
        gap_rows.append({"label": "One attempt (pass@1)", "sublabel": "95% paired task CI" if ci_single else "Exact gap", "low": lo_ci, "high": hi_ci, "point": z_gap * 100, "display": _fmt_pp(z_gap), "tone": "ok" if (lo_ci > 0 or hi_ci < 0) else "neutral"})

    if max_common_k >= 2:
        ks = list(range(1, max_common_k + 1))
        l_any_pts, r_any_pts, l_all_pts, r_all_pts = [], [], [], []
        any_max_res = None
        all_max_res = None
        for k in ks:
            r_any = repeats_mod.compare(records, profile, {**base_spec, "metric": "any", "k": k}, draws=2000, seed=17)
            r_all = repeats_mod.compare(records, profile, {**base_spec, "metric": "all", "k": k}, draws=2000, seed=17)
            l_any_pts.append(100.0 * sum(r_any["bounds"]["left"]) / 2)
            r_any_pts.append(100.0 * sum(r_any["bounds"]["right"]) / 2)
            l_all_pts.append(100.0 * sum(r_all["bounds"]["left"]) / 2)
            r_all_pts.append(100.0 * sum(r_all["bounds"]["right"]) / 2)
            if k == max_common_k:
                any_max_res, all_max_res = r_any, r_all

        repeat_chart = {
            "left": left_s, "right": right_s, "ks": ks,
            "left_any": l_any_pts, "right_any": r_any_pts,
            "left_all": l_all_pts, "right_all": r_all_pts,
            "caption": f"Dashed = pass@k (at least one of k). Solid = pass^k (all of k). Common depth k = 1..{max_common_k} across {common_tasks} matched tasks.",
        }

        a_lo, a_hi = any_max_res["bounds"]["difference_left_minus_right"]
        p_lo, p_hi = all_max_res["bounds"]["difference_left_minus_right"]
        a_ci = any_max_res["percentile_95_interval"]
        p_ci = all_max_res["percentile_95_interval"]
        table_rows.append([
            f"At least one of {max_common_k} (pass@{max_common_k})",
            _fmt_range_pct(*any_max_res["bounds"]["left"]),
            _fmt_range_pct(*any_max_res["bounds"]["right"]),
            _fmt_range_pp(a_lo, a_hi),
            f"[{a_ci[0]*100:+.2f}, {a_ci[1]*100:+.2f}]" if a_ci else "—",
        ])
        table_rows.append([
            f"All of {max_common_k} (pass^{max_common_k})",
            _fmt_range_pct(*all_max_res["bounds"]["left"]),
            _fmt_range_pct(*all_max_res["bounds"]["right"]),
            _fmt_range_pp(p_lo, p_hi),
            f"[{p_ci[0]*100:+.2f}, {p_ci[1]*100:+.2f}]" if p_ci else "—",
        ])
        a_mid = (a_lo + a_hi) / 2
        p_mid = (p_lo + p_hi) / 2
        gap_rows.append({
            "label": f"pass@{max_common_k} (any of {max_common_k})",
            "sublabel": "Best-of-k capability",
            "low": (a_ci[0] * 100 if a_ci else a_lo * 100),
            "high": (a_ci[1] * 100 if a_ci else a_hi * 100),
            "point": a_mid * 100,
            "display": _fmt_range_pp(a_lo, a_hi),
            "tone": "warn" if a_mid * p_mid < 0 else "neutral",
        })
        gap_rows.append({
            "label": f"pass^{max_common_k} (all of {max_common_k})",
            "sublabel": "Consistent reliability",
            "low": (p_ci[0] * 100 if p_ci else p_lo * 100),
            "high": (p_ci[1] * 100 if p_ci else p_hi * 100),
            "point": p_mid * 100,
            "display": _fmt_range_pp(p_lo, p_hi),
            "tone": "danger" if a_mid * p_mid < 0 else "ok",
        })

        # Rule W001: pass@k vs pass^k winner flip
        if (a_hi < 0 and p_lo > 0) or (a_lo > 0 and p_hi < 0):
            any_winner = left_s if a_lo > 0 else right_s
            all_winner = left_s if p_lo > 0 else right_s
            findings.append({
                "rule_id": "W001",
                "severity": "warning",
                "title": f"pass@{max_common_k} and pass^{max_common_k} pick opposite winners",
                "detail": (
                    f"{any_winner} leads on pass@{max_common_k} ({_fmt_range_pp(a_lo, a_hi)}), "
                    f"whereas {all_winner} leads on pass^{max_common_k} ({_fmt_range_pp(p_lo, p_hi)}) on the exact same {common_tasks} tasks."
                ),
                "action": f"Report both pass@{max_common_k} and pass^{max_common_k}; state whether deployment needs one lucky try or reliable delivery.",
            })

        # Rule W003: Pseudoreplication CI shrinkage on repeated paired tasks
        per_task_diffs: list[list[float]] = []
        common_item_ids = sorted(per_sys_task[left_s].keys() & per_sys_task[right_s].keys())
        for item in common_item_ids:
            lv = [x for x in per_sys_task[left_s][item] if x is not None]
            rv = [x for x in per_sys_task[right_s][item] if x is not None]
            m = min(len(lv), len(rv))
            if m >= 2:
                per_task_diffs.append([float(lv[i] - rv[i]) for i in range(m)])
        pseudo = _paired_bootstrap_compare(per_task_diffs)
        if pseudo and (pseudo["width_shrinkage"] >= 0.15 or pseudo["false_significance"]):
            c_lo, c_hi = pseudo["cluster_ci"]
            n_lo, n_hi = pseudo["naive_ci"]
            findings.append({
                "rule_id": "W003",
                "severity": "warning",
                "title": f"Pseudoreplication: naive row-level CI is {pseudo['width_shrinkage']*100:.0f}% too narrow",
                "detail": (
                    f"Treating {pseudo['n_obs']} repeated rows as independent yields a 95% CI of "
                    f"[{n_lo*100:+.2f}, {n_hi*100:+.2f}] pp vs task-clustered [{c_lo*100:+.2f}, {c_hi*100:+.2f}] pp across {pseudo['n_tasks']} tasks."
                    + (" Naive resampling falsely excludes zero!" if pseudo["false_significance"] else "")
                ),
                "action": "Cluster bootstrap resampling at the task/capsule level rather than over individual repeat rows.",
            })

        # Rule I001: Budget hint
        bo = design_study.budget_only("nested", max(common_tasks * 2, 100), max_common_k, common_tasks * max_common_k, 0, 1)
        if bo is not None:
            findings.append({
                "rule_id": "I001",
                "severity": "info",
                "title": f"Budget hint: breadth ({bo['n']} tasks × 1 run) dominates {common_tasks} × {max_common_k} when task setup cost is 0",
                "detail": "For estimating mean score differences under zero per-task setup cost, sampling more distinct tasks with 1 run each minimizes finite-panel error across every variance decomposition.",
                "action": "Use `evalskill plan allocate` if task preparation has a non-zero setup cost or if you target pass^k.",
            })

    # Rule W006: Conflicting score columns in same table
    if disagree_info:
        findings.append({
            "rule_id": "W006",
            "severity": "warning",
            "title": f"Score-field mismatch: {disagree_info['col_a']} disagrees with {disagree_info['col_b']} on {disagree_info['disagreements']} rows",
            "detail": f"Inspected {disagree_info['compared']} graded rows in split '{chosen_cond}': {disagree_info['disagreements']} rows have conflicting binary outcomes between `{disagree_info['col_a']}` and `{disagree_info['col_b']}`.",
            "sample_ids": disagree_info["sample_ids"],
            "action": "Audit which column reflects the official grader and verify whether harness parse errors caused the discrepancy.",
        })

    # Rule W004: Ceiling saturation
    if len(all_systems) >= 3 and saturated_systems:
        findings.append({
            "rule_id": "W004",
            "severity": "warning",
            "title": f"Ceiling saturation: {len(saturated_systems)}/{len(all_systems)} systems exceed 95% pass rate",
            "detail": f"Saturated systems in '{chosen_cond}': {', '.join(f'{s} ({sys_rates[s]*100:.1f}%)' for s in saturated_systems[:4])}. Frontier rankings compress onto a tiny tail of remaining hard items.",
            "action": "Run `evalskill audit irt` on the full model × task matrix to inspect item discrimination and top-k rank stability.",
        })

    # Task breakdown bar (paired items)
    both_pass = left_only_win = right_only_win = both_fail = any_ungraded_item = 0
    for item in sorted(per_sys_task[left_s].keys() | per_sys_task[right_s].keys()):
        lv = per_sys_task[left_s].get(item, [])
        rv = per_sys_task[right_s].get(item, [])
        if not lv or not rv or any(x is None for x in lv) or any(x is None for x in rv):
            any_ungraded_item += 1
            continue
        lm, rm = sum(lv) / len(lv), sum(rv) / len(rv)
        if lm == 1.0 and rm == 1.0:
            both_pass += 1
        elif lm == 0.0 and rm == 0.0:
            both_fail += 1
        elif lm >= rm:
            left_only_win += 1
        else:
            right_only_win += 1

    counts = {
        "critical": sum(1 for f in findings if f["severity"] == "critical"),
        "warning": sum(1 for f in findings if f["severity"] == "warning"),
        "pass": sum(1 for f in findings if f["severity"] == "pass"),
    }
    crit_f = next((f for f in findings if f["severity"] == "critical"), None)
    warn_f = next((f for f in findings if f["severity"] == "warning"), None)
    if crit_f:
        verdict = f"{crit_f['title']} — {crit_f['detail']}"
    elif warn_f:
        verdict = f"{warn_f['title']} — {warn_f['detail']}"
    else:
        verdict = f"Clean paired comparison across {common_tasks} tasks: {left_s} vs {right_s} gap is {_fmt_range_pp(s_lo, s_hi)}."

    kpis = [
        {"label": "Surface Gap (0-filled)", "value": _fmt_pp(z_gap), "note": f"{_fmt_pct(z_left)} vs {_fmt_pct(z_right)}",
         "tone": "danger" if (total_ungraded > 0 and s_lo <= 0 <= s_hi and abs(z_gap) > 1e-9) else ""},
        {"label": "Exact Bounds / Reality", "value": _fmt_range_pp(s_lo, s_hi),
         "note": f"{total_ungraded} ungraded preserved" if total_ungraded else f"k=1 across {common_tasks} tasks",
         "tone": "danger" if (total_ungraded > 0 and s_lo <= 0 <= s_hi) else "ok"},
        {"label": "Matched Tasks", "value": f"{common_tasks}/{total_tasks}",
         "note": f"depths {l_min}–{l_max} vs {r_min}–{r_max}", "tone": "ok" if overlap_ratio >= 0.8 else "danger"},
        {"label": "Follow-Up Tasks", "value": str(len(follow_up_ids)),
         "note": "Ungraded / missing logs" if follow_up_ids else "Zero missing grades",
         "tone": "warn" if follow_up_ids else "ok"},
    ]
    if max_common_k >= 2 and total_ungraded == 0:
        # Highlight pass@k vs pass^k directly in KPI cards!
        a_lo, a_hi = any_max_res["bounds"]["difference_left_minus_right"]
        p_lo, p_hi = all_max_res["bounds"]["difference_left_minus_right"]
        flipped = (a_hi < 0 and p_lo > 0) or (a_lo > 0 and p_hi < 0)
        kpis = [
            {"label": f"pass@{max_common_k} Gap (any)", "value": _fmt_range_pp(a_lo, a_hi),
             "note": f"{_fmt_range_pct(*any_max_res['bounds']['left'])} vs {_fmt_range_pct(*any_max_res['bounds']['right'])}",
             "tone": "warn" if flipped else ""},
            {"label": f"pass^{max_common_k} Gap (all)", "value": _fmt_range_pp(p_lo, p_hi),
             "note": f"{_fmt_range_pct(*all_max_res['bounds']['left'])} vs {_fmt_range_pct(*all_max_res['bounds']['right'])}",
             "tone": "danger" if flipped else "ok"},
            {"label": "Matched Tasks × Depth", "value": f"{common_tasks} × {max_common_k}",
             "note": f"Split: {chosen_cond}", "tone": "ok"},
            {"label": "Flags Triggered", "value": f"{counts['critical']}C · {counts['warning']}W",
             "note": "See diagnostic cards below", "tone": "warn" if counts["warning"] else "ok"},
        ]

    return {
        "mode": "binary_repeat",
        "meta": {
            "benchmark": benchmark,
            "left": left_s,
            "right": right_s,
            "condition": chosen_cond,
            "summary_line": f"Split: {chosen_cond} · {common_tasks}/{total_tasks} tasks · max common depth k={max_common_k}",
            "source": source_desc,
        },
        "verdict": verdict,
        "counts": counts,
        "kpis": kpis,
        "gap_chart": {"left": left_s, "right": right_s, "unit": "pp", "caption": f"Gap = {left_s} minus {right_s} in percentage points.", "rows": gap_rows},
        "repeat_chart": repeat_chart,
        "breakdown_bar": {"segments": [
            {"label": "Both pass", "count": both_pass, "color": "#10b981"},
            {"label": f"{left_s[:18]} leads", "count": left_only_win, "color": "#2563eb"},
            {"label": f"{right_s[:18]} leads", "count": right_only_win, "color": "#8b5cf6"},
            {"label": "Both fail", "count": both_fail, "color": "#a1a1aa"},
            {"label": "Ungraded / missing", "count": any_ungraded_item, "color": "#f59e0b"},
        ]},
        "findings": findings,
        "table": {
            "title": "Paired Metric Comparison",
            "headers": ["Metric", left_s, right_s, "Gap (pp)", "95% Task CI (pp)"],
            "rows": table_rows,
        },
        "follow_up_ids": follow_up_ids,
    }


def run_check(
    inputs: list[str | Path],
    *,
    output: Path | None = None,
    left: str | None = None,
    right: str | None = None,
    before: str | None = None,
    after: str | None = None,
    condition: str | None = None,
    scale: tuple[float, float] | None = None,
    cap: int | None = None,
    total_tasks: int | None = None,
    benchmark: str | None = None,
    fmt: str = "auto",
    metric_name: str | None = None,
    column_overrides: dict[str, str] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Run auto-detected EvalSkill X-Ray lint suite and optionally write HTML + JSON bundle."""
    adapters_mod = _import_mod("adapters")
    visual_mod = _import_mod("xray_visual")

    rows, meta = adapters_mod.load_records(
        inputs, fmt=fmt, metric=metric_name, column_overrides=column_overrides, total_tasks=total_tasks,
    )
    if not rows:
        raise ValueError("No evaluation rows found in the supplied input(s).")

    source_desc = ", ".join(meta["sources"])
    bench_name = benchmark or (
        "SWE-bench Lite" if "swebench-results" in meta["formats"] and any("lite" in s.lower() for s in meta["sources"])
        else ("SWE-bench" if any(f.startswith("swebench") for f in meta["formats"]) else Path(meta["sources"][0]).stem)
    )

    judges = {str(r["judge"]) for r in rows if r.get("judge")}
    has_budget = any(r.get("submitted") is not None for r in rows) and (cap is not None or any(r.get("cap") is not None for r in rows))

    if len(judges) >= 2:
        report = _run_judge_lint(rows, left=left, right=right, before=before, after=after, scale=scale, benchmark=bench_name, source_desc=source_desc)
    elif has_budget:
        report = _run_budget_lint(rows, left=left, right=right, cap=cap, benchmark=bench_name, source_desc=source_desc)
    else:
        report = _run_binary_or_repeat_lint(rows, meta, left=left, right=right, condition=condition, benchmark=bench_name, source_desc=source_desc)

    if output is not None:
        if output.exists():
            if not overwrite:
                raise ValueError(f"Output directory already exists: {output}. Pass --overwrite or choose a fresh path.")
            shutil.rmtree(output)
        output.mkdir(parents=True, exist_ok=True)
        html_path = output / "xray_report.html"
        json_path = output / "xray_summary.json"
        follow_path = output / "follow_up.json"
        pr_path = output / "pr_comment.md"
        html_path.write_text(visual_mod.render_html(report), encoding="utf-8")
        json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        follow_path.write_text(json.dumps({"benchmark": bench_name, "follow_up_ids": report["follow_up_ids"]}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        pr_path.write_text(visual_mod.render_pr_comment(report), encoding="utf-8")
        report["artifacts"] = {
            "output_dir": str(output),
            "html": str(html_path),
            "json": str(json_path),
            "follow_up": str(follow_path),
            "pr_comment": str(pr_path),
        }
    return report
