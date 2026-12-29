"""Render or verify Markdown metric slots against executed measurements."""

import argparse
from decimal import Decimal, ROUND_HALF_UP, localcontext
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


SLOT = re.compile(r"\{\{(metric|percent):([^{}\r\n]+)\}\}")
UNRESOLVED = re.compile(r"\{\{\s*(?:metric|percent)\b")


def validated_metrics(path, artifacts, tool_log):
    # Validate exactly the same bytes that we render, even if the source file changes.
    raw = path.read_bytes()
    validator = Path(__file__).with_name("validate_audit_summary.py")
    with tempfile.TemporaryDirectory() as directory:
        copy = Path(directory) / "audit_summary.json"
        copy.write_bytes(raw)
        source = ["--tool-log", str(tool_log)] if tool_log else [
            "--artifacts", str(artifacts or path.parent / "metric_artifacts")]
        result = subprocess.run([sys.executable, str(validator), str(copy), *source],
                                capture_output=True, text=True)
        if result.returncode:
            raise ValueError(result.stderr.strip() or "Metric validation failed")
    return json.loads(raw, parse_float=Decimal)["verified_metrics"]


def render(template, metrics):
    used = set()

    def replace(match):
        kind, name = match.groups()
        if name not in metrics:
            raise ValueError(f"Unknown verified metric {name!r}")
        used.add(name)
        value = metrics[name]
        if kind == "metric":
            return str(value)
        with localcontext() as context:
            value = Decimal(value)
            context.prec = max(28, len(value.as_tuple().digits) + 4, value.adjusted() + 5)
            percentage = (100 * value).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        return f"{percentage}%"

    body, count = SLOT.subn(replace, template)
    if UNRESOLVED.search(body):
        raise ValueError("Malformed metric slot in template")
    if not count:
        raise ValueError("The template contains no computed metric slots")
    return body.encode("utf-8"), count, used


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("template", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--verify", action="store_true",
                        help="Compare the existing report byte-for-byte with a fresh rendering")
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--artifacts", type=Path, help="Directory of successful command captures")
    sources.add_argument("--tool-log", type=Path, help="Native harness tools.jsonl next to its case.json")
    args = parser.parse_args()
    try:
        if args.report.resolve() in {args.summary.resolve(), args.template.resolve()}:
            raise ValueError("Use a separate output report path")
        metrics = validated_metrics(args.summary, args.artifacts, args.tool_log)
        rendered, slots, used = render(args.template.read_bytes().decode("utf-8"), metrics)
        if args.verify:
            if args.report.read_bytes() != rendered:
                raise ValueError("Published report differs from the template rendered with executed values")
        else:
            with tempfile.NamedTemporaryFile(dir=args.report.parent, delete=False) as temp:
                temp.write(rendered)
            try:
                os.replace(temp.name, args.report)
            finally:
                Path(temp.name).unlink(missing_ok=True)
    except (KeyError, OSError, ValueError) as exc:
        parser.exit(1, f"Report check failed: {exc}\n")
    action = "Verified" if args.verify else "Rendered"
    print(f"{action} {slots} bound slots ({len(used)}/{len(metrics)} distinct verified metrics). "
          "Other prose and source quotations are copied from the supplied template; "
          "their factual accuracy requires a separate check.")


if __name__ == "__main__":
    main()
