import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator


SKILL = Path(__file__).resolve().parents[1] / "skills" / "m2m-validity-audit"
SCHEMA = json.loads((SKILL / "schema" / "audit_summary.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)
DIMENSIONS = ("content", "criterion", "construct", "external", "consequential")


@pytest.fixture
def summary():
    return {
        "benchmark_id": "demo",
        "claims": [{
            "owner": "author",
            "statement": "The score measures completion on the sampled tasks.",
            "dimensions": {
                name: {
                    "verdict": "caution",
                    "decisive_evidence": "The audit inspects the fixed sample in Table 1.",
                    "falsification": "A representative rerun could change this judgment.",
                } for name in DIMENSIONS
            },
        }],
        "detected_traps": [],
        "verified_metrics": {},
    }


def test_schema_and_both_grounding_modes(summary):
    Draft202012Validator.check_schema(SCHEMA)
    VALIDATOR.validate(summary)
    judgment = summary["claims"][0]["dimensions"]["content"]
    judgment["trace_refs"] = [{"trace_id": "trace-42", "field": "score"}]
    summary["detected_traps"] = ["T7"]
    summary["verified_metrics"] = {"pass_count": 9, "pass_rate": 0.45}
    assert not VALIDATOR.is_valid(summary)
    summary["metric_sources"] = {name: {"artifact_id": "run", "metric_key": "/" + name}
                                 for name in summary["verified_metrics"]}
    VALIDATOR.validate(summary)


@pytest.mark.parametrize("key", DIMENSIONS)
def test_each_dimension_is_required(summary, key):
    del summary["claims"][0]["dimensions"][key]
    assert not VALIDATOR.is_valid(summary)


@pytest.mark.parametrize(("key", "bad"), [
    ("verdict", "reasonable*"),
    ("decisive_evidence", "   "),
    ("falsification", None),
    ("trace_refs", [{"trace_id": "T01"}]),
    ("trace_refs", [{"trace_id": "T01", "field": "score", "extra": "note"}]),
])
def test_malformed_judgment(summary, key, bad):
    summary["claims"][0]["dimensions"]["construct"][key] = bad
    assert not VALIDATOR.is_valid(summary)


@pytest.mark.parametrize(("key", "bad"), [
    ("claims", []),
    ("claims", [{"owner": "author", "statement": "One verdict for the entire benchmark."}]),
    ("detected_traps", ["T1", "T1"]),
    ("detected_traps", ["T9"]),
    ("verified_metrics", {"mean": True}),
    ("verified_metrics", {"mean": None}),
    ("verified_metrics", {"mean": "0.92"}),
    ("undeclared", 0),
])
def test_invalid_summaries(summary, key, bad):
    summary[key] = bad
    assert not VALIDATOR.is_valid(summary)


def test_owner_required(summary):
    del summary["claims"][0]["owner"]
    assert not VALIDATOR.is_valid(summary)


def test_validator_reads_file_and_rejects_nonstandard_json(summary, tmp_path):
    path = tmp_path / "audit_summary.json"
    cmd = [sys.executable, str(SKILL / "scripts" / "validate_audit_summary.py"), str(path)]
    payload = json.dumps(summary)
    path.write_text(payload, encoding="utf-8")
    subprocess.run(cmd, check=True)
    for replacement in ('{"mean": NaN}', '{"mean": 1e1000}', '{"mean": 1, "mean": 0}'):
        path.write_text(payload.replace('"verified_metrics": {}', '"verified_metrics": ' + replacement),
                        encoding="utf-8")
        error = subprocess.run(cmd, capture_output=True, text=True)
        assert error.returncode != 0 and "Invalid audit summary" in error.stderr

def test_local_capture_exact_comparison_and_historical_compatibility(summary, tmp_path):
    scripts = SKILL / "scripts"
    artifacts = tmp_path / "metric_artifacts"
    capture = [sys.executable, str(scripts / "metric_artifacts.py"), "--benchmark-id", "demo",
               "--output-dir", str(artifacts), "--", sys.executable, "-c"]
    failure = subprocess.run(capture + ["print('failed'); raise SystemExit(1)"], capture_output=True)
    assert failure.returncode != 0 and not artifacts.exists()
    capture_ok = capture + ["print('{\"per/system\":[3188,0.1234567890123456789]}')"]
    identifier = subprocess.check_output(capture_ok, text=True).strip()
    assert identifier == subprocess.check_output(capture_ok, text=True).strip()
    output = tmp_path / "audit_summary.json"
    check = [sys.executable, str(scripts / "validate_audit_summary.py"), str(output)]
    summary["verified_metrics"] = {"pass_count": 3188, "rate": 0}
    summary["metric_sources"] = {
        "pass_count": {"artifact_id": identifier, "metric_key": "/per~1system/0"},
        "rate": {"artifact_id": identifier, "metric_key": "/per~1system/1"},
    }
    raw = json.dumps(summary).replace('"rate": 0', '"rate": 0.1234567890123456789')
    output.write_text(raw)
    subprocess.run(check, check=True)
    for corrupt in (raw.replace("3188", "3138"), raw.replace("6789", "6788", 1),
                    raw.replace("/per~1system/0", "/missing"), raw.replace('"demo"', '"other"')):
        output.write_text(corrupt)
        assert subprocess.run(check, capture_output=True).returncode != 0
    del summary["metric_sources"]
    output.write_text(json.dumps(summary))
    assert subprocess.run(check, capture_output=True).returncode != 0
    subprocess.run(check + ["--archive-structure-only"], check=True)
