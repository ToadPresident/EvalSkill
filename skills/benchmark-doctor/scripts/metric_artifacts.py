"""Capture a local measurement command's JSON stdout for binding reported numbers."""

import argparse
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from validate_audit_summary import parse_json


def stdout_values(stdout):
    # Exact decimals distinguish a rounded JSON assertion from the tool's number.
    parse_json(stdout)
    return json.loads(stdout, parse_float=Decimal)


def artifact_bytes(benchmark_id, command, stdout):
    content = {"benchmark_id": benchmark_id, "command": command, "exit_code": 0, "stdout": stdout}
    return (json.dumps(content, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def artifact_id(raw):
    return hashlib.sha256(raw).hexdigest()


def stored_artifact(directory, benchmark_id, identifier):
    if not re.fullmatch("[0-9a-f]{64}", identifier):
        raise ValueError("Invalid metric artifact ID")
    raw = (directory / (identifier + ".json")).read_bytes()
    record = parse_json(raw.decode("utf-8"))
    if (artifact_id(raw) != identifier or record.get("benchmark_id") != benchmark_id
            or type(record.get("exit_code")) is not int or record["exit_code"] != 0):
        raise ValueError(f"Unmatched metric artifact {identifier}")
    return stdout_values(record["stdout"])


def tool_artifacts(events):
    """Expose successful, model-visible structured outputs of the native harness."""
    artifacts = {}
    ids = set()
    for event in events:
        identifier = event["tool_call_id"]
        if identifier in ids:
            raise ValueError("Repeated execution artifact ID")
        ids.add(identifier)
        result = parse_json(event["content"])
        if not isinstance(result, dict) or result.get("ok") is not True:
            continue
        if event["name"] == "run_audit" and isinstance(result.get("result"), dict):
            # Use the observed result as visible in the final-writing request.
            artifacts[identifier] = stdout_values(event["content"])["result"]
        elif (event["name"] == "python" and result.get("exit_code") == 0
              and not result.get("timed_out") and not result.get("output_truncated")):
            try:
                artifacts[identifier] = stdout_values(result["output"])
            except (ValueError, TypeError):
                pass  # Printed prose is evidence for a reader, not a bindable JSON field.
    return artifacts


def pointer_value(obj, pointer):
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise ValueError(f"Expected a metric JSON Pointer, got {pointer!r}")
    for token in pointer[1:].split("/"):
        if re.search(r"~(?![01])", token):
            raise ValueError(f"Invalid JSON Pointer {pointer!r}")
        key = token.replace("~1", "/").replace("~0", "~")
        if isinstance(obj, dict) and key in obj:
            obj = obj[key]
        elif isinstance(obj, list) and re.fullmatch(r"0|[1-9][0-9]*", key) and int(key) < len(obj):
            obj = obj[int(key)]
        else:
            raise ValueError(f"No such metric field {pointer!r}")
    if type(obj) not in (int, float, Decimal):
        raise ValueError(f"Metric field {pointer!r} must be numeric")
    return obj


def check_bindings(summary, load_artifact):
    metrics = summary["verified_metrics"]
    sources = summary.get("metric_sources", {})
    if set(metrics) != set(sources):
        raise ValueError("metric_sources must match verified_metrics, one source per number")
    cache = {}
    for name, value in metrics.items():
        ref = sources[name]
        identifier = ref["artifact_id"]
        if identifier not in cache:
            cache[identifier] = load_artifact(identifier)
        output = cache[identifier]
        if isinstance(output, dict) and output.get("kind") in ("repeat_question_v1", "benchmark_doctor_v1"):
            # A swapped pointer must fail even if the two groups have equal scores.
            if ref["metric_key"] != "/results/" + name.replace(".", "/"):
                raise ValueError(f"{name}: field differs from the executed comparison role")
        calculated = pointer_value(output, ref["metric_key"])
        if Decimal(str(calculated)) != Decimal(str(value)):
            raise ValueError(f"{name}: reported {value} differs from executed value {calculated}")


def capture(benchmark_id, directory, command):
    if not benchmark_id.strip() or not command:
        raise ValueError("Supply a benchmark ID and a measurement command")
    run = subprocess.run(command, stdout=subprocess.PIPE, check=True)
    stdout = run.stdout.decode("utf-8")
    stdout_values(stdout)
    raw = artifact_bytes(benchmark_id, command, stdout)
    identifier = artifact_id(raw)
    directory.mkdir(parents=True, exist_ok=True)
    final = directory / (identifier + ".json")
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
        temp.write(raw)
    try:
        try:
            os.link(temp.name, final)
        except FileExistsError:
            if final.read_bytes() != raw:
                raise ValueError("Existing metric artifact differs from captured output")
    finally:
        Path(temp.name).unlink()
    return identifier


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark-id", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
    try:
        ident = capture(args.benchmark_id, args.output_dir, cmd)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Measurement capture failed: {exc}\n")
    print(ident)


if __name__ == "__main__":
    main()
