"""Render a deterministic reader-facing comparison from the host's executed results."""
from html import escape, unescape
import re
import unicodedata


def _label(text):
    # Preserve table structure, even for identifiers containing newlines or pipes.
    clean = "".join(" " if unicodedata.category(ch) in {"Cc", "Cf"} else ch for ch in text)
    clean = escape(" ".join(clean.split()), quote=False)
    return re.sub(r"[\\`*_{}\[\]|~$!#]", lambda m: f"&#{ord(m[0])};", clean)


def _name(row):
    k = row["k"]
    return {"single": "One attempt", "any": f"At least one of {k}",
            "all": f"All of {k}", "first_all": f"All of the first {k}"}[row["metric"]]


def _points(number):
    if 0 < abs(number) < 0.00005:
        return f"{100 * number:+.2g}"
    return f"{100 * number:+.2f}" if number else "0.00"


def _ends(pair, fmt, *, interval=False):
    if pair is None:
        return "—"
    lo, hi = pair
    if lo == hi and not interval:
        return fmt(lo)
    if lo != hi and fmt(lo) == fmt(hi):
        return f"≈{fmt(lo)} (range below display precision)"
    return f"[{fmt(lo)}, {fmt(hi)}]"


def _pair(value):
    return None if value is None else (value["lower"], value["upper"])


def _record_rows(rows, design, labels):
    first = rows[0]["coverage"]
    basis = ("declared task inventory" if first["basis"] == "declared_item_inventory"
             else "union of tasks attempted by either system")
    notes = [f"Task counts use the {basis}. Each row weights its eligible common tasks equally."]
    counts = []
    for side, label in zip(("left", "right"), labels):
        c = first[side]
        depth = ""
        if c.get("min_attempts"):
            lo, hi = c["min_attempts"], c["max_attempts"]
            depth = f" ({lo} attempts per task)" if lo == hi else f" ({lo}–{hi} attempts per task)"
        counts.append(f"{label} had {c['graded_trials']}/{c['attempted_trials']} attempts graded "
                      f"({c['ungraded_trials']} ungraded) across {c['attempted_items']} attempted tasks{depth}.")
    notes.append(" ".join(counts))
    table = []
    reasons = []
    for row in rows:
        cov = row["coverage"]
        b = row["bounds"]
        ci = row["percentile_95_interval"]
        coverage = f"{cov['common_items']}/{cov['total_items']} ({len(cov['excluded_items'])} excluded)"
        if row["resampling_units"] and row["bootstrap"]["unit"] == "cluster":
            coverage += f" · {row['resampling_units']} clusters"
        table.append((b["left"], b["right"], b["difference_left_minus_right"],
                      _ends(ci, _points, interval=True), coverage))
        if row["status"] == "unavailable":
            reasons.append(f"{_name(row)} could not be estimated. {_label(row['reason']).rstrip('.')}.")
        elif ci is None and row["status"] == "computed":
            reasons.append(_label(row["interval_status"]).rstrip(".") + ".")
    if any(r["coverage"]["excluded_items"] for r in rows):
        notes.append("Excluded tasks contribute to neither system’s score. See the per-task exclusions for reasons.")
    if first["left"]["ungraded_trials"] or first["right"]["ungraded_trials"]:
        notes.append({
            "exclude": "Ungraded attempts are excluded. An ungraded early attempt disqualifies a requested prefix.",
            "failure": "Each ungraded attempt counts as a failure.",
            "bounds": "Ranges cover every possible binary completion of ungraded attempts."
        }[design["missing"]])
    if any(r["metric"] == "first_all" and r["status"] == "unavailable" for r in rows):
        notes.append("For a prefix comparison, retain the ordered trial numbers and grades through the requested depth.")
    if any(r["status"] == "bounded" for r in rows):
        notes.append("Recover the missing grades on included tasks to narrow the feasible ranges.")
    if design["stopping"] == "outcome_dependent":
        notes.append("Stopping depended on outcomes. Prefix results describe only tasks reaching the requested depth.")
    if any(r["percentile_95_interval"] is not None for r in rows):
        unit = {"item": "tasks", "cluster": "clusters"}[rows[0]["bootstrap"]["unit"]]
        cfg = rows[0]["bootstrap"]
        notes.append(f"Paired 95% bootstrap intervals resample {unit} and hold recorded attempts fixed "
                     f"({cfg['draws']:,} draws, seed {cfg['seed']}). "
                     "They are unadjusted for multiple comparisons. An interval spanning zero leaves the direction uncertain.")
        if any(0 < r["resampling_units"] < 10 for r in rows):
            notes.append("Some intervals use fewer than ten independent units. Their tail estimates may be unstable.")
        sensitive = [_name(r) for r in rows if r.get("bootstrap_precision", {}).get("zero_sensitive")]
        if sensitive:
            notes.append("**Check the interval before drawing a conclusion.** The endpoint can cross zero at "
                         "nearby bootstrap ranks for " + ", ".join(sensitive) +
                         ". Use more draws and check a second seed before interpreting the direction.")
        if any(r.get("bootstrap_precision", {}).get("degenerate") for r in rows):
            notes.append("A constant bootstrap distribution cannot establish certainty on new tasks.")
    notes.extend(dict.fromkeys(reasons))
    return table, "95% gap interval (pp) | Tasks used", notes


