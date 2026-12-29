"""Offline checks of the finite-design operator. Every pilot in this file is a fixture."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "eval-budget-planner" / "scripts"
QUERY = dict(kind="design", budget=24, setup=0, unit=1)


def write(path, value):
    path.write_bytes(json.dumps(value).encode())


def read(path):
    return json.loads(path.read_bytes())


def rows():
    return [dict(system=s, item=str(i), repeat=str(j), score=(i * 3 + j + k * i) % 10 + 1)
            for k, s in enumerate(("B", "A")) for i in range(8) for j in range(3)]


def packet(root, records, *, query=QUERY, **options):
    data = root / "pilot"
    data.mkdir(exist_ok=True)
    write(data / "observations.json", records)
    profile = dict(schema_version=1, kind="design", benchmark=dict(name="Study", version="v1"),
                   source="Test fixture", context="Balanced pilot", data_origin="synthetic",
                   score_scale=dict(min=1, max=10), design="nested", target_tasks=30, target_depth=4,
                   observations_sha256=sha256((data / "observations.json").read_bytes()).hexdigest())
    write(data / "profile.json", profile | options)
    write(root / "request.json", query)
    return data


def cli(root, *flags, scripts=SCRIPTS, target="result"):
    cmd = [sys.executable, "-I", "-B", scripts / "plan_measurement.py", "--packet", "pilot",
           "--request", "request.json", "--output", target, *flags]
    return subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=30)


def result(root, *flags, scripts=SCRIPTS, target="result"):
    proc = cli(root, "--allow-demo", *flags, scripts=scripts, target=target)
    assert proc.returncode == 0, proc.stderr
    identifier = json.loads(proc.stdout)["artifact_id"]
    out = root / target
    summary = read(out / "question_summary.json")
    raw = out / "metric_artifacts" / (identifier + ".json")
    assert sha256(raw.read_bytes()).hexdigest() == identifier == summary["artifact_id"]
    return summary, json.loads(read(raw)["stdout"])["results"]["design"]


def test_copied_operator_replays_a_pilot_without_target_data(tmp_path):
    installed = tmp_path / "installed"
    shutil.copytree(SCRIPTS, installed, ignore=shutil.ignore_patterns("__pycache__"))
    pilot = rows()
    for i, row in enumerate(pilot):
        row["repeat"] = str(i)  # Independent, local run IDs. No common seeds.
    data = packet(tmp_path, pilot)
    out = tmp_path / "result"
    assert cli(tmp_path, scripts=installed).returncode and not out.exists()
    summary, plan = result(tmp_path, scripts=installed)
    assert summary["systems"] == ["A", "B"] and summary["inputs"]["pilot_shape"] == [2, 8, 3]
    assert summary["score_scale"] == {"min": 1, "max": 10}
    assert summary["verified_metrics"]["design.selected.cost"] == plan["selected"]["cost"] <= 24
    assert summary["data_origin"] == "synthetic"
    assert summary["status"] == plan["status"]
    for name in ("report.html", "report.md"):
        assert "synthetic" in (out / name).read_text(encoding="utf-8").lower()
    assert cli(tmp_path, "--verify", scripts=installed).returncode  # demo opt-in also required on replay
    assert cli(tmp_path, "--allow-demo", scripts=installed).returncode  # never overwrite
    (data / "hidden.json").write_text("invalid file outside the pilot contract", encoding="utf-8")
    assert result(tmp_path, "--verify", scripts=installed) == (summary, plan)
    for p in [out / "report.md", out / "report.html", installed / "design_study.py", data / "profile.json",
              data / "observations.json", out / "metric_artifacts" / (summary["artifact_id"] + ".json")]:
        content = p.read_bytes()
        p.write_bytes(content + b"\n")
        failed = cli(tmp_path, "--verify", "--allow-demo", scripts=installed)
        assert failed.returncode, p
        p.write_bytes(content)
    # Changing an equal-valued role also invalidates the regenerated summary.
    refs = summary["metric_sources"]
    key = next(k for k, v in summary["verified_metrics"].items() if k != "design.selected.cost"
               and v == plan["selected"]["cost"])
    refs[key] = refs["design.selected.cost"]
    write(out / "question_summary.json", summary)
    assert cli(tmp_path, "--verify", "--allow-demo", scripts=installed).returncode


def test_crossed_judge_axis_stable_after_rescaling_and_row_permutation(tmp_path):
    pilot = rows()
    packet(tmp_path, pilot, design="crossed", data_origin="observed")
    first = cli(tmp_path)
    assert not first.returncode, first.stderr
    summary, plan = result(tmp_path, "--verify")
    normalized = [dict(r, score=(r["score"] - 1) / 9) for r in reversed(pilot)]
    packet(tmp_path, normalized, design="crossed", score_scale={"min": 0, "max": 1})
    other, matched = result(tmp_path, target="other")
    assert plan == matched
    assert summary["artifact_id"] != other["artifact_id"]
    assert cli(tmp_path, "--verify", "--allow-demo").returncode


@pytest.mark.parametrize("change", [
    dict(score=None), dict(score=True), dict(score=11), dict(score=float("nan")), dict(score=float("inf")),
    dict(item=" x"), dict(system=""), dict(repeat=False), dict(repeat="unshared"), dict(hidden_grade=1),
])
def test_rejects_invalid_scores_and_misaligned_judge_identities(tmp_path, change):
    pilot = rows()
    pilot[0].update(change)
    packet(tmp_path, pilot, design="crossed")
    failed = cli(tmp_path, "--allow-demo")
    assert failed.returncode and not (tmp_path / "result").exists()


def test_rejects_duplicate_or_unbalanced_records(tmp_path):
    pilot = rows()
    for records in (pilot[:-1], pilot[3:], pilot + pilot[:1], pilot[:24],
                    [dict(r, system="x y" if r["system"] == "A" else "x  y") for r in pilot]):
        packet(tmp_path, records)
        assert cli(tmp_path, "--allow-demo").returncode and not (tmp_path / "result").exists()


@pytest.mark.parametrize("kwargs", [
    dict(query=QUERY | {"setup": -1}), dict(query=QUERY | {"unit": True}), dict(query=QUERY | {"budget": 1}),
    dict(query=QUERY | {"target_depth": 1}), dict(query=QUERY | {"output": "other"}),
    dict(target_depth=0), dict(target_tasks=True), dict(score_scale={"min": 1, "max": 1}),
    dict(benchmark={"name": "bad\n", "version": "1"}), dict(data_origin="undisclosed"),
])
def test_profile_owns_scale_and_target_request_owns_cost_only(tmp_path, kwargs):
    packet(tmp_path, rows(), **kwargs)
    assert cli(tmp_path, "--allow-demo").returncode and not (tmp_path / "result").exists()


def test_duplicate_json_keys_rejected_even_with_frozen_fingerprint(tmp_path):
    data = packet(tmp_path, rows())
    path = data / "observations.json"
    path.write_bytes(path.read_bytes().replace(b"{", b'{"score": 0,', 1))
    p = data / "profile.json"
    write(p, dict(read(p), observations_sha256=sha256(path.read_bytes()).hexdigest()))
    failed = cli(tmp_path, "--allow-demo")
    assert failed.returncode and "duplicate key" in failed.stderr
