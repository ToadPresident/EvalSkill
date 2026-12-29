"""Unified CLI for EvalSkill: Benchmark Doctor, Repeat Comparisons, Budget Planner, and Audits."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

from evalskill import __version__
from evalskill import adapters
from evalskill import linter
from evalskill import quick
from evalskill import xray_visual


CORE_DIR = Path(__file__).resolve().parent / "core"


def _parse_scale(text: str | None) -> tuple[float, float] | None:
    if not text:
        return None
    parts = [p.strip() for p in text.replace(":", ",").split(",")]
    if len(parts) != 2:
        raise ValueError("Scale must be 'min,max', e.g. --scale 1,10")
    vals = []
    for p in parts:
        num = float(p)
        vals.append(int(num) if num.is_integer() else num)
    return vals[0], vals[1]


def _parse_col_overrides(items: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in items or []:
        if "=" not in pair:
            raise ValueError(f"Expected role=column in --col {pair!r}")
        k, v = pair.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def _print_result(result: dict, as_json: bool) -> None:
    if as_json:
        printable = {k: v for k, v in result.items() if k != "markdown"}
        print(json.dumps(printable, indent=2, ensure_ascii=False))
        return
    print(result["markdown"].strip())
    print("\n---")
    print(f"Verified bundle saved to: {result['output']}")
    print(f"  HTML report : {result['report_html']}")
    print(f"  Markdown    : {result['report_md']}")
    if "follow_up" in result:
        print(f"  Follow-up   : {result['follow_up']}")


def _run_demo(output: Path, overwrite: bool, as_json: bool) -> int:
    repo_root = Path(__file__).resolve().parents[1]
    sample = repo_root / "examples" / "01_judge_drift_illusion" / "grades.csv"
    if not sample.exists():
        sample_dir = output / "_demo_input"
        sample_dir.mkdir(parents=True, exist_ok=True)
        sample = sample_dir / "grades.csv"
        sample.write_text(
            "system,item,judge,score,output\n"
            "Alpha-70B,t01,Judge-v1,8,ans-a-01\nAlpha-70B,t01,Judge-v2,8,ans-a-01\n"
            "Beta-70B,t01,Judge-v1,6,ans-b-01\nBeta-70B,t01,Judge-v2,6,ans-b-01\n"
            "Alpha-70B,t02,Judge-v1,9,ans-a-02\nAlpha-70B,t02,Judge-v2,9,ans-a-02\n"
            "Beta-70B,t02,Judge-v1,7,ans-b-02\nBeta-70B,t02,Judge-v2,7,ans-b-02\n"
            "Alpha-70B,t03,Judge-v1,8,ans-a-03\nAlpha-70B,t03,Judge-v2,,ans-a-03\n"
            "Beta-70B,t03,Judge-v1,5,ans-b-03\nBeta-70B,t03,Judge-v2,9,ans-b-03-regenerated\n",
            encoding="utf-8",
        )
    report = linter.run_check(
        [sample],
        output=output,
        scale=(1, 10),
        benchmark="Judge-Drift Demo (Synthetic)",
        overwrite=overwrite,
    )
    if as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(xray_visual.render_terminal(report, color=sys.stdout.isatty()))
        print(f"\n  Visual X-Ray HTML : {report['artifacts']['html']}")
        print(f"  Follow-up IDs     : {report['artifacts']['follow_up']}")
    return 0


def _delegate(script_rel: str, extra: list[str]) -> int:
    target = CORE_DIR / script_rel
    proc = subprocess.run([sys.executable, str(target), *extra])
    return proc.returncode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evalskill",
        description="Catch leaderboard illusions, judge drift, missing-grade traps, and wasted eval budgets.",
    )
    parser.add_argument("--version", action="version", version=f"evalskill {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # 0. check (primary unified X-Ray linter)
    p_chk = sub.add_parser(
        "check",
        help="Auto-lint benchmark logs for missing-grade illusions, judge drift, pass@k flips, pseudoreplication & saturation",
    )
    p_chk.add_argument("inputs", nargs="+", help="Local CSV/JSONL/JSON/Inspect/lm-eval/SWE-bench file(s) or label=https://... URLs")
    p_chk.add_argument("-o", "--output", type=Path, default=Path("evalskill_out/xray"), help="Output directory for HTML X-Ray & JSON")
    p_chk.add_argument("--left", help="Left system name (auto-selected if omitted)")
    p_chk.add_argument("--right", help="Right system name (auto-selected if omitted)")
    p_chk.add_argument("--before", help="Original judge name (for judge-switch logs)")
    p_chk.add_argument("--after", help="New judge name (for judge-switch logs)")
    p_chk.add_argument("--condition", help="Split/condition filter (auto-selected if omitted)")
    p_chk.add_argument("--scale", help="Declared score scale as min,max (e.g. 1,10)")
    p_chk.add_argument("--cap", type=int, help="Step/turn cap (for capped execution logs)")
    p_chk.add_argument("--total-tasks", type=int, help="Total benchmark task count (e.g. 300 for SWE-bench Lite)")
    p_chk.add_argument("--benchmark", help="Display title for the report")
    p_chk.add_argument("--format", default="auto", choices=["auto", "csv", "jsonl", "json", "inspect", "inspect-eval", "promptfoo", "lm-eval", "swebench", "swebench-results"])
    p_chk.add_argument("--metric-name", help="Score key for Inspect AI or lm-eval")
    p_chk.add_argument("--col", action="append", help="Column override as role=column (repeatable)")
    p_chk.add_argument("--fail-on", choices=["none", "critical", "warning"], default="none", help="Exit nonzero on findings (CI gate)")
    p_chk.add_argument("--no-color", action="store_true", help="Disable ANSI color in terminal output")
    p_chk.add_argument("--overwrite", action="store_true")
    p_chk.add_argument("--json", action="store_true", dest="as_json")

    # 1. doctor
    doc = sub.add_parser("doctor", help="Diagnose score/ranking changes (judge, version, budget, cost, flags, bounds)")
    doc_sub = doc.add_subparsers(dest="doctor_cmd", required=True)

    p_judge = doc_sub.add_parser("judge", help="Check whether a grader change flipped the leaderboard on fixed answers")
    p_judge.add_argument("inputs", nargs="+", help="CSV, JSONL, JSON, Inspect AI, or lm-eval file(s)")
    p_judge.add_argument("-o", "--output", type=Path, default=Path("evalskill_out/judge"), help="Output directory")
    p_judge.add_argument("--left", help="Left system name (auto-detected if 2 systems)")
    p_judge.add_argument("--right", help="Right system name (auto-detected if 2 systems)")
    p_judge.add_argument("--before", help="Original judge name (auto-detected if 2 judges)")
    p_judge.add_argument("--after", help="New judge name (auto-detected if 2 judges)")
    p_judge.add_argument("--scale", help="Declared score scale as min,max (e.g. 1,10 or 0,1)")
    p_judge.add_argument("--benchmark", default="Benchmark")
    p_judge.add_argument("--version-label", default="v1")
    p_judge.add_argument("--context", help="Short note describing the comparison")
    p_judge.add_argument("--synthetic", action="store_true", help="Label input as synthetic demonstration data")
    p_judge.add_argument("--format", default="auto", choices=["auto", "csv", "jsonl", "json", "inspect", "lm-eval"])
    p_judge.add_argument("--col", action="append", help="Column override as role=column (repeatable)")
    p_judge.add_argument("--overwrite", action="store_true")
    p_judge.add_argument("--json", action="store_true", dest="as_json")

    p_ver = doc_sub.add_parser("version", help="Compare item manifests across two benchmark releases")
    p_ver.add_argument("inputs", nargs="+", help="CSV/JSONL/JSON manifest file(s), optional label=path")
    p_ver.add_argument("-o", "--output", type=Path, default=Path("evalskill_out/version"))
    p_ver.add_argument("--before", help="Older release label")
    p_ver.add_argument("--after", help="Newer release label")
    p_ver.add_argument("--benchmark", default="Benchmark")
    p_ver.add_argument("--version-label", default="release-diff")
    p_ver.add_argument("--context")
    p_ver.add_argument("--synthetic", action="store_true")
    p_ver.add_argument("--col", action="append")
    p_ver.add_argument("--overwrite", action="store_true")
    p_ver.add_argument("--json", action="store_true", dest="as_json")

    p_bud = doc_sub.add_parser("budget", help="Check whether timely submission vs passing state flips the ranking")
    p_bud.add_argument("inputs", nargs="+", help="CSV/JSONL/JSON capped run records")
    p_bud.add_argument("-o", "--output", type=Path, default=Path("evalskill_out/budget"))
    p_bud.add_argument("--left")
    p_bud.add_argument("--right")
    p_bud.add_argument("--cap", type=int, help="Budget cap (e.g., max steps or turns)")
    p_bud.add_argument("--missing", choices=["bounds", "failure"], default="bounds")
    p_bud.add_argument("--prefix", action="store_true", help="Mark rows as graded prefixes of longer runs")
    p_bud.add_argument("--benchmark", default="Benchmark")
    p_bud.add_argument("--version-label", default="v1")
    p_bud.add_argument("--context")
    p_bud.add_argument("--synthetic", action="store_true")
    p_bud.add_argument("--col", action="append")
    p_bud.add_argument("--overwrite", action="store_true")
    p_bud.add_argument("--json", action="store_true", dest="as_json")

    for sub_name, desc in (
        ("cost", "Evaluate matched single-run scores under a USD cost cap"),
        ("flags", "Compare paired binary grader agreement flags on fixed answers"),
        ("bounds", "Compute sharp grader-change bounds from marginal totals"),
    ):
        p_mr = doc_sub.add_parser(sub_name, help=desc, add_help=False)
        p_mr.add_argument("extra", nargs=argparse.REMAINDER)

    # 2. repeats
    p_rep = sub.add_parser("repeats", help="Compare pass@1, pass@k (any), pass^k (all), and prefix success fairly")
    p_rep.add_argument("inputs", nargs="+", help="CSV, JSONL, Inspect AI, lm-eval, or SWE-bench report(s)")
    p_rep.add_argument("-o", "--output", type=Path, default=Path("evalskill_out/repeats"))
    p_rep.add_argument("--left")
    p_rep.add_argument("--right")
    p_rep.add_argument("--condition")
    p_rep.add_argument("--metrics", help="Comma-separated metrics: single,any,all,first_all")
    p_rep.add_argument("-k", default="common", help="Depth integer or 'common' (default)")
    p_rep.add_argument("--missing", choices=["bounds", "failure", "exclude"], default="bounds")
    p_rep.add_argument("--order", choices=["auto", "trial_numeric", "none"], default="auto")
    p_rep.add_argument("--stopping", choices=["fixed", "outcome_dependent"], default="fixed")
    p_rep.add_argument("--resampling", choices=["item", "none"], default="item")
    p_rep.add_argument("--benchmark", default="Benchmark")
    p_rep.add_argument("--version-label", default="v1")
    p_rep.add_argument("--format", default="auto", choices=["auto", "csv", "jsonl", "json", "inspect", "inspect-eval", "promptfoo", "lm-eval", "swebench", "swebench-results"])
    p_rep.add_argument("--metric-name", help="Score key to extract from Inspect AI or lm-eval logs")
    p_rep.add_argument("--synthetic", action="store_true")
    p_rep.add_argument("--col", action="append")
    p_rep.add_argument("--overwrite", action="store_true")
    p_rep.add_argument("--json", action="store_true", dest="as_json")

    # 3. plan
    p_plan = sub.add_parser("plan", help="Allocate a finite eval budget across tasks, repeat runs, or judges")
    plan_sub = p_plan.add_subparsers(dest="plan_cmd", required=True)

    p_alloc = plan_sub.add_parser("allocate", help="Plan tasks x depth from a balanced pilot CSV/JSONL")
    p_alloc.add_argument("input", help="Pilot CSV/JSONL/JSON file")
    p_alloc.add_argument("--budget", type=int, required=True, help="New budget units per system")
    p_alloc.add_argument("--setup", type=int, default=0, help="Setup cost per task per system")
    p_alloc.add_argument("--unit", type=int, default=1, help="Cost per run/judge evaluation")
    p_alloc.add_argument("--design", choices=["nested", "crossed"], default="nested")
    p_alloc.add_argument("--target-tasks", type=int, help="Target panel task count")
    p_alloc.add_argument("--target-depth", type=int, help="Target panel depth (runs or judges)")
    p_alloc.add_argument("--scale", help="Score scale as min,max")
    p_alloc.add_argument("-o", "--output", type=Path, default=Path("evalskill_out/plan"))
    p_alloc.add_argument("--benchmark", default="Benchmark")
    p_alloc.add_argument("--version-label", default="v1")
    p_alloc.add_argument("--context")
    p_alloc.add_argument("--synthetic", action="store_true")
    p_alloc.add_argument("--col", action="append")
    p_alloc.add_argument("--overwrite", action="store_true")
    p_alloc.add_argument("--json", action="store_true", dest="as_json")

    p_bo = plan_sub.add_parser("budget-only", help="Zero-data check: does the cost model alone determine the best plan?")
    p_bo.add_argument("--design", choices=["nested", "crossed"], default="nested")
    p_bo.add_argument("--target-tasks", type=int, required=True)
    p_bo.add_argument("--target-depth", type=int, required=True)
    p_bo.add_argument("--budget", type=int, required=True)
    p_bo.add_argument("--setup", type=int, default=0)
    p_bo.add_argument("--unit", type=int, default=1)
    p_bo.add_argument("--json", action="store_true", dest="as_json")

    p_rot = plan_sub.add_parser("rotation", help="Compare rotating vs shared-prefix judges on a complete archive", add_help=False)
    p_rot.add_argument("extra", nargs=argparse.REMAINDER)

    # 4. audit
    p_aud = sub.add_parser("audit", help="Run deterministic audit primitives (T1-T8, IRT, G-theory, retest)")
    aud_sub = p_aud.add_subparsers(dest="audit_cmd", required=True)
    for name, desc in (
        ("trace", "Run T1-T8 trace audit primitives"),
        ("irt", "Fit regularized 1PL/2PL IRT saturation diagnostics"),
        ("g-theory", "Estimate G-theory judge variance components"),
        ("retest", "Forecast score differences on a new task batch or grader"),
        ("validate", "Validate an audit_summary.json against execution artifacts"),
    ):
        p_item = aud_sub.add_parser(name, help=desc, add_help=False)
        p_item.add_argument("extra", nargs=argparse.REMAINDER)

    # 5. convert
    p_conv = sub.add_parser("convert", help="Convert Inspect AI, lm-eval, SWE-bench, or JSONL logs to standard CSV")
    p_conv.add_argument("inputs", nargs="+", help="Input file(s), optional label=path")
    p_conv.add_argument("-o", "--output", type=Path, required=True, help="Output CSV path")
    p_conv.add_argument("--format", default="auto", choices=["auto", "csv", "jsonl", "json", "inspect", "inspect-eval", "promptfoo", "lm-eval", "swebench", "swebench-results"])
    p_conv.add_argument("--metric-name", help="Score key for Inspect AI or lm-eval")

    # 6. demo
    p_demo = sub.add_parser("demo", help="Run a built-in judge-drift illusion example and render HTML + Markdown reports")
    p_demo.add_argument("-o", "--output", type=Path, default=Path("evalskill_demo_out"))
    p_demo.add_argument("--overwrite", action="store_true")
    p_demo.add_argument("--json", action="store_true", dest="as_json")

    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            return _run_demo(args.output, args.overwrite, args.as_json)

        if args.command == "check":
            report = linter.run_check(
                args.inputs,
                output=args.output,
                left=args.left,
                right=args.right,
                before=args.before,
                after=args.after,
                condition=args.condition,
                scale=_parse_scale(args.scale),
                cap=args.cap,
                total_tasks=args.total_tasks,
                benchmark=args.benchmark,
                fmt=args.format,
                metric_name=args.metric_name,
                column_overrides=_parse_col_overrides(args.col),
                overwrite=args.overwrite,
            )
            if args.as_json:
                print(json.dumps(report, indent=2, ensure_ascii=False))
            else:
                use_color = (not args.no_color) and sys.stdout.isatty()
                print(xray_visual.render_terminal(report, color=use_color))
                if "artifacts" in report:
                    print(f"\n  Visual X-Ray HTML : {report['artifacts']['html']}")
                    print(f"  Summary JSON      : {report['artifacts']['json']}")
                    print(f"  Follow-up IDs     : {report['artifacts']['follow_up']}")
            if args.fail_on == "critical" and report["counts"]["critical"] > 0:
                return 2
            if args.fail_on == "warning" and (report["counts"]["critical"] > 0 or report["counts"]["warning"] > 0):
                return 2
            return 0

        if args.command == "convert":
            rows, meta = adapters.load_records(args.inputs, fmt=args.format, metric=args.metric_name)
            adapters.export_standard_csv(rows, args.output)
            print(json.dumps({
                "status": "converted",
                "rows": len(rows),
                "formats": meta["formats"],
                "output": str(args.output),
            }, indent=2))
            return 0

        if args.command == "doctor":
            if args.doctor_cmd == "judge":
                res = quick.run_quick_judge(
                    args.inputs,
                    args.output,
                    left=args.left,
                    right=args.right,
                    before=args.before,
                    after=args.after,
                    scale=_parse_scale(args.scale),
                    benchmark=args.benchmark,
                    version=args.version_label,
                    context=args.context,
                    data_origin="synthetic" if args.synthetic else "observed",
                    fmt=args.format,
                    overwrite=args.overwrite,
                    column_overrides=_parse_col_overrides(args.col),
                )
                _print_result(res, args.as_json)
                return 0
            if args.doctor_cmd == "version":
                res = quick.run_quick_version(
                    args.inputs,
                    args.output,
                    before=args.before,
                    after=args.after,
                    benchmark=args.benchmark,
                    version=args.version_label,
                    context=args.context,
                    data_origin="synthetic" if args.synthetic else "observed",
                    overwrite=args.overwrite,
                    column_overrides=_parse_col_overrides(args.col),
                )
                _print_result(res, args.as_json)
                return 0
            if args.doctor_cmd == "budget":
                res = quick.run_quick_budget(
                    args.inputs,
                    args.output,
                    left=args.left,
                    right=args.right,
                    cap=args.cap,
                    missing=args.missing,
                    independent=False if args.prefix else None,
                    benchmark=args.benchmark,
                    version=args.version_label,
                    context=args.context,
                    data_origin="synthetic" if args.synthetic else "observed",
                    overwrite=args.overwrite,
                    column_overrides=_parse_col_overrides(args.col),
                )
                _print_result(res, args.as_json)
                return 0
            return _delegate("scripts/matched_records.py", [args.doctor_cmd, *args.extra])

        if args.command == "repeats":
            metrics = [m.strip() for m in args.metrics.split(",") if m.strip()] if args.metrics else None
            res = quick.run_quick_repeats(
                args.inputs,
                args.output,
                left=args.left,
                right=args.right,
                condition=args.condition,
                metrics=metrics,
                k=args.k,
                missing=args.missing,
                order=args.order,
                stopping=args.stopping,
                resampling=args.resampling,
                benchmark=args.benchmark,
                version=args.version_label,
                data_origin="synthetic" if args.synthetic else "observed",
                fmt=args.format,
                metric_name=args.metric_name,
                overwrite=args.overwrite,
                column_overrides=_parse_col_overrides(args.col),
            )
            _print_result(res, args.as_json)
            return 0

        if args.command == "plan":
            if args.plan_cmd == "allocate":
                res = quick.run_quick_plan(
                    args.input,
                    args.output,
                    budget=args.budget,
                    setup=args.setup,
                    unit=args.unit,
                    design=args.design,
                    target_tasks=args.target_tasks,
                    target_depth=args.target_depth,
                    scale=_parse_scale(args.scale),
                    benchmark=args.benchmark,
                    version=args.version_label,
                    context=args.context,
                    data_origin="synthetic" if args.synthetic else "observed",
                    overwrite=args.overwrite,
                    column_overrides=_parse_col_overrides(args.col),
                )
                _print_result(res, args.as_json)
                return 0
            if args.plan_cmd == "budget-only":
                res = quick.run_budget_only(
                    design=args.design,
                    target_tasks=args.target_tasks,
                    target_depth=args.target_depth,
                    budget=args.budget,
                    setup=args.setup,
                    unit=args.unit,
                )
                if args.as_json:
                    print(json.dumps(res, indent=2, ensure_ascii=False))
                else:
                    print(res["recommendation"])
                return 0
            return _delegate("scripts/judge_rotation.py", args.extra)

        if args.command == "audit":
            mapping = {
                "trace": "tools/audit_primitives.py",
                "irt": "tools/irt_diagnostics.py",
                "g-theory": "tools/g_theory.py",
                "retest": "tools/transfer_report.py",
                "validate": "scripts/validate_audit_summary.py",
            }
            return _delegate(mapping[args.audit_cmd], args.extra)
    except (ValueError, FileNotFoundError, KeyError, OSError) as exc:
        print(f"evalskill error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
