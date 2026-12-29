"""End-to-end tests for zero-config CLI, format adapters, examples, skill sync, and markdown links."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

from evalskill import adapters
from evalskill import cli


REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"


def test_skills_stay_byte_synced_with_evalskill_sources():
    proc = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "sync_skills.py"), "--check"],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_no_broken_relative_links_in_docs_or_skills():
    broken = []
    for root in (REPO / "skills", REPO / "docs", REPO / "examples"):
        for md in root.rglob("*.md"):
            text = md.read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)#]+)", text):
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                if not (md.parent / target).resolve().exists():
                    broken.append((str(md.relative_to(REPO)), target))
    assert broken == []


def test_example_01_judge_drift_illusion_exposes_fixed_answer_gap(tmp_path):
    out = tmp_path / "ex1"
    rc = cli.main([
        "doctor", "judge", str(EXAMPLES / "01_judge_drift_illusion" / "grades.csv"),
        "--scale", "1,10", "--benchmark", "Arena-Eval-Demo", "--synthetic",
        "-o", str(out), "--json",
    ])
    assert rc == 0
    summary = json.loads((out / "question_summary.json").read_text(encoding="utf-8"))
    metrics = summary["verified_metrics"]
    # Surface ID-matched gap flipped negative, while hash-matched fixed answers remain positive.
    assert metrics["judge.common.after.gap"] < 0
    assert metrics["judge.fixed.after.gap"] > 1.0
    assert (out / "report.html").exists()
    follow = json.loads((out / "follow_up.json").read_text(encoding="utf-8"))
    assert len(follow["records"]["within_target"]) == 7


def test_example_02_unequal_repeats_shows_pass_at_k_vs_pass_power_k_flip(tmp_path):
    out = tmp_path / "ex2"
    rc = cli.main([
        "repeats", str(EXAMPLES / "02_unequal_repeats_pass_k" / "runs.csv"),
        "--benchmark", "Coding-Agent-Demo", "--synthetic",
        "-o", str(out),
    ])
    assert rc == 0
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "At least one of 3" in report and "-27.50" in report
    assert "All of 3" in report and "[+43.33, +51.67]" in report


def test_example_03_budget_cap_detects_robust_reversal(tmp_path):
    out = tmp_path / "ex3"
    rc = cli.main([
        "doctor", "budget", str(EXAMPLES / "03_budget_cap_reversal" / "capped_runs.csv"),
        "--cap", "30", "--benchmark", "SWE-Cap-Demo", "--synthetic",
        "-o", str(out),
    ])
    assert rc == 0
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "leads on timely submission" in report
    assert "Every completion of the missing fields preserves this switch" in report


def test_example_04_budget_only_and_pilot_allocation(tmp_path, capsys):
    assert cli.main([
        "plan", "budget-only", "--design", "nested",
        "--target-tasks", "100", "--target-depth", "4",
        "--budget", "48", "--setup", "0", "--unit", "1", "--json",
    ]) == 0
    bo = json.loads(capsys.readouterr().out)
    assert bo["pilot_needed"] is False
    assert bo["dominant_allocation"]["n"] == 48

    out = tmp_path / "ex4"
    assert cli.main([
        "plan", "allocate", str(EXAMPLES / "04_eval_budget_planning" / "pilot.csv"),
        "--budget", "48", "--setup", "2", "--unit", "1",
        "--target-tasks", "100", "--target-depth", "4",
        "--synthetic", "-o", str(out),
    ]) == 0
    summary = json.loads((out / "question_summary.json").read_text(encoding="utf-8"))
    assert summary["verified_metrics"]["design.selected.n"] == 8
    assert summary["verified_metrics"]["design.selected.k"] == 4


def test_example_05_swebench_and_inspect_adapters_preserve_errors_as_ungraded(tmp_path):
    out = tmp_path / "ex5"
    assert cli.main([
        "repeats",
        str(EXAMPLES / "05_framework_adapters" / "swebench_alpha.json"),
        str(EXAMPLES / "05_framework_adapters" / "swebench_beta.json"),
        "--metrics", "single", "--synthetic", "-o", str(out),
    ]) == 0
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "[50.00%, 70.00%]" in md
    assert "[-10.00, +10.00]" in md

    csv_out = tmp_path / "inspect.csv"
    assert cli.main([
        "convert", str(EXAMPLES / "05_framework_adapters" / "inspect_model_x.json"),
        "-o", str(csv_out),
    ]) == 0
    text = csv_out.read_text(encoding="utf-8")
    assert "q3,1,,ungraded,code_qa" in text


def test_lm_eval_jsonl_adapter_and_demo_command(tmp_path):
    lm_file = tmp_path / "lm_samples.jsonl"
    lm_file.write_text(
        json.dumps({"doc_id": 1, "exact_match": 1, "filtered_resps": ["42"], "task": "gsm8k"}) + "\n"
        + json.dumps({"doc_id": 2, "exact_match": 0, "filtered_resps": ["41"], "task": "gsm8k"}) + "\n",
        encoding="utf-8",
    )
    rows, meta = adapters.load_records([f"MyModel={lm_file}"])
    assert meta["formats"] == ["lm-eval"]
    assert len(rows) == 2 and rows[0]["system"] == "MyModel"
    assert rows[0]["output_sha256"] and len(rows[0]["output_sha256"]) == 64

    demo_out = tmp_path / "demo_run"
    assert cli.main(["demo", "-o", str(demo_out), "--overwrite"]) == 0
    assert (demo_out / "report.html").exists()


def test_standalone_skill_scripts_run_without_evalskill_package(tmp_path):
    # Run quick_doctor.py and quick_plan.py with -I (isolated from site-packages/repo root)
    out_doc = tmp_path / "standalone_doc"
    subprocess.run(
        [sys.executable, "-I", "-B",
         str(REPO / "skills" / "benchmark-doctor" / "scripts" / "quick_doctor.py"),
         "judge", str(EXAMPLES / "01_judge_drift_illusion" / "grades.csv"),
         "--scale", "1,10", "--synthetic", "-o", str(out_doc)],
        cwd=tmp_path, check=True, capture_output=True, text=True,
    )
    assert (out_doc / "report.html").exists()

    out_plan = tmp_path / "standalone_plan"
    subprocess.run(
        [sys.executable, "-I", "-B",
         str(REPO / "skills" / "eval-budget-planner" / "scripts" / "quick_plan.py"),
         "budget-only", "--design", "nested", "--target-tasks", "50", "--target-depth", "3",
         "--budget", "30", "--setup", "0", "--unit", "1"],
        cwd=tmp_path, check=True, capture_output=True, text=True,
    )
