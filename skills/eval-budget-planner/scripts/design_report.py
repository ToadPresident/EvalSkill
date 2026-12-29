"""Render a finite-panel budget plan, with all predictions distinguished from observations."""
from question_report import _label as label, as_html


def _sensitivity(checks):
    notes = []
    for axis, check in checks.items():
        label_axis = "pilot task" if axis == "task" else "shared pilot judge"
        if check["status"] == "too_few":
            notes.append(f"Cannot remove one {label_axis} and still retain two.")
            continue
        if check["status"] == "work_limit":
            notes.append(f"Removing each {label_axis} exceeds the diagnostic work limit. "
                         "Sensitivity on this axis is unknown.")
            continue
        choices = check["choices"]
        counts = ", ".join(f"{c['n']} × {c['k']} ({c['count']}/{check['total']})" for c in choices[:6])
        if len(choices) > 6:
            counts += " and more in the result artifact"
        notes.append(f"Removing one {label_axis} at a time changed the choice in "
                     f"{check['changed']}/{check['total']} checks. Choices after tie breaking and "
                     f"fallback · {counts}. Ties with variation · {check['tied']}. "
                     f"No variation · {check['no_variation']}.")
    if any(check["status"] == "checked" for check in checks.values()):
        notes.append("The target and budget stay fixed. These counts describe the pilot's sensitivity. "
                     "They do not estimate the probability of winning on new data.")
    return notes


def render(payload):
    d = payload["results"]["design"]
    req = payload["request"]
    bench = payload["benchmark"]
    crossed = d["design"] == "crossed"
    depth = "judges" if crossed else "runs"
    action = ("Use the same judge set on every cached answer. Draw distinct judges once for the whole study."
              if crossed else "Sample runs independently for each system and task. Keep the task set common.")
    names = [label(s) for s in payload["systems"]]
    if len(set(names)) != len(names):
        raise ValueError("System labels collide in the rendered report")
    best = d["selected"]
    alt = d["naive_selected"]
    flat = d["status"] == "no_pilot_variation"
    heading = "# " + ("SYNTHETIC DEMO · " if payload["data_origin"] == "synthetic" else "")
    heading += "How should we spend the next evaluation budget?"
    count = best["k"]
    choice = f"{best['n']} tasks × {count} {depth[:-1] if count==1 else depth} per task"
    if flat:
        lead = (f"The pilot contains no variation for planning. Use {choice} only as a breadth-first fallback. "
                "An all-zero projection cannot establish perfect precision.")
    elif len(d["same_projected_loss_depths"]) > 1:
        lead = (f"Several depths have equal projected error to numerical precision. "
                f"The broader tied design is {choice}.")
    else:
        lead = (f"The pilot favors {choice}. The projected root mean squared error of pairwise score "
                f"differences is {100 * best['predicted_rmse']:.3f}% of the score scale span.")
    checks = d.get("leave_one", {})
    if any(c.get("changed") for c in checks.values()):
        lead += " The choice changes after a single deletion. Keep the fixed alternatives under consideration."
    elif any(c.get("no_variation") or c.get("tied") for c in checks.values()):
        lead += " Some deletions leave no unique choice supported by the pilot."
    fixed = d["candidates"][:2]
    options = ", ".join(f"{c['n']} × {c['k']} ({c['cost']} units)" for c in fixed)
    compare = "Fixed options within the new budget · " + options + ". "
    if flat:
        compare += "This pilot cannot distinguish the alternatives."
    elif best["k"] <= 2:
        compare += "The selected plan is itself a fixed option. This pilot shows no gain over that option."
    elif any(f"{100*c['predicted_rmse']:.3f}" == f"{100*best['predicted_rmse']:.3f}" for c in fixed):
        compare += "A fixed option matches the selected error to the displayed precision."
    else:
        compare += "The projected improvement over these options still needs validation on separate data."
    first = [heading, f"EvalSkill · Benchmark Doctor · {label(bench['name'])} · {label(bench['version'])}",
             lead, compare, *_sensitivity(checks),
             "Choose the same tasks by simple random sampling without replacement. " + action,
             f"Per system, the new plan uses {best['cost']} of {req['budget']} units. "
             f"Each task costs {req['setup']} to prepare plus {req['unit']} per observation. "
             f"The separate {d['pilot_tasks']} × {d['pilot_depth']} pilot costs {d['pilot_cost']}. "
             f"Combined cost is {d['cost_with_pilot']} per system.",
             f"Target panel · {d['target_tasks']} new tasks × {d['target_depth']} {depth}. "
             f"The loss is the mean squared error across {d['pairs']} equally weighted system pairs, "
             "relative to their full panel score differences. It does not measure agreement with an external gold standard.",
             f"Alternative using uncorrected pilot variation · {alt['n']} × {alt['k']}."]
    direct = d.get("budget_only")
    if direct is not None:
        first.insert(2, f"Cost-only check · {direct['n']} × {direct['k']} ({direct['cost']} units) "
                     "minimizes the projected loss for every nonnegative variance decomposition "
                     "in this menu. A fresh pilot is unnecessary for that choice. "
                     "Estimating the error still requires evidence.")
    elif crossed:
        first.append("This design uses one shared judge panel. If assignment is flexible, "
                     "also evaluate a rotation that keeps the same judges across systems within each task. "
                     "Its risk is outside this menu.")
    first.append("If pilot items count toward the target, this separate-panel projection does not apply. "
                 "Predefine how the pilot and follow-up scores will be weighted and evaluate the combined estimator.")
    if d["clipped"]:
        first.append("Pilot uncertainty · The following estimated components fell below zero and were clipped — "
                     + ", ".join(d["clipped"]) + ". Treat the choice as provisional.")
    options = ", ".join(f"{x['n']} × {x['k']} ({x['cost']} units)" for x in d["fixed_without_pilot"])
    first.append("If the pilot still has to be purchased, compare against spending that money directly. "
                 "Fixed options at the combined budget ceiling include " + options + ". "
                 "The pilot projection alone cannot show a saving against them.")
    rows = [f"| Tasks | {depth.title()} per task | Cost per system | Projected RMSE (% of span) |",
            "| --- | --- | --- | --- |"]
    for c in d["candidates"]:
        err = "unresolved" if flat else f"{100 * c['predicted_rmse']:.3f}"
        rows.append(f"| {c['n']} | {c['k']} | {c['cost']} | {err} |")
    parts = ", ".join(f"{k} {v:.6g}" for k,v in d["raw_components"].items())
    tail = ["\n".join(rows), f"Pilot variance components on the unit scale · {parts}. "
            "Negative estimates are set to zero in the projection.",
            "This decision study assumes exchangeable pilot and target conditions. "
            "The projection is model-based. Check against held-out outcomes before using it to claim savings. "
            "If the aim is to rank close systems or measure repeated success, select a loss for that aim.",
            "Systems · " + ", ".join(names), "Context · " + label(payload["context"]),
            "Declared source · " + label(payload["source"])]
    md = "\n\n".join(first + tail) + "\n"
    return md, as_html(md).replace("<title>Recorded performance", "<title>Benchmark Doctor · Design study")