def _aggregate_rows(rows, labels):
    tasks = rows[0]["tasks"]
    notes = [f"The supplied summaries cover {tasks} shared tasks. Equal weighting and complete grading are assumed."]
    available = next((r for r in rows if r["status"] != "unavailable"), None)
    if available:
        counts = []
        for side, label in zip(("left", "right"), labels):
            c = available[side]
            counts.append(f"{label} had {c['successes']}/{c['repeats'] * tasks} successes "
                          f"({c['repeats']} attempts per task).")
        notes.append(" ".join(counts))
        ever = available["ever_success"]
        both = _ends(_pair(ever["intersection"]), str)
        either = _ends(_pair(ever["union"]), str)
        notes.append(f"Across each system’s full recorded history, both succeeded at least once on **{both}** "
                     f"tasks and at least one succeeded on **{either}** tasks.")
    if any(r["paired_se"] is not None for r in rows):
        notes.append("The paired standard error (SE) treats tasks as independent and holds attempts fixed. "
                     "An SE range reflects unknown task matching.")
    table = []
    for row in rows:
        table.append((_pair(row["left"]), _pair(row["right"]), _pair(row["difference"]),
                      _ends(_pair(row["paired_se"]), lambda x: _points(x).lstrip("+"))))
        if row["status"] == "unavailable":
            notes.append(f"{_name(row)} could not be estimated. {_label(row['reason']).rstrip('.')}.")
    more = dict.fromkeys(_label(item) for row in rows for item in row["next_information"])
    if more:
        notes.append("**What to retain next**\n\n" + "\n".join("- " + step for step in more))
    return table, "Paired SE (pp)", notes


def render(payload):
    """Return Markdown in result order, keeping feasibility and sampling uncertainty distinct."""
    rows = list(payload["results"].values())
    if not rows:
        raise ValueError("A report requires at least one result")
    request, benchmark = payload["request"], payload["benchmark"]
    labels = []
    for side in ("left", "right"):
        for row in rows:
            identity = row[side]
            if identity is None:  # An aggregate comparison could not be identified.
                continue
            if isinstance(identity, dict):
                identity = identity["system"]
            if identity != request[side]:
                raise ValueError("Result system differs from the requested side")
        labels.append(_label(request[side]))
    if labels[0] == labels[1]:
        raise ValueError("System identities collide in the rendered report")
    title = "How often did each system succeed?"
    if payload["data_origin"] == "synthetic":
        title = "Synthetic demonstration · " + title
    scope = "Benchmark · " + " · ".join(_label(val) for val in (benchmark["name"], benchmark["version"], request["condition"]))
    if payload["mode"] == "records":
        table, extra, notes = _record_rows(rows, payload["design"], labels)
    elif payload["mode"] == "aggregates":
        table, extra, notes = _aggregate_rows(rows, labels)
    else:
        raise ValueError("Unknown report mode")
    header = f"| Success rule | {labels[0]} | {labels[1]} | Gap (pp) | {extra} |"
    lines = [f"# {title}", "", scope, "",
             f"Gap in percentage points (pp) = {labels[0]} minus {labels[1]}. "
             "Positive values favor the first system.", "", header,
             "|:---|" + "---:|" * (len(table[0]))]

    def percent(value):
        return _points(value).lstrip("+") + "%"

    for row, (left, right, gap, *rest) in zip(rows, table):
        values = [_name(row), _ends(left, percent), _ends(right, percent), _ends(gap, _points), *rest]
        lines.append("| " + " | ".join(values) + " |")
    if any(r["metric"] in ("any", "all") for r in rows):
        lines.extend(["", "For unordered attempts, each subset of the stated size within a task counts equally. For example, “All of k” averages the fraction of successful k-subsets across tasks."])
    if any(r["metric"] == "first_all" and r["status"] != "unavailable" for r in rows):
        lines.extend(["", "Rows marked “first” require success on every attempt from the start through that depth."])
    if payload["mode"] == "aggregates":
        lines.extend(["", "Bracketed values show the range compatible with the released summaries. "
                      "They describe uncertainty from missing information, separate from sampling uncertainty."])
    elif any(r["status"] == "bounded" for r in rows):
        lines.extend(["", "Brackets outside the 95% interval column show feasible ranges for incomplete grades."])
    notes.insert(0, "Scores describe these records. Predicting success on a future run requires further evidence.")
    return "\n".join(lines) + "\n\n" + "\n\n".join(notes) + "\n"


