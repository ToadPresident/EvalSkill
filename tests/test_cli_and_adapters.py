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
    assert (demo_out / "xray_report.html").exists()
    assert "<svg" in (demo_out / "xray_report.html").read_text(encoding="utf-8")


def test_evalskill_check_linter_rules_ci_gate_and_swebench_results(tmp_path):
    # 1. Judge-drift check + --fail-on critical returns exit code 2
    out_judge = tmp_path / "xray_judge"
    rc = cli.main([
        "check", str(EXAMPLES / "01_judge_drift_illusion" / "grades.csv"),
        "--scale", "1,10", "--fail-on", "critical", "--no-color", "-o", str(out_judge),
    ])
    assert rc == 2
    summary = json.loads((out_judge / "xray_summary.json").read_text(encoding="utf-8"))
    rules = {f["rule_id"] for f in summary["findings"]}
    assert {"E001", "E002"} <= rules
    assert "<svg" in (out_judge / "xray_report.html").read_text(encoding="utf-8")

    # 2. Unequal repeats check catches W001 + W002 + renders pass@k vs pass^k SVG
    out_rep = tmp_path / "xray_rep"
    rc_rep = cli.main([
        "check", str(EXAMPLES / "02_unequal_repeats_pass_k" / "runs.csv"),
        "--no-color", "-o", str(out_rep),
    ])
    assert rc_rep == 0
    rep_sum = json.loads((out_rep / "xray_summary.json").read_text(encoding="utf-8"))
    rep_rules = {f["rule_id"] for f in rep_sum["findings"]}
    assert {"W001", "W002"} <= rep_rules
    assert "pass@k vs pass^k" in (out_rep / "xray_report.html").read_text(encoding="utf-8")

    # 3. Official SWE-bench/experiments results.json format ({resolved, no_logs, no_generation})
    swe_a = tmp_path / "model_a.json"
    swe_b = tmp_path / "model_b.json"
    swe_a.write_text(json.dumps({
        "resolved": [f"t{i}" for i in range(44)],
        "no_logs": [f"m{i}" for i in range(10)],
        "no_generation": ["ng1"],
    }), encoding="utf-8")
    swe_b.write_text(json.dumps({
        "resolved": [f"t{i}" for i in range(48)],
        "no_logs": [],
        "no_generation": [],
    }), encoding="utf-8")
    out_swe = tmp_path / "xray_swe"
    rc_swe = cli.main([
        "check", f"ModelA={swe_a}", f"ModelB={swe_b}",
        "--total-tasks", "100", "--fail-on", "critical", "--no-color", "-o", str(out_swe),
    ])
    assert rc_swe == 2
    swe_sum = json.loads((out_swe / "xray_summary.json").read_text(encoding="utf-8"))
    assert any(f["rule_id"] == "E001" for f in swe_sum["findings"])
    assert len(swe_sum["follow_up_ids"]) == 10

    # 4. Score-field disagreement (W006) + ceiling saturation (W004)
    tbl = tmp_path / "conflict.csv"
    lines = ["config_label,capsule_id,rep_idx,successful,harness_successful,split"]
    for i in range(10):
        for r in range(3):
            lines.append(f"M1,c{i},{r},True,True,main")
            lines.append(f"M2,c{i},{r},{'True' if i < 9 else 'False'},{'False' if i == 0 and r == 0 else ('True' if i < 9 else 'False')},main")
            lines.append(f"M3,c{i},{r},True,True,main")
    tbl.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out_w = tmp_path / "xray_w"
    assert cli.main(["check", str(tbl), "--left", "M1", "--right", "M2", "--no-color", "-o", str(out_w)]) == 0
    w_rules = {f["rule_id"] for f in json.loads((out_w / "xray_summary.json").read_text(encoding="utf-8"))["findings"]}
    assert {"W004", "W006"} <= w_rules


def test_promptfoo_json_inspect_eval_zip_pr_comment_and_action_yaml(tmp_path):
    import zipfile
    import yaml

    # 1. Promptfoo nested results.results[] JSON with an errored cell preserved as ungraded
    pf = tmp_path / "promptfoo_out.json"
    pf.write_text(json.dumps({
        "config": {"description": "support_qa"},
        "results": {
            "results": [
                {"provider": {"id": "openai:gpt-5"}, "testIdx": 0, "success": True, "response": {"output": "A0"}},
                {"provider": {"id": "openai:gpt-5"}, "testIdx": 1, "error": "rate_limit", "response": {"output": ""}},
                {"provider": {"id": "anthropic:claude"}, "testIdx": 0, "success": True, "response": {"output": "B0"}},
                {"provider": {"id": "anthropic:claude"}, "testIdx": 1, "success": True, "response": {"output": "B1"}},
            ]
        },
    }), encoding="utf-8")
    out_pf = tmp_path / "xray_pf"
    rc = cli.main(["check", str(pf), "--fail-on", "critical", "--no-color", "-o", str(out_pf)])
    assert rc == 2  # E001 triggered because 1 errored cell makes 50% vs 100% actually [50%, 100%] vs 100%
    pr_md = (out_pf / "pr_comment.md").read_text(encoding="utf-8")
    assert "<!-- evalskill-xray -->" in pr_md and "E001" in pr_md

    # 2. Native Inspect AI .eval ZIP archive
    eval_zip = tmp_path / "run.eval"
    with zipfile.ZipFile(eval_zip, "w") as zf:
        zf.writestr("header.json", json.dumps({"eval": {"model": "Model-Z", "task": "math_check"}}))
        zf.writestr("samples/1_epoch_1.json", json.dumps({
            "id": "p1", "epoch": 1, "scores": {"acc": {"value": "C"}}, "output": {"completion": "42"},
        }))
        zf.writestr("samples/2_epoch_1.json", json.dumps({
            "id": "p2", "epoch": 1, "scores": {}, "error": "timeout", "output": {"completion": ""},
        }))
    rows, meta = adapters.load_records([eval_zip])
    assert meta["formats"] == ["inspect-eval"]
    assert len(rows) == 2 and rows[0]["score"] == 1 and rows[1]["score"] is None and rows[1]["status"] == "ungraded"

    # 3. Validate composite action.yml syntax and required sections
    action = yaml.safe_load((REPO / "action.yml").read_text(encoding="utf-8"))
    assert action["runs"]["using"] == "composite"
    assert "inputs" in action["inputs"] and "fail-on" in action["inputs"]
    assert (REPO / "site" / "index.html").exists()


def test_standalone_skill_scripts_run_without_evalskill_package(tmp_path):
    # Run quick_doctor.py check + judge and quick_plan.py with -I (isolated from site-packages/repo root)
    out_chk = tmp_path / "standalone_check"
    subprocess.run(
        [sys.executable, "-I", "-B",
         str(REPO / "skills" / "benchmark-doctor" / "scripts" / "quick_doctor.py"),
         "check", str(EXAMPLES / "01_judge_drift_illusion" / "grades.csv"),
         "--scale", "1,10", "--no-color", "-o", str(out_chk)],
        cwd=tmp_path, check=True, capture_output=True, text=True,
    )
    assert (out_chk / "xray_report.html").exists()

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
