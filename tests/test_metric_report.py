import json
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPTS = Path(__file__).resolve().parents[1] / "evalskill" / "core" / "scripts"


def test_report_requires_actual_executed_values_and_detects_prose_changes(tmp_path):
    capture = [sys.executable, str(SCRIPTS / "metric_artifacts.py"), "--benchmark-id", "demo",
               "--output-dir", str(tmp_path / "metric_artifacts"), "--", sys.executable, "-c",
               """print('{"count":3188,"fraction":0.75005}')"""]
    artifact = subprocess.check_output(capture, text=True).strip()
    summary = tmp_path / "audit_summary.json"
    template = tmp_path / "template.md"
    report = tmp_path / "report.md"
    judgment = dict(verdict="caution", decisive_evidence="Fixed items.", falsification="Repeat independently.")
    axes = ("content", "criterion", "construct", "external", "consequential")
    record = {"benchmark_id": "demo", "claims": [{"statement": "Fixed set", "owner": "analyst",
              "dimensions": {key: judgment for key in axes}}], "detected_traps": [],
              "verified_metrics": {"count": 3188, "fraction": .75005},
              "metric_sources": {k: {"artifact_id": artifact, "metric_key": "/" + k} for k in ("count", "fraction")}}
    summary.write_text(json.dumps(record), encoding="utf-8")
    template.write_text("Author reports 8 in 2024. Measured {{metric:count}}, {{percent:fraction}}.\n")
    command = [sys.executable, str(SCRIPTS / "render_metric_report.py"), str(summary), str(template), str(report)]
    subprocess.run(command, check=True)
    original = "Author reports 8 in 2024. Measured 3188, 75.01%.\n"
    assert report.read_text() == original
    assert "2/2" in subprocess.check_output(command + ["--verify"], text=True)
    report.write_text(original.replace("3188", "3138"))
    failed = subprocess.run(command + ["--verify"], capture_output=True, text=True)
    assert failed.returncode and "differs" in failed.stderr
    record["verified_metrics"]["count"] = 3138
    summary.write_text(json.dumps(record))
    assert subprocess.run(command, capture_output=True).returncode != 0
    assert report.read_text() == original.replace("3188", "3138")


@pytest.mark.parametrize("template", ["No recomputed numbers.", "{{metric:missing}}", "{{percent:rate"])
def test_no_false_success_on_unresolved_or_missing_slots(template):
    import importlib.util
    spec = importlib.util.spec_from_file_location("render_metric_report", SCRIPTS / "render_metric_report.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with pytest.raises(ValueError):
        module.render(template, {"rate": 1})
