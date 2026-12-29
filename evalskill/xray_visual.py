"""Zero-dependency visual renderers for EvalSkill X-Ray (ANSI terminal + inline SVG HTML).

Pure Python standard library. No JavaScript, no external CDN fonts/scripts,
and deterministic output for exact auditability.
"""
from __future__ import annotations

from html import escape
from typing import Any


# ANSI color helpers
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
CYAN = "\033[36m"
BG_RED = "\033[41m\033[97m"
BG_YELLOW = "\033[43m\033[30m"
BG_GREEN = "\033[42m\033[30m"
BG_BLUE = "\033[44m\033[97m"


def _c(text: str, code: str, color: bool) -> str:
    return f"{code}{text}{RESET}" if color else text


def render_terminal(report: dict[str, Any], *, color: bool = True) -> str:
    """Render a crisp, linter-style ANSI summary card for the terminal."""
    meta = report["meta"]
    counts = report["counts"]
    findings = report["findings"]
    verdict = report["verdict"]

    lines: list[str] = []
    width = 78
    bar = "─" * width
    title = f"EvalSkill X-Ray · {meta['benchmark']}"
    subtitle = f"{meta['left']} vs {meta['right']}  ·  {meta['summary_line']}"
    lines.append(_c(f"╭{bar}╮", DIM, color))
    lines.append(_c("│ ", DIM, color) + _c(title[: width - 2].ljust(width - 2), BOLD, color) + _c(" │", DIM, color))
    lines.append(_c("│ ", DIM, color) + _c(subtitle[: width - 2].ljust(width - 2), CYAN, color) + _c(" │", DIM, color))
    lines.append(_c(f"╰{bar}╯", DIM, color))
    lines.append("")

    # Status line
    if counts["critical"] > 0:
        badge = _c(" FAIL ", BG_RED + BOLD, color)
    elif counts["warning"] > 0:
        badge = _c(" WARN ", BG_YELLOW + BOLD, color)
    else:
        badge = _c(" PASS ", BG_GREEN + BOLD, color)
    lines.append(f"  {badge}  {_c(verdict, BOLD, color)}")
    lines.append("")

    # Headline numbers
    for kpi in report.get("kpis", []):
        label = kpi["label"]
        val = kpi["value"]
        note = f"  ({kpi['note']})" if kpi.get("note") else ""
        lines.append(f"  {_c(label.ljust(24), DIM, color)} {_c(val, BOLD, color)}{_c(note, DIM, color)}")
    lines.append("")

    # Findings
    for f in findings:
        sev = f["severity"]
        rule = f["rule_id"]
        if sev == "critical":
            tag = _c(f"✗ CRITICAL [{rule}]", RED + BOLD, color)
        elif sev == "warning":
            tag = _c(f"▲ WARNING  [{rule}]", YELLOW + BOLD, color)
        elif sev == "info":
            tag = _c(f"ℹ INFO     [{rule}]", BLUE + BOLD, color)
        else:
            tag = _c(f"✓ PASS     [{rule}]", GREEN + BOLD, color)
        lines.append(f"  {tag}  {_c(f['title'], BOLD, color)}")
        lines.append(f"      {f['detail']}")
        if f.get("sample_ids"):
            shown = ", ".join(f["sample_ids"][:6])
            more = f" (+{len(f['sample_ids']) - 6} more)" if len(f["sample_ids"]) > 6 else ""
            lines.append(_c(f"      IDs: {shown}{more}", DIM, color))
        if f.get("action"):
            lines.append(_c(f"      Fix: {f['action']}", CYAN, color))
        lines.append("")

    summary = (
        f"  Summary: "
        f"{_c(str(counts['critical']) + ' critical', RED + BOLD if counts['critical'] else DIM, color)} · "
        f"{_c(str(counts['warning']) + ' warning', YELLOW + BOLD if counts['warning'] else DIM, color)} · "
        f"{_c(str(counts['pass']) + ' passed', GREEN if counts['pass'] else DIM, color)}"
    )
    lines.append(summary)
    return "\n".join(lines)


