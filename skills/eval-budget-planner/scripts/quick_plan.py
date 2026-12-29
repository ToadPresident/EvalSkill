#!/usr/bin/env python3
"""Zero-config standalone CLI for Eval Budget Planner.

Works directly inside an installed eval-budget-planner skill directory.
Supports cost-only dominance checks (no data required) and balanced pilot
G/D-study allocation from plain CSV/JSONL files.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import quick  # noqa: E402


def _parse_scale(text: str | None) -> tuple[float, float] | None:
    if not text:
        return None
    parts = [p.strip() for p in text.replace(":", ",").split(",")]
    if len(parts) != 2:
        raise ValueError("Scale must be 'min,max', e.g. --scale 0,1")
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


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bo = sub.add_parser("budget-only", help="Check if the cost model alone determines the best allocation")
    p_bo.add_argument("--design", choices=["nested", "crossed"], default="nested")
    p_bo.add_argument("--target-tasks", type=int, required=True)
    p_bo.add_argument("--target-depth", type=int, required=True)
    p_bo.add_argument("--budget", type=int, required=True)
    p_bo.add_argument("--setup", type=int, default=0)
    p_bo.add_argument("--unit", type=int, default=1)
    p_bo.add_argument("--json", action="store_true", dest="as_json")

    p_al = sub.add_parser("allocate", help="Plan tasks x depth from a balanced pilot CSV/JSONL")
    p_al.add_argument("input", help="Pilot CSV, JSONL, or JSON file")
    p_al.add_argument("--budget", type=int, required=True)
    p_al.add_argument("--setup", type=int, default=0)
    p_al.add_argument("--unit", type=int, default=1)
    p_al.add_argument("--design", choices=["nested", "crossed"], default="nested")
    p_al.add_argument("--target-tasks", type=int)
    p_al.add_argument("--target-depth", type=int)
    p_al.add_argument("--scale")
    p_al.add_argument("-o", "--output", type=Path, default=Path("plan_out"))
    p_al.add_argument("--benchmark", default="Benchmark")
    p_al.add_argument("--version-label", default="v1")
    p_al.add_argument("--context")
    p_al.add_argument("--synthetic", action="store_true")
    p_al.add_argument("--col", action="append")
    p_al.add_argument("--overwrite", action="store_true")
    p_al.add_argument("--json", action="store_true", dest="as_json")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "budget-only":
            res = quick.run_budget_only(
                design=args.design, target_tasks=args.target_tasks, target_depth=args.target_depth,
                budget=args.budget, setup=args.setup, unit=args.unit,
            )
            if args.as_json:
                print(json.dumps(res, indent=2, ensure_ascii=False))
            else:
                print(res["recommendation"])
            return 0
        res = quick.run_quick_plan(
            args.input, args.output, budget=args.budget, setup=args.setup, unit=args.unit,
            design=args.design, target_tasks=args.target_tasks, target_depth=args.target_depth,
            scale=_parse_scale(args.scale), benchmark=args.benchmark, version=args.version_label,
            context=args.context, data_origin="synthetic" if args.synthetic else "observed",
            overwrite=args.overwrite, column_overrides=_parse_cols(args.col),
        )
        if args.as_json:
            print(json.dumps({k: v for k, v in res.items() if k != "markdown"}, indent=2, ensure_ascii=False))
        else:
            print(res["markdown"].strip())
            print("\n---")
            print(f"Verified plan bundle: {res['output']}")
            print(f"  HTML: {res['report_html']}")
        return 0
    except (ValueError, FileNotFoundError, KeyError, OSError) as exc:
        parser.exit(1, f"quick_plan failed: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
