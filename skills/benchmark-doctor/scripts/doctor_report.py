"""Build the human report and record-level follow-up list from the same results."""
from fractions import Fraction
from question_report import _label as label, as_html


def _num(x):
    if x is None:
        return "unavailable"
    return f"{x:+.4g}" if x else "0"


def _range(a, b, fmt=_num):
    if a == b:
        return fmt(a)
    if fmt(a) == fmt(b):
        return f"[{a}, {b}]"
    return f"[{fmt(a)}, {fmt(b)}]"


def _table(rows):
    def line(row):
        return "| " + " | ".join(map(str, row)) + " |"
    return "\n".join([line(rows[0]), line(["---"] * len(rows[0]))] + [line(row) for row in rows[1:]])


def _version(q, r):
    levels = r["unchanged"]
    def count(k):
        v = levels[k]
        return _range(v["lower"], v["upper"], str)
    lead = (f"{r['shared']} IDs recur. Of these, {count('content')} match on wording, reference and options. "
            f"Adding environment and grader leaves {count('full')} matching IDs." if r["shared"] else
            "These manifests have no common ID. A paired comparison needs a verified crosswalk.")
    pending = r["details"]["follow_up"]
    blocks = [lead, f"{label(q['before'])} has {r['before_count']} IDs ({r['before_only']} unique to it). "
              f"{label(q['after'])} has {r['after_count']} ({r['after_only']} unique to it). "
              f"Wording and reference agree on {count('wording_reference')} shared IDs.",
              _table([["Across shared IDs", "Same", "Different", "Unknown"]] +
                     [[f.title(), x["same"], x["changed"], x["unknown"]] for f, x in r["fields"].items()]),
              f"Among the three content fields, {r['wording_only']} IDs have confirmed wording-only edits. "
              f"{len(r['rename_candidates'])} cross-ID content matches merit a rename check. "
              "To measure system improvement, compare systems on the same release and grading protocol."]
    if pending:
        names = ", ".join(label(x["item"]) for x in pending[:8])
        blocks.append(f"Pending checks ({len(pending)} IDs) include {names}.")
    return blocks, dict(unresolved_matches=pending, nested_checks=r["details"]["nested_checks"],
                        rename_candidates=r["rename_candidates"],
                        before_only=r["details"]["before_only_ids"], after_only=r["details"]["after_only_ids"])


def _judge(q, r):
    fixed, target = r["fixed"], r["target"]
    if target:
        a, b = target["before_gap"], target["after_gap"]
        reverse = a[0] > 0 > b[1] or b[0] > 0 > a[1]
        lead = (f"Across {target['items']} items with both original answers, the gap goes from "
                f"{_range(*a)} to {_range(*b)}. Its change is {_range(*target['gap_change'])}.")
        if reverse:
            lead += " The ordering switches across all allowed completions."
        elif b[0] <= 0 <= b[1] and b[0] != b[1]:
            lead += " The original answers leave the new ordering unresolved."
    else:
        lead = "No item has both original answers. Separate averages cannot isolate a grading change."
    rows = [["Evidence", "Items", "Before gap", "After gap", "Change"]]
    for k, name in (("common", "Four grades by ID"), ("fixed", "Also matching answers")):
        c = r[k]
        rows.append([name, c["items"], _num(c["before"]["gap"]), _num(c["after"]["gap"]), _num(c["gap_change"])])
    grades = [["Recorded scores", "Before mean (n)", "After mean (n)", "Same hash", "Changed", "No hash"]]
    shifts = [["Matching answers on both sides", "Before mean", "After mean", "Up", "Down", "Unchanged"]]
    follow = []
    for side in ("left", "right"):
        h = r["coverage"][side]
        def grade(key):
            v = r["raw"][key][side]
            return f"{_num(v['mean'])} ({v['graded']}/{v['records']})"
        grades.append([side.title(), grade("before"), grade("after"), h["hash_match"], h["hash_changed"], h["hash_missing"]])
        shifts.append([side.title(), _num(fixed["before"][side]), _num(fixed["after"][side]),
                       *[fixed[side][s] for s in ("up", "down", "unchanged")]])
        ids = r["item_ids"][side]
        missing = {k: set(ids[k]) for k in ("before_ungraded", "after_ungraded", "before_only",
                                             "hash_changed", "hash_missing")}
        for item in r["item_ids"]["target"]:
            issues = [k for k, items in missing.items() if item in items]
            if issues:
                follow.append(dict(system=q[side], item=item, issues=issues))
    body = [lead, f"{label(q['before'])} → {label(q['after'])}. Scale {q['scale_min']} to {q['scale_max']}. "
            f"{r['items']} distinct item IDs in the supplied panel.", _table(rows), _table(grades)]
    if target:
        for stage, rule in target["ordering"].items():
            name = label(q[stage])
            left, right = rule["missing_left"], rule["missing_right"]
            if not left and not right:
                continue
            if rule["direction"] != "unresolved":
                winner = label(q[rule["direction"]])
                body.insert(1, f"Under {name}, {winner} leads for every allowed grade. "
                            "The missing grades affect the size of the gap only.")
                continue
            cut = rule["left_minus_right_missing_sum_cutoff"]
            value = Fraction(cut["numerator"], cut["denominator"])
            def describe(side, ids):
                example = ", ".join(label(item) for item in ids[:6])
                return f"{side} ({len(ids)} grades, IDs {example}{' …' if len(ids) > 6 else ''})"
            if left and right:
                subject = describe("left", left) + " minus the missing sum for " + describe("right", right)
                direction = "above"
            elif left:
                subject, direction = describe("left", left), "above"
            else:
                subject, direction, value = describe("right", right), "below", -value
            body.insert(1, f"Under {name}, the left system leads if the missing score sum for {subject} "
                        f"is {direction} {value}. Equality gives a tie. The other side of the cutoff favors the right system.")
    if fixed["items"]:
        body.append(_table(shifts))
    body.append(f"{len(follow)} system-item records need checking within the original-answer target. "
                "These are recorded comparisons. To infer a winner on new items, assess paired sampling uncertainty.")
    return body, dict(within_target=follow, membership=r["item_ids"],
                      ordering=target["ordering"] if target else None)