def as_html(markdown):
    """Render only the small table and text grammar emitted above, with no active content."""
    def safe(text):
        return escape(unescape(text.strip().replace("**", "")))

    body = []
    seen_meta = False
    seen_lead = False
    seen_table = False
    for block in markdown.strip().split("\n\n"):
        stripped = block.strip()
        if stripped.startswith("# "):
            body.append(f"<header class=\"hero\"><h1>{safe(stripped[2:])}</h1></header>")
        elif stripped.startswith("| "):
            seen_table = True
            rows = []
            for index, line in enumerate(stripped.splitlines()):
                if index == 1:
                    continue
                tag = "th" if not index else "td"
                cells = "".join(f"<{tag}>{safe(field)}</{tag}>" for field in line[1:-1].split("|"))
                rows.append(f"<tr>{cells}</tr>")
            body.append('<div class="sheet"><table>' + "".join(rows) + "</table></div>")
        elif stripped.startswith("- "):
            body.append("<ul>" + "".join(f"<li>{safe(line[2:])}</li>" for line in stripped.splitlines()) + "</ul>")
        elif not seen_meta and (stripped.startswith("EvalSkill") or stripped.startswith("Benchmark ·")):
            seen_meta = True
            body.append(f'<p class="meta">{safe(stripped)}</p>')
        elif stripped.startswith("**") and stripped.endswith("**") and "\n" not in stripped:
            body.append(f'<h2 class="section">{safe(stripped)}</h2>')
        elif not seen_lead and not seen_table and not stripped.startswith("Left =") and not stripped.startswith("Gap in percentage"):
            seen_lead = True
            body.append(f'<div class="callout">{safe(stripped)}</div>')
        elif stripped.startswith("Declared source ·"):
            body.append(f'<p class="footnote">{safe(stripped)}</p>')
        else:
            body.append(f"<p>{safe(stripped)}</p>")
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Recorded performance · EvalSkill</title>
<style>
:root{--bg:#f5f5f4;--card:#ffffff;--ink:#18181b;--muted:#52525b;--line:#e4e4e7;--accent:#18181b;--accent-soft:#f4f4f5;--row:#fafafa}
*{box-sizing:border-box}
body{font:15px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif;margin:0;padding:32px 20px;background:var(--bg);color:var(--ink)}
main{max-width:980px;margin:0 auto;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:36px 40px;box-shadow:0 8px 28px rgba(24,24,27,.06)}
.hero h1{font-size:clamp(24px,3.4vw,32px);line-height:1.2;margin:0 0 8px;letter-spacing:-.02em;color:#09090b}
.meta{display:inline-block;margin:0 0 18px;padding:4px 11px;border-radius:999px;background:var(--accent-soft);border:1px solid var(--line);color:#27272a;font-size:13px;font-weight:600}
.callout{margin:16px 0 22px;padding:16px 20px;border-left:4px solid #d97706;background:#fffbeb;border-radius:0 10px 10px 0;font-size:15.5px;font-weight:500;color:#18181b}
.section{font-size:13px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:24px 0 8px}
.sheet{overflow:auto;margin:18px 0;border:1px solid var(--line);border-radius:10px}
table{font-variant-numeric:tabular-nums;border-collapse:collapse;width:100%;font-size:14px}
th,td{text-align:right;padding:11px 14px;border-bottom:1px solid var(--line);white-space:nowrap}
th{background:var(--accent);color:#fff;font-weight:600;font-size:13px;letter-spacing:.01em}
th:first-child,td:first-child{text-align:left;font-weight:500}
tr:last-child td{border-bottom:none}
tr:nth-child(even) td{background:var(--row)}
p{margin:10px 0;overflow-wrap:anywhere;color:#3f3f46}
ul{margin:8px 0 14px;padding-left:20px;color:#3f3f46}
li{margin:5px 0}
.footnote{margin-top:20px;padding-top:14px;border-top:1px solid var(--line);font-size:13px;color:var(--muted)}
@media print{body{background:#fff;padding:0}main{box-shadow:none;border:none;padding:0}body,th,td{font-size:9pt;color:#000;background:#fff}.sheet{overflow:visible;border:none}th,td{white-space:normal}}
</style><main>""" + "\n".join(body) + "</main></html>\n"
