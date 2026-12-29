#!/usr/bin/env python3
"""Diagnose recorded benchmark differences and replay the resulting evidence bundle."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))

from answer_question import check_bundle, numeric_fields
import doctor_budget
import doctor_judge
import doctor_report
import doctor_version
import metric_artifacts
from validate_audit_summary import parse_json

ANALYSES = {"version": doctor_version, "judge": doctor_judge, "budget": doctor_budget}
CODE = ("benchmark_doctor", "doctor_report", "question_report", "metric_artifacts",
        "validate_audit_summary", "answer_question", "disclosure", "repeat_analysis", "measurement_tools")


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _text(value):
    return isinstance(value, str) and 0 < len(value) <= 2048 and value.isprintable() and value.strip() == value


def validate(profile, observation_bytes, request, allow_demo):
    kind = request["kind"]
    keys = {"schema_version", "benchmark", "kind", "context", "data_origin", "source", "observations_sha256"}
    if kind == "judge":
        keys.add("score_scale")
    if not isinstance(profile, dict) or set(profile) != keys:
        raise ValueError("Expected profile fields " + ", ".join(sorted(keys)))
    if type(profile["schema_version"]) is not int or profile["schema_version"] != 1 or profile["kind"] != kind:
        raise ValueError("Incompatible profile version or comparison kind")
    if kind == "judge":
        scale = profile["score_scale"]
        if (not isinstance(scale, dict) or set(scale) != {"min", "max"}
                or any(type(scale[k]) not in (int, float) or scale[k] != request.get("scale_" + k)
                       for k in ("min", "max"))):
            raise ValueError("The requested judge scale differs from the source profile")
    b = profile["benchmark"]
    if not isinstance(b, dict) or set(b) != {"name", "version"} or not all(map(_text, b.values())):
        raise ValueError("Specify benchmark name and version")
    if not _text(profile["source"]) or not _text(profile["context"]):
        raise ValueError("Specify a source locator and one comparison context")
    if profile["data_origin"] != "observed" and not (allow_demo and profile["data_origin"] == "synthetic"):
        raise ValueError("Observed data required. Use --allow-demo only for declared synthetic fixtures")
    if profile["observations_sha256"] != digest(observation_bytes):
        raise ValueError("Observations differ from the profile fingerprint")


def compute(packet, request, allow_demo=False):
    if not isinstance(request, dict) or len(encode(request)) > 8192:
        raise ValueError("Expected one small JSON request")
    kind = request.get("kind")
    if not isinstance(kind, str) or kind not in ANALYSES:
        raise ValueError("Select judge, version or budget")
    profile_bytes = (packet / "profile.json").read_bytes()
    observation_bytes = (packet / "observations.json").read_bytes()
    profile = parse_json(profile_bytes.decode())
    validate(profile, observation_bytes, request, allow_demo)
    rows = parse_json(observation_bytes.decode())
    result = ANALYSES[kind].analyze(rows, request)
    inputs = {"observations_sha256": digest(observation_bytes), "profile_sha256": digest(profile_bytes),
              "request_sha256": digest(encode(request)),
              "scripts": {name: digest((HERE / (name + ".py")).read_bytes())
                          for name in (*CODE, "doctor_" + kind)}}
    return dict(kind="benchmark_doctor_v1", inputs=inputs, benchmark=profile["benchmark"],
                context=profile["context"], source=profile["source"], data_origin=profile["data_origin"],
                request=request, results={kind: result})


def files_for(payload):
    kind = payload["request"]["kind"]
    benchmark = payload["benchmark"]["name"]
    command = ["benchmark_doctor", kind, payload["inputs"]["request_sha256"]]
    raw = metric_artifacts.artifact_bytes(benchmark, command, encode(payload).decode())
    identifier = metric_artifacts.artifact_id(raw)
    summary = {key: value for key, value in payload.items() if key != "results"}
    result = payload["results"][kind]
    values, refs = {}, {}
    for path, value in numeric_fields(payload["results"]):
        key = ".".join(path)
        values[key] = value
        refs[key] = dict(artifact_id=identifier, metric_key="/results/" + "/".join(path))
    report, page, checks = doctor_report.render(payload)
    files = {"report.md": report.encode(), "report.html": page.encode(),
             "follow_up.json": encode(checks), f"metric_artifacts/{identifier}.json": raw}
    summary.update(benchmark_id=benchmark, artifact_id=identifier, status=result["status"],
                   verified_metrics=values, metric_sources=refs,
                   files_sha256={k: digest(v) for k, v in files.items()})
    files["question_summary.json"] = encode(summary)
    return files


def run(packet, request, output, *, verify=False, allow_demo=False):
    if not verify and output.exists():
        raise ValueError("Use a fresh output directory, or --verify for an existing run")
    files = files_for(compute(packet, request, allow_demo))
    if verify:
        return check_bundle(output, files)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        bundle = Path(tmp) / "run"
        (bundle / "metric_artifacts").mkdir(parents=True)
        for name, content in files.items():
            (bundle / name).write_bytes(content)
        identifier = check_bundle(bundle, files)
        bundle.rename(output)
    return identifier


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("packet", "request", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--verify", action="store_true", help="Recompute and check every delivered file")
    parser.add_argument("--allow-demo", action="store_true", help="Allow explicitly labelled synthetic inputs")
    args = parser.parse_args(argv)
    try:
        request = parse_json(args.request.read_text(encoding="utf-8"))
        identifier = run(args.packet, request, args.output, verify=args.verify, allow_demo=args.allow_demo)
    except (KeyError, TypeError, OSError, ValueError, OverflowError, RecursionError) as exc:
        parser.exit(1, f"Benchmark Doctor failed: {exc}\n")
    print(json.dumps(dict(status="verified" if args.verify else "computed", artifact_id=identifier)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