def _short_name(name: str, limit: int = 24) -> str:
    """Shorten long config labels like 'codex|gpt-5.3-codex|reasoning_effort=medium' for chart labels."""
    if len(name) <= limit:
        return name
    parts = [p.strip() for p in name.split("|") if p.strip()]
    if len(parts) >= 2:
        candidate = f"{parts[0]} · {parts[1]}"
        if len(candidate) <= limit:
            return candidate
        if len(parts[1]) <= limit:
            return parts[1]
    return name[: limit - 1] + "…"


def _svg_gap_forest(chart: dict[str, Any]) -> str:
    """Inline SVG forest/interval plot comparing Surface vs Verified vs Completion Bounds."""
    rows = chart["rows"]
    unit = chart.get("unit", "pp")
    left_name = _short_name(chart["left"], 24)
    right_name = _short_name(chart["right"], 24)
    lo_all = min([0.0] + [r["low"] for r in rows])
    hi_all = max([0.0] + [r["high"] for r in rows])
    span = max(hi_all - lo_all, 1.0)
    pad = span * 0.22
    xmin, xmax = lo_all - pad, hi_all + pad

    W, row_h = 840, 56
    left_m, right_m, top_m, bot_m = 230, 155, 42, 42
    H = top_m + len(rows) * row_h + bot_m
    plot_w = W - left_m - right_m

    def sx(v: float) -> float:
        return left_m + (v - xmin) / (xmax - xmin) * plot_w

    zero_x = sx(0.0)
    parts = [
        f'<svg viewBox="0 0 {W} {H}" class="chart-svg" role="img" aria-label="Gap and bounds chart">',
        f'<rect x="{left_m}" y="{top_m - 10}" width="{max(0.0, zero_x - left_m):.1f}" height="{len(rows)*row_h + 14}" fill="#fafafa" rx="6"/>',
        f'<rect x="{zero_x:.1f}" y="{top_m - 10}" width="{max(0.0, left_m + plot_w - zero_x):.1f}" height="{len(rows)*row_h + 14}" fill="#f8fafc" rx="6"/>',
        f'<text x="{left_m + 6}" y="20" class="axis-hint">← Favors {escape(right_name)}</text>',
        f'<text x="{left_m + plot_w - 6}" y="20" text-anchor="end" class="axis-hint">Favors {escape(left_name)} →</text>',
        f'<line x1="{zero_x:.1f}" y1="{top_m - 12}" x2="{zero_x:.1f}" y2="{H - bot_m + 6}" stroke="#94a3b8" stroke-width="1.5" stroke-dasharray="4 4"/>',
        f'<text x="{zero_x:.1f}" y="{H - 14}" text-anchor="middle" class="axis-tick">0 {escape(unit)} (tie)</text>',
    ]

    # Min / max ticks
    parts.append(f'<text x="{left_m}" y="{H - 14}" text-anchor="start" class="axis-tick">{xmin:+.1f} {escape(unit)}</text>')
    parts.append(f'<text x="{left_m + plot_w}" y="{H - 14}" text-anchor="end" class="axis-tick">{xmax:+.1f} {escape(unit)}</text>')

    tone_colors = {
        "danger": ("#dc2626", "#fecaca"),
        "warn": ("#d97706", "#fde68a"),
        "ok": ("#059669", "#a7f3d0"),
        "neutral": ("#334155", "#cbd5e1"),
    }

    for idx, r in enumerate(rows):
        cy = top_m + idx * row_h + row_h / 2
        stroke, fill = tone_colors.get(r.get("tone", "neutral"), ("#334155", "#cbd5e1"))
        x1, x2 = sx(r["low"]), sx(r["high"])
        parts.append(f'<text x="{left_m - 14}" y="{cy - 4:.1f}" text-anchor="end" class="row-label">{escape(r["label"])}</text>')
        if r.get("sublabel"):
            parts.append(f'<text x="{left_m - 14}" y="{cy + 12:.1f}" text-anchor="end" class="row-sub">{escape(r["sublabel"])}</text>')
        if abs(x2 - x1) < 2.0:
            parts.append(f'<circle cx="{x1:.1f}" cy="{cy:.1f}" r="6.5" fill="{stroke}" stroke="#ffffff" stroke-width="2"/>')
        else:
            parts.append(f'<rect x="{min(x1, x2):.1f}" y="{cy - 7:.1f}" width="{max(4.0, abs(x2 - x1)):.1f}" height="14" rx="7" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
            parts.append(f'<circle cx="{x1:.1f}" cy="{cy:.1f}" r="4" fill="{stroke}"/>')
            parts.append(f'<circle cx="{x2:.1f}" cy="{cy:.1f}" r="4" fill="{stroke}"/>')
        if r.get("point") is not None:
            px = sx(r["point"])
            parts.append(f'<circle cx="{px:.1f}" cy="{cy:.1f}" r="5" fill="{stroke}" stroke="#fff" stroke-width="1.5"/>')
        parts.append(f'<text x="{left_m + plot_w + 14}" y="{cy + 4:.1f}" class="val-label" fill="{stroke}">{escape(r["display"])}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_repeat_crossing(chart: dict[str, Any]) -> str:
    """Inline SVG line chart + flex HTML legend showing pass@k (any) vs pass^k (all) curves."""
    ks = chart["ks"]
    left_name = _short_name(chart["left"], 28)
    right_name = _short_name(chart["right"], 28)
    series = [
        (f"{left_name} · pass@k (any)", chart["left_any"], "#2563eb", "6 4"),
        (f"{right_name} · pass@k (any)", chart["right_any"], "#dc2626", "6 4"),
        (f"{left_name} · pass^k (all)", chart["left_all"], "#1d4ed8", ""),
        (f"{right_name} · pass^k (all)", chart["right_all"], "#b91c1c", ""),
    ]
    W, H = 840, 290
    lm, rm, tm, bm = 62, 76, 26, 42
    pw, ph = W - lm - rm, H - tm - bm

    all_vals = [v for _, arr, _, _ in series for v in arr if v is not None]
    ymin = max(0.0, (min(all_vals) - 8.0) // 10 * 10) if all_vals else 0.0
    ymax = 100.0
    if ymax - ymin < 20.0:
        ymin = max(0.0, ymax - 20.0)

    def sx(i: int) -> float:
        if len(ks) == 1:
            return lm + pw / 2
        return lm + i / (len(ks) - 1) * pw

    def sy(v: float) -> float:
        return tm + (ymax - v) / (ymax - ymin) * ph

    parts = [f'<svg viewBox="0 0 {W} {H}" class="chart-svg" role="img" aria-label="pass@k vs pass^k crossing chart">']
    steps = 4
    for s in range(steps + 1):
        val = ymin + (ymax - ymin) * s / steps
        y = sy(val)
        parts.append(f'<line x1="{lm}" y1="{y:.1f}" x2="{lm + pw}" y2="{y:.1f}" stroke="#e4e4e7" stroke-width="1"/>')
        parts.append(f'<text x="{lm - 10}" y="{y + 4:.1f}" text-anchor="end" class="axis-tick">{val:.0f}%</text>')

    for idx, k in enumerate(ks):
        x = sx(idx)
        parts.append(f'<text x="{x:.1f}" y="{H - 14}" text-anchor="middle" class="axis-tick">k = {k}</text>')

    # Place right-hand endpoint labels with tiny anti-overlap nudging
    end_labels: list[tuple[float, str, str, float]] = []
    for label, vals, color, dash in series:
        pts = [(sx(i), sy(v)) for i, v in enumerate(vals) if v is not None]
        if len(pts) >= 2:
            d = " ".join(f"{'M' if i == 0 else 'L'} {x:.1f} {y:.1f}" for i, (x, y) in enumerate(pts))
            dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
            parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.8"{dash_attr} stroke-linecap="round"/>')
        for x, y in pts:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="{color}" stroke="#ffffff" stroke-width="1.5"/>')
        if pts:
            last_v = [v for v in vals if v is not None][-1]
            lx, ly = pts[-1]
            end_labels.append((ly, f"{last_v:.1f}%", color, lx + 10))

    end_labels.sort(key=lambda item: item[0])
    last_y = -1e9
    for y, text, color, x in end_labels:
        adj_y = max(y, last_y + 15)
        last_y = adj_y
        parts.append(f'<text x="{x:.1f}" y="{adj_y + 4:.1f}" class="val-small" fill="{color}">{text}</text>')

    parts.append("</svg>")

    legend_items = []
    for label, _, color, dash in series:
        line_style = f"border-top:3px {'dashed' if dash else 'solid'} {color}"
        legend_items.append(
            f'<span class="leg-item"><span class="leg-line" style="{line_style}"></span>{escape(label)}</span>'
        )
    return "\n".join(parts) + f'\n<div class="legend-flex">{"".join(legend_items)}</div>'


def _svg_breakdown_bar(bar_data: dict[str, Any]) -> str:
    """Horizontal stacked bar + responsive flex legend showing task health breakdown."""
    segs = [s for s in bar_data["segments"] if s["count"] > 0]
    total = sum(s["count"] for s in segs) or 1
    W, H = 840, 28
    parts = [f'<svg viewBox="0 0 {W} {H}" class="chart-svg" role="img" aria-label="Task breakdown bar">']
    cur = 0.0
    for idx, s in enumerate(segs):
        w = W * s["count"] / total
        rx = 6 if (idx == 0 or idx == len(segs) - 1) else 0
        parts.append(f'<rect x="{cur:.1f}" y="2" width="{max(2.0, w):.1f}" height="24" fill="{s["color"]}" rx="{rx}"/>')
        cur += w
    parts.append("</svg>")
    legend_items = []
    for s in segs:
        pct = 100.0 * s["count"] / total
        short = _short_name(s["label"], 26)
        legend_items.append(
            f'<span class="leg-item"><span class="leg-swatch" style="background:{s["color"]}"></span>'
            f'{escape(short)}: <strong>{s["count"]}</strong> ({pct:.1f}%)</span>'
        )
    return "\n".join(parts) + f'\n<div class="legend-flex">{"".join(legend_items)}</div>'


def render_html(report: dict[str, Any]) -> str:
    """Render a standalone, publication-grade interactive-feeling static HTML X-Ray dashboard."""
    meta = report["meta"]
    counts = report["counts"]
    status_class = "crit" if counts["critical"] else ("warn" if counts["warning"] else "ok")
    status_text = (
        f"{counts['critical']} CRITICAL · {counts['warning']} WARNING"
        if counts["critical"]
        else (f"{counts['warning']} WARNING · {counts['pass']} PASSED" if counts["warning"] else f"ALL {counts['pass']} CHECKS PASSED")
    )

    kpis_html = "".join(
        f'<div class="kpi"><div class="kpi-label">{escape(k["label"])}</div>'
        f'<div class="kpi-val {escape(k.get("tone", ""))}">{escape(k["value"])}</div>'
        f'<div class="kpi-note">{escape(k.get("note", ""))}</div></div>'
        for k in report.get("kpis", [])
    )

    charts_html: list[str] = []
    if report.get("gap_chart"):
        charts_html.append(
            '<section class="panel"><h2>Surface Leaderboard vs Verified Reality</h2>'
            f'<p class="panel-sub">{escape(report["gap_chart"].get("caption", ""))}</p>'
            + _svg_gap_forest(report["gap_chart"])
            + "</section>"
        )
    if report.get("repeat_chart"):
        charts_html.append(
            '<section class="panel"><h2>Repeated Delivery: pass@k vs pass^k</h2>'
            f'<p class="panel-sub">{escape(report["repeat_chart"].get("caption", ""))}</p>'
            + _svg_repeat_crossing(report["repeat_chart"])
            + "</section>"
        )
    if report.get("breakdown_bar"):
        charts_html.append(
            '<section class="panel"><h2>Task Population Breakdown</h2>'
            + _svg_breakdown_bar(report["breakdown_bar"])
            + "</section>"
        )

    findings_html: list[str] = []
    for f in report["findings"]:
        sev = f["severity"]
        ids_html = ""
        if f.get("sample_ids"):
            pills = "".join(f'<code>{escape(x)}</code>' for x in f["sample_ids"][:10])
            extra = f'<span class="more">+{len(f["sample_ids"]) - 10} more in follow_up.json</span>' if len(f["sample_ids"]) > 10 else ""
            ids_html = f'<div class="id-list"><span>Affected records:</span> {pills} {extra}</div>'
        action_html = f'<div class="fix"><strong>Recommended fix:</strong> {escape(f["action"])}</div>' if f.get("action") else ""
        findings_html.append(
            f'<article class="finding finding-{escape(sev)}">'
            f'<div class="finding-head"><span class="pill pill-{escape(sev)}">{escape(sev.upper())} · {escape(f["rule_id"])}</span>'
            f'<h3>{escape(f["title"])}</h3></div>'
            f'<p>{escape(f["detail"])}</p>{ids_html}{action_html}</article>'
        )

    table_html = ""
    if report.get("table"):
        t = report["table"]
        head = "".join(f"<th>{escape(_short_name(str(c), 22))}</th>" for c in t["headers"])
        rows = "".join(
            "<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in row) + "</tr>"
            for row in t["rows"]
        )
        table_html = f'<section class="panel"><h2>{escape(t["title"])}</h2><div class="sheet"><table><tr>{head}</tr>{rows}</table></div></section>'

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>EvalSkill X-Ray · {escape(meta["benchmark"])}</title>
<style>
:root{{--bg:#f4f4f5;--card:#ffffff;--ink:#09090b;--muted:#52525b;--line:#e4e4e7;--crit:#dc2626;--crit-bg:#fef2f2;--warn:#d97706;--warn-bg:#fffbeb;--ok:#059669;--ok-bg:#ecfdf5;--info:#2563eb;--info-bg:#eff6ff}}
*{{box-sizing:border-box}}
body{{margin:0;padding:28px 18px;background:var(--bg);color:var(--ink);font:14.5px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif}}
main{{max-width:960px;margin:0 auto;display:grid;gap:18px}}
.hero{{background:#09090b;color:#fafafa;border-radius:16px;padding:26px 30px;box-shadow:0 12px 30px rgba(9,9,11,.14)}}
.hero-top{{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:10px}}
.brand{{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#a1a1aa;font-weight:700}}
.status-badge{{padding:5px 12px;border-radius:999px;font-size:12px;font-weight:700;letter-spacing:.04em}}
.status-crit{{background:#dc2626;color:#fff}}.status-warn{{background:#f59e0b;color:#18181b}}.status-ok{{background:#10b981;color:#052e16}}
.hero h1{{margin:0 0 6px;font-size:clamp(22px,3vw,29px);line-height:1.2;letter-spacing:-.02em}}
.hero-sub{{margin:0;color:#d4d4d8;font-size:14px}}
.verdict{{margin-top:16px;padding:13px 16px;border-radius:10px;background:rgba(255,255,255,.08);border-left:4px solid #f59e0b;font-size:15px;font-weight:500;color:#fff}}
.verdict-crit{{border-left-color:#ef4444}}.verdict-ok{{border-left-color:#10b981}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}}
.kpi{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px}}
.kpi-label{{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);font-weight:600}}
.kpi-val{{font-size:22px;font-weight:700;margin:4px 0 2px;font-variant-numeric:tabular-nums;color:var(--ink)}}
.kpi-val.danger{{color:var(--crit)}}.kpi-val.warn{{color:var(--warn)}}.kpi-val.ok{{color:var(--ok)}}
.kpi-note{{font-size:12.5px;color:var(--muted)}}
.panel{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:22px 26px}}
.panel h2{{margin:0 0 4px;font-size:16px;letter-spacing:-.01em}}
.panel-sub{{margin:0 0 14px;font-size:13.5px;color:var(--muted)}}
.chart-svg{{width:100%;height:auto;display:block}}
.axis-hint{{font-size:11.5px;fill:#71717a;font-weight:600}}.axis-tick{{font-size:11.5px;fill:#52525b;font-variant-numeric:tabular-nums}}
.row-label{{font-size:13px;fill:#18181b;font-weight:600}}.row-sub{{font-size:11.5px;fill:#71717a}}
.val-label{{font-size:13px;font-weight:700;font-variant-numeric:tabular-nums}}.val-small{{font-size:11.5px;font-weight:700}}
.legend-text{{font-size:12px;fill:#3f3f46;font-weight:500}}
.legend-flex{{display:flex;flex-wrap:wrap;gap:10px 18px;margin-top:12px;font-size:12.5px;color:#3f3f46}}
.leg-item{{display:inline-flex;align-items:center;gap:7px}}
.leg-swatch{{display:inline-block;width:11px;height:11px;border-radius:3px}}
.leg-line{{display:inline-block;width:22px;height:0}}
.findings{{display:grid;gap:12px}}
.finding{{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--line);border-radius:12px;padding:16px 20px;min-width:0}}
.finding-critical{{border-left-color:var(--crit);background:linear-gradient(90deg,var(--crit-bg) 0%,#fff 18%)}}
.finding-warning{{border-left-color:var(--warn);background:linear-gradient(90deg,var(--warn-bg) 0%,#fff 18%)}}
.finding-pass{{border-left-color:var(--ok)}}
.finding-info{{border-left-color:var(--info)}}
.finding-head{{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:6px}}
.finding h3{{margin:0;font-size:15px}}
.finding p{{margin:4px 0 8px;color:#27272a;overflow-wrap:anywhere}}
.verdict,.hero-sub,.panel-sub{{overflow-wrap:anywhere}}
.panel{{min-width:0}}
.pill{{font-size:11px;font-weight:700;padding:3px 9px;border-radius:999px;letter-spacing:.03em}}
.pill-critical{{background:var(--crit);color:#fff}}.pill-warning{{background:var(--warn);color:#fff}}
.pill-pass{{background:var(--ok-bg);color:var(--ok)}}.pill-info{{background:var(--info-bg);color:var(--info)}}
.id-list{{font-size:12.5px;color:var(--muted);margin:8px 0;display:flex;flex-wrap:wrap;gap:6px;align-items:center}}
.id-list code{{background:#f4f4f5;border:1px solid var(--line);padding:1px 6px;border-radius:6px;font-size:12px;color:#18181b}}
.fix{{font-size:13px;color:#0f172a;background:#f8fafc;border:1px solid #e2e8f0;padding:8px 12px;border-radius:8px;margin-top:8px}}
.sheet{{overflow:auto;border:1px solid var(--line);border-radius:10px;margin-top:10px}}
table{{border-collapse:collapse;width:100%;font-size:13.5px;font-variant-numeric:tabular-nums}}
th,td{{padding:10px 13px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}}
th{{background:#18181b;color:#fff;font-size:12.5px;font-weight:600}}
th:first-child,td:first-child{{text-align:left;font-weight:500}}
tr:nth-child(even) td{{background:#fafafa}}tr:last-child td{{border-bottom:none}}
footer{{text-align:center;font-size:12.5px;color:var(--muted);padding:4px 0 8px}}
</style>
</head>
<body>
<main>
  <section class="hero">
    <div class="hero-top">
      <span class="brand">EvalSkill X-Ray · Deterministic Benchmark Linter</span>
      <span class="status-badge status-{status_class}">{escape(status_text)}</span>
    </div>
    <h1>{escape(meta["benchmark"])}</h1>
    <p class="hero-sub">{escape(meta["left"])} vs {escape(meta["right"])} · {escape(meta["summary_line"])}</p>
    <div class="verdict verdict-{status_class}">{escape(report["verdict"])}</div>
  </section>
  <section class="kpis">{kpis_html}</section>
  {"".join(charts_html)}
  <section class="findings">{"".join(findings_html)}</section>
  {table_html}
  <footer>Deterministic check · Source: {escape(meta["source"])} · Verified by EvalSkill v6.2</footer>
</main>
</body>
</html>
"""


def render_pr_comment(report: dict[str, Any]) -> str:
    """Render a compact, high-signal Markdown report designed for GitHub PR comments & Step Summaries."""
    meta = report["meta"]
    counts = report["counts"]
    if counts["critical"] > 0:
        icon, state = "🔴", f"**FAIL** ({counts['critical']} critical, {counts['warning']} warning)"
    elif counts["warning"] > 0:
        icon, state = "🟡", f"**WARN** ({counts['warning']} warning, {counts['pass']} passed)"
    else:
        icon, state = "🟢", f"**PASS** ({counts['pass']} checks passed)"

    lines = [
        "<!-- evalskill-xray -->",
        f"## {icon} EvalSkill X-Ray · {meta['benchmark']}",
        "",
        f"**Status:** {state}  ",
        f"**Comparison:** `{meta['left']}` vs `{meta['right']}` · {meta['summary_line']}",
        "",
        f"> {report['verdict']}",
        "",
    ]

    if report.get("kpis"):
        lines.append("| Metric | Value | Note |")
        lines.append("|:---|---:|:---|")
        for k in report["kpis"]:
            lines.append(f"| {k['label']} | **{k['value']}** | {k.get('note', '')} |")
        lines.append("")

    lines.append("### Findings")
    lines.append("")
    sev_icon = {"critical": "🔴 CRITICAL", "warning": "🟡 WARNING", "info": "🔵 INFO", "pass": "🟢 PASS"}
    for f in report["findings"]:
        badge = sev_icon.get(f["severity"], f["severity"].upper())
        lines.append(f"- {badge} **`[{f['rule_id']}]`** **{f['title']}**  ")
        lines.append(f"  {f['detail']}")
        if f.get("action"):
            lines.append(f"  *Fix:* {f['action']}")

    if report.get("table"):
        t = report["table"]
        lines.extend(["", f"### {t['title']}", ""])
        lines.append("| " + " | ".join(str(h) for h in t["headers"]) + " |")
        lines.append("|:---|" + "---:|" * (len(t["headers"]) - 1))
        for row in t["rows"]:
            lines.append("| " + " | ".join(str(c) for c in row) + " |")

    follow = report.get("follow_up_ids") or []
    if follow:
        preview = ", ".join(f"`{x}`" for x in follow[:25])
        extra = f" *(+{len(follow) - 25} more in `follow_up.json`)*" if len(follow) > 25 else ""
        lines.extend([
            "",
            f"<details><summary><b>Follow-up task IDs ({len(follow)})</b></summary>",
            "",
            f"{preview}{extra}",
            "",
            "</details>",
        ])

    lines.extend(["", f"<sub>Generated deterministically by [EvalSkill](https://github.com/ToadPresident/EvalSkill) · Source: `{meta['source']}`</sub>", ""])
    return "\n".join(lines)
