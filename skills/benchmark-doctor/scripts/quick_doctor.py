#!/usr/bin/env python3
"""Zero-config standalone CLI for Benchmark Doctor and repeat comparisons.

Works directly inside an installed benchmark-doctor skill directory with no
external evalskill package required. Automatically reads CSV, JSONL, JSON,
Inspect AI logs, lm-eval sample logs, and SWE-bench reports, runs the exact
deterministic engine, and verifies the delivered bundle by replay.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import adapters  # noqa: E402
import linter  # noqa: E402
import quick  # noqa: E402
import xray_visual  # noqa: E402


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


def _parse_cols(items: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in items or []:
        if "=" not in pair:
            raise ValueError(f"Expected role=column in --col {pair!r}")
        k, v = pair.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def _emit(result: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps({k: v for k, v in result.items() if k != "markdown"}, indent=2, ensure_ascii=False))
        return
    print(result["markdown"].strip())
    print("\n---")
    print(f"Verified report bundle: {result['output']}")
    print(f"  HTML: {result['report_html']}")
    if "follow_up" in result:
        print(f"  Follow-up IDs: {result['follow_up']}")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_k = sub.add_parser("check", help="Auto-lint logs for eval illusions, judge drift, pass@k flips, and saturation")
    p_k.add_argument("inputs", nargs="+")
    p_k.add_argument("-o", "--output", type=Path, default=Path("doctor_out/xray"))
    p_k.add_argument("--left")
    p_k.add_argument("--right")
    p_k.add_argument("--before")
    p_k.add_argument("--after")
    p_k.add_argument("--condition")
    p_k.add_argument("--scale")
    p_k.add_argument("--cap", type=int)
    p_k.add_argument("--total-tasks", type=int)
    p_k.add_argument("--benchmark")
    p_k.add_argument("--format", default="auto")
    p_k.add_argument("--metric-name")
    p_k.add_argument("--col", action="append")
    p_k.add_argument("--fail-on", choices=["none", "critical", "warning"], default="none")
    p_k.add_argument("--no-color", action="store_true")
    p_k.add_argument("--overwrite", action="store_true")
    p_k.add_argument("--json", action="store_true", dest="as_json")

    p_j = sub.add_parser("judge", help="Diagnose score/ranking shifts after a judge change")
    p_j.add_argument("inputs", nargs="+")
    p_j.add_argument("-o", "--output", type=Path, default=Path("doctor_out/judge"))
    p_j.add_argument("--left")
    p_j.add_argument("--right")
    p_j.add_argument("--before")
    p_j.add_argument("--after")
    p_j.add_argument("--scale")
    p_j.add_argument("--benchmark", default="Benchmark")
    p_j.add_argument("--version-label", default="v1")
    p_j.add_argument("--context")
    p_j.add_argument("--synthetic", action="store_true")
    p_j.add_argument("--format", default="auto")
    p_j.add_argument("--col", action="append")
    p_j.add_argument("--overwrite", action="store_true")
    p_j.add_argument("--json", action="store_true", dest="as_json")

    p_v = sub.add_parser("version", help="Compare item manifests across two releases")
    p_v.add_argument("inputs", nargs="+")
    p_v.add_argument("-o", "--output", type=Path, default=Path("doctor_out/version"))
    p_v.add_argument("--before")
    p_v.add_argument("--after")
    p_v.add_argument("--benchmark", default="Benchmark")
    p_v.add_argument("--version-label", default="release-diff")
    p_v.add_argument("--context")
    p_v.add_argument("--synthetic", action="store_true")
    p_v.add_argument("--col", action="append")
    p_v.add_argument("--overwrite", action="store_true")
    p_v.add_argument("--json", action="store_true", dest="as_json")

    p_b = sub.add_parser("budget", help="Check timely submission vs passing state at a step/turn cap")
    p_b.add_argument("inputs", nargs="+")
    p_b.add_argument("-o", "--output", type=Path, default=Path("doctor_out/budget"))
    p_b.add_argument("--left")
    p_b.add_argument("--right")
    p_b.add_argument("--cap", type=int)
    p_b.add_argument("--missing", choices=["bounds", "failure"], default="bounds")
    p_b.add_argument("--prefix", action="store_true")
    p_b.add_argument("--benchmark", default="Benchmark")
    p_b.add_argument("--version-label", default="v1")
    p_b.add_argument("--context")
    p_b.add_argument("--synthetic", action="store_true")
    p_b.add_argument("--col", action="append")
    p_b.add_argument("--overwrite", action="store_true")
    p_b.add_argument("--json", action="store_true", dest="as_json")

    p_r = sub.add_parser("repeats", help="Compare pass@1, pass@k (any), pass^k (all), and prefix success")
    p_r.add_argument("inputs", nargs="+")
    p_r.add_argument("-o", "--output", type=Path, default=Path("doctor_out/repeats"))
    p_r.add_argument("--left")
    p_r.add_argument("--right")
    p_r.add_argument("--condition")
    p_r.add_argument("--metrics")
    p_r.add_argument("-k", default="common")
    p_r.add_argument("--missing", choices=["bounds", "failure", "exclude"], default="bounds")
    p_r.add_argument("--order", choices=["auto", "trial_numeric", "none"], default="auto")
    p_r.add_argument("--stopping", choices=["fixed", "outcome_dependent"], default="fixed")
    p_r.add_argument("--resampling", choices=["item", "none"], default="item")
    p_r.add_argument("--benchmark", default="Benchmark")
    p_r.add_argument("--version-label", default="v1")
    p_r.add_argument("--format", default="auto")
    p_r.add_argument("--metric-name")
    p_r.add_argument("--synthetic", action="store_true")
    p_r.add_argument("--col", action="append")
    p_r.add_argument("--overwrite", action="store_true")
    p_r.add_argument("--json", action="store_true", dest="as_json")

    p_c = sub.add_parser("convert", help="Convert Inspect AI, lm-eval, SWE-bench, or JSONL logs to CSV")
    p_c.add_argument("inputs", nargs="+")
    p_c.add_argument("-o", "--output", type=Path, required=True)
    p_c.add_argument("--format", default="auto")
    p_c.add_argument("--metric-name")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "check":
            report = linter.run_check(
                args.inputs, output=args.output, left=args.left, right=args.right,
                before=args.before, after=args.after, condition=args.condition,
                scale=_parse_scale(args.scale), cap=args.cap, total_tasks=args.total_tasks,
                benchmark=args.benchmark, fmt=args.format, metric_name=args.metric_name,
                column_overrides=_parse_cols(args.col), overwrite=args.overwrite,
            )
            if args.as_json:
                print(json.dumps(report, indent=2, ensure_ascii=False))
            else:
                print(xray_visual.render_terminal(report, color=(not args.no_color) and sys.stdout.isatty()))
                if "artifacts" in report:
                    print(f"\n  Visual X-Ray HTML : {report['artifacts']['html']}")
                    print(f"  Follow-up IDs     : {report['artifacts']['follow_up']}")
            if args.fail_on == "critical" and report["counts"]["critical"] > 0:
                return 2
            if args.fail_on == "warning" and (report["counts"]["critical"] > 0 or report["counts"]["warning"] > 0):
                return 2
            return 0
        if args.cmd == "convert":
            rows, meta = adapters.load_records(args.inputs, fmt=args.format, metric=args.metric_name)
            adapters.export_standard_csv(rows, args.output)
            print(json.dumps({"status": "converted", "rows": len(rows), "formats": meta["formats"], "output": str(args.output)}, indent=2))
            return 0
        if args.cmd == "judge":
            res = quick.run_quick_judge(
                args.inputs, args.output, left=args.left, right=args.right, before=args.before, after=args.after,
                scale=_parse_scale(args.scale), benchmark=args.benchmark, version=args.version_label,
                context=args.context, data_origin="synthetic" if args.synthetic else "observed",
                fmt=args.format, overwrite=args.overwrite, column_overrides=_parse_cols(args.col),
            )
        elif args.cmd == "version":
            res = quick.run_quick_version(
                args.inputs, args.output, before=args.before, after=args.after,
                benchmark=args.benchmark, version=args.version_label, context=args.context,
                data_origin="synthetic" if args.synthetic else "observed",
                overwrite=args.overwrite, column_overrides=_parse_cols(args.col),
            )
        elif args.cmd == "budget":
            res = quick.run_quick_budget(
                args.inputs, args.output, left=args.left, right=args.right, cap=args.cap,
                missing=args.missing, independent=False if args.prefix else None,
                benchmark=args.benchmark, version=args.version_label, context=args.context,
                data_origin="synthetic" if args.synthetic else "observed",
                overwrite=args.overwrite, column_overrides=_parse_cols(args.col),
            )
        else:
            metrics = [m.strip() for m in args.metrics.split(",") if m.strip()] if args.metrics else None
            res = quick.run_quick_repeats(
                args.inputs, args.output, left=args.left, right=args.right, condition=args.condition,
                metrics=metrics, k=args.k, missing=args.missing, order=args.order, stopping=args.stopping,
                resampling=args.resampling, benchmark=args.benchmark, version=args.version_label,
                data_origin="synthetic" if args.synthetic else "observed", fmt=args.format,
                metric_name=args.metric_name, overwrite=args.overwrite, column_overrides=_parse_cols(args.col),
            )
        _emit(res, args.as_json)
        return 0
    except (ValueError, FileNotFoundError, KeyError, OSError) as exc:
        parser.exit(1, f"quick_doctor failed: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