def _budget(q, r):
    if not r["common_items"]:
        lead = "No common items. The two collections do not yield a paired gap."
    elif r["robust_reversal"]:
        first = q["left"] if r["delivery"]["gap"]["lower"] > 0 else q["right"]
        second = q["right"] if first == q["left"] else q["left"]
        lead = (f"{label(first)} leads on timely submission. {label(second)} leads on passing state. "
                "Every completion of the missing fields preserves this switch. "
                "No missing grades are needed to resolve that direction on these records.")
    elif r["reversal"]:
        lead = "The ordering switches under the selected policy. The gap ranges leave its robustness unresolved."
    elif r["robust_reversal"] is False:
        lead = "A strict reversal between timely submission and passing state is ruled out on this panel."
    else:
        lead = "The marginal ranges alone do not resolve the ordering change."
    blocks = [lead, f"Cap {r['cap']}. {r['common_items']}/{r['items']} item IDs have records on both sides. "
              + ("Budget set at launch." if r["independent"] else "Graded prefixes of longer executions.")]
    if r["common_items"]:
        rows = [["Outcome", "Left (%)", "Right (%)", "Gap (pp)", "Possible gap (pp)"]]
        for k, name in (("delivery", "Submitted by cap and passed"), ("state", "Passing state at stop"),
                        ("undelivered", "Passing state without timely delivery")):
            d = r[k]
            def rate(side):
                c = d[side]
                fmt = lambda x: f"{x:.4g}"
                return (fmt(100 * c["value"]) if c["value"] is not None
                        else _range(100 * c["lower"], 100 * c["upper"], fmt))
            gap = d["gap"]
            rows.append([name, rate("left"), rate("right"),
                         _num(gap["value"] * 100) if gap["value"] is not None else "unresolved",
                         _range(gap["lower"] * 100, gap["upper"] * 100)])
        blocks.extend([_table(rows), "Gaps are left minus right in percentage points. " + r["weighting"] + " " +
                       ("Missing submission and state outcomes count as failures for their respective rates. "
                        "Passing without delivery is the difference of those rates." if q["missing"] == "failure" else
                        "A point is shown only if both bounds agree.")])
        totals = [["Recorded slots", "Submitted and passed", "State passed", "Passed without delivery"]]
        for side in ("left", "right"):
            row = [side.title()]
            for key in ("delivery", "state", "undelivered"):
                d = r[key][side]
                row.append(f"{d['passed']} / {d['total']} ({d['unknown']} unresolved)")
            totals.append(row)
        blocks.append(_table(totals))
    blocks.append(_table([["All records", "Used / total", "Unscored", "Not submitted", "Unknown submission", "Missing steps"]] +
                         [[s.title(), f"{v['used_records']} / {v['records']}", v["ungraded"], v["not_submitted"],
                           v["submission_unknown"], v["steps_missing"]] for s, v in r["coverage"].items()]))
    return blocks, dict(unresolved_slots=r["unresolved_slots"], excluded_items={
        s: v["excluded_items"] for s, v in r["coverage"].items()})


def render(payload):
    q = payload["request"]
    k = q["kind"]
    r = payload["results"][k]
    b = payload["benchmark"]
    for x, y in (("left", "right"), ("before", "after")):
        if x in q and label(q[x]) == label(q[y]):
            raise ValueError(f"{x} and {y} labels collide in the rendered report")
    titles = {"version": "Which items still match?", "judge": "Did the same answers score differently?",
              "budget": "Does the delivery rule change the ranking?"}
    title = "# " + ("SYNTHETIC DEMO · " if payload["data_origin"] == "synthetic" else "") + titles[k]
    blocks, checks = {"version": _version, "judge": _judge, "budget": _budget}[k](q, r)
    head = [title, f"EvalSkill · Benchmark Doctor · {label(b['name'])} · {label(b['version'])}"]
    if "left" in q:
        head.append(f"Left = {label(q['left'])} · Right = {label(q['right'])}. Gap = left minus right.")
    next_steps = r["next_information"] or ["No further records are needed for this calculation on this panel."]
    tail = ["**Next checks for complete values** · See follow_up.json for record IDs.",
            "\n".join("- " + label(s) for s in next_steps),
            "**Scope and method**", "\n".join("- " + label(s) for s in r["limits"]),
            "Declared source · " + label(payload["source"])]
    md = "\n\n".join(head + [blocks[0], "Context · " + label(payload["context"])] + blocks[1:] + tail) + "\n"
    html = as_html(md).replace("<title>Recorded performance", "<title>Benchmark Doctor")
    return md, html, dict(benchmark=b, context=payload["context"], request=q, data_origin=payload["data_origin"],
                          next_information=next_steps, records=checks)
