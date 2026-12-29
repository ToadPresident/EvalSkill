#!/usr/bin/env python3
"""Check real Skills CLI installation for all 3 EvalSkill packages across 6 hosts."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILLS = ("benchmark-doctor", "eval-budget-planner", "m2m-validity-audit")
CLI_VERSION = "1.7.2"
ROOTS = {
    "codex": ".agents/skills", "claude-code": ".claude/skills",
    "cursor": ".agents/skills", "gemini-cli": ".agents/skills",
    "github-copilot": ".agents/skills", "opencode": ".agents/skills",
}


def manifest(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
        and "__pycache__" not in p.parts
        and p.suffix != ".pyc"
        and p.name != ".DS_Store"
    }


def check_benchmark_doctor(installed: Path, temp: Path) -> None:
    """Exercise zero-config quick_doctor.py plus strict target/future replay from outside the skill."""
    with tempfile.TemporaryDirectory(dir=temp) as workspace:
        ws = Path(workspace)
        # 1. Zero-config judge check on plain CSV with raw answer text (auto-hashed)
        grades = ws / "grades.csv"
        grades.write_text(
            "system,item,judge,score,output\n"
            "A,t1,J1,8,ans-a1\nA,t1,J2,8,ans-a1\nB,t1,J1,6,ans-b1\nB,t1,J2,6,ans-b1\n"
            "A,t2,J1,9,ans-a2\nA,t2,J2,,ans-a2\nB,t2,J1,6,ans-b2\nB,t2,J2,9,ans-b2-changed\n",
            encoding="utf-8",
        )
        out_judge = ws / "judge_out"
        subprocess.run(
            [sys.executable, "-I", "-B", str(installed / "scripts" / "quick_doctor.py"),
             "judge", str(grades), "--scale", "1,10", "--synthetic", "-o", str(out_judge)],
            cwd=ws, check=True, capture_output=True, timeout=30,
        )
        follow = json.loads((out_judge / "follow_up.json").read_text(encoding="utf-8"))
        if not follow["records"]["within_target"]:
            raise ValueError("Installed benchmark-doctor missed ungraded/changed follow-up items")

        out_xray = ws / "xray_out"
        subprocess.run(
            [sys.executable, "-I", "-B", str(installed / "scripts" / "quick_doctor.py"),
             "check", str(grades), "--scale", "1,10", "--no-color", "-o", str(out_xray)],
            cwd=ws, check=True, capture_output=True, timeout=30,
        )
        if "<svg" not in (out_xray / "xray_report.html").read_text(encoding="utf-8"):
            raise ValueError("Installed benchmark-doctor check did not render inline SVG X-Ray report")

        # 2. Strict unequal-depth comparison + target replay + tamper detection
        packet = ws / "packet"
        packet.mkdir()
        profile = {
            "schema_version": 1, "benchmark": {"name": "Demo", "version": "v1"},
            "condition": "test", "data_origin": "synthetic",
            "columns": {key: key for key in ("system", "item", "trial", "score")},
            "units": {"system": "agent", "item": "test", "score": "binary"},
            "score_scale": {"kind": "binary"},
            "repeat_design": {"order": "trial_numeric", "stopping": "fixed", "missing": "bounds"},
        }
        (packet / "profile.json").write_text(json.dumps(profile), encoding="utf-8")
        (packet / "observations.csv").write_text(
            "system,item,trial,score\nA,X,0,1\nA,X,1,1\nB,X,0,1\nB,X,1,1\nB,X,2,0\n", encoding="utf-8",
        )
        request = {"condition": "test", "left": "A", "right": "B", "metrics": ["all", "first_all"], "k": 2}
        question = packet / "q.json"
        question.write_text(json.dumps(request), encoding="utf-8")
        output = packet / "results"
        cmd = [sys.executable, "-I", "-B", str(installed / "scripts" / "answer_question.py"),
               "--packet", str(packet), "--request", str(question), "--output", str(output), "--allow-demo"]
        for flags in ([], ["--verify"]):
            proc = subprocess.run(cmd + flags, cwd=packet, capture_output=True, timeout=30)
            if proc.returncode:
                raise ValueError(proc.stderr.decode("utf-8", "replace")[:500])
        metrics = json.loads((output / "question_summary.json").read_text(encoding="utf-8"))["verified_metrics"]
        if metrics["all_2.right_value"] != 1 / 3 or metrics["first_all_2.right_value"] != 1:
            raise ValueError("Installed comparison does not distinguish subset from prefix")

        target = packet / "target.json"
        target.write_text(json.dumps(dict(
            scope="recorded_attempts", mode="records", condition="test",
            left="A", right="B", metric="all", k=2,
        )), encoding="utf-8")
        verifier = [sys.executable, "-I", "-B", str(installed / "scripts" / "verify_question_target.py"),
                    "--packet", str(packet), "--request", str(question), "--output", str(output),
                    "--allow-demo", "--target", str(target), "--selection"]
        for key, valid in (("all_2", True), ("first_all_2", False)):
            trial = subprocess.run(verifier + [key], cwd=packet, capture_output=True, timeout=30)
            if (trial.returncode == 0) != valid:
                raise ValueError(f"Installed target verification disagrees for {key}")

        future = dict(scope="future_attempts", condition="test", left="A", right="B",
                      event="any", k=2, model="beta_1_1", attempts=dict(left=2, right=3))
        target.write_text(json.dumps(future), encoding="utf-8")
        fcmd = [sys.executable, "-I", "-B", str(installed / "scripts" / "verify_future_target.py"),
                "--packet", str(packet), "--target", str(target), "--allow-demo", "--selection"]
        result = subprocess.run(fcmd + ["future_any_2"], cwd=packet, capture_output=True, timeout=30, check=True)
        if json.loads(result.stdout)["exact"]["difference_left_minus_right"] != "1/10":
            raise ValueError("Installed conditional prediction does not integrate future attempts")

        (output / "report.md").write_text("changed", encoding="utf-8")
        rejected = subprocess.run(cmd + ["--verify"], cwd=packet, capture_output=True, timeout=30)
        if rejected.returncode == 0 or b"report.md differs" not in rejected.stderr:
            raise ValueError("Installed comparison did not detect an edited report")


def check_budget_planner(installed: Path, temp: Path) -> None:
    """Exercise budget-only, zero-config pilot allocation, and judge rotation."""
    with tempfile.TemporaryDirectory(dir=temp) as workspace:
        ws = Path(workspace)
        bo = subprocess.run(
            [sys.executable, "-I", "-B", str(installed / "scripts" / "quick_plan.py"),
             "budget-only", "--design", "nested", "--target-tasks", "60", "--target-depth", "3",
             "--budget", "24", "--setup", "0", "--unit", "1", "--json"],
            cwd=ws, check=True, capture_output=True, text=True, timeout=30,
        )
        bo_data = json.loads(bo.stdout)
        if bo_data["pilot_needed"] or bo_data["dominant_allocation"]["n"] != 24:
            raise ValueError("Installed budget-only dominance check failed")

        pilot = ws / "pilot.csv"
        pilot.write_text(
            "system,item,repeat,score\n" + "".join(
                f"{s},{i},{r},{int(i == s)}\n"
                for s in "AB" for i in "AB" for r in "12"
            ),
            encoding="utf-8",
        )
        out = ws / "plan_out"
        subprocess.run(
            [sys.executable, "-I", "-B", str(installed / "scripts" / "quick_plan.py"),
             "allocate", str(pilot), "--budget", "24", "--setup", "0", "--unit", "1",
             "--target-tasks", "30", "--target-depth", "3", "--synthetic", "-o", str(out)],
            cwd=ws, check=True, capture_output=True, timeout=30,
        )
        values = json.loads((out / "question_summary.json").read_text(encoding="utf-8"))["verified_metrics"]
        if (values["design.selected.n"], values["design.selected.k"], values["design.cost_with_pilot"]) != (24, 1, 28):
            raise ValueError("Installed planner miscounted tasks or pilot costs")

        panel = ws / "panel.csv"
        panel.write_text(
            "system,item,repeat,score\n" + "".join(
                f"{s},{i},{j},{int(s == 'A' and j == 'x')}\n"
                for s in "AB" for i in "12" for j in "xy"
            ),
            encoding="utf-8",
        )
        rotate = subprocess.check_output(
            [sys.executable, "-I", "-B", str(installed / "scripts" / "judge_rotation.py"),
             "--panel", str(panel), "--left", "A", "--right", "B", "--fixed-answers",
             "--pilot", "1", "--pilot-depth", "1", "--depths", "1"],
            cwd=ws, timeout=30,
        )
        rot_data = json.loads(rotate)
        if rot_data["rotation"]["mse"] != 0 or rot_data["prefix"]["mse"] != 0.25:
            raise ValueError("Installed judge_rotation check failed")


def check_m2m_audit(installed: Path, temp: Path) -> None:
    """Exercise trace primitive T2 and CLI help checks inside m2m-validity-audit."""
    with tempfile.TemporaryDirectory(dir=temp) as workspace:
        ws = Path(workspace)
        traces = ws / "traces.jsonl"
        traces.write_text('{"system_id":"A","score":1}\n{"system_id":"A","status":"ungraded"}\n', encoding="utf-8")
        out = ws / "t2.json"
        subprocess.run(
            [sys.executable, "-I", "-B", str(installed / "tools" / "audit_primitives.py"),
             "T2", "--traces", str(traces), "--system-id", "A", "--output", str(out)],
            cwd=ws, check=True, capture_output=True, timeout=30,
        )
        if json.loads(out.read_text(encoding="utf-8"))["manski_bounds"] != [0.5, 1.0]:
            raise ValueError("Installed m2m-validity-audit T2 check returned unexpected bounds")
        for helper in (
            "scripts/measurement_tools.py", "scripts/verify_evidence.py",
            "scripts/validate_audit_summary.py", "scripts/metric_artifacts.py",
            "scripts/render_metric_report.py", "tools/irt_diagnostics.py",
            "tools/g_theory.py", "tools/transfer_report.py",
        ):
            subprocess.run([sys.executable, str(installed / helper), "--help"],
                           cwd=ws, check=True, capture_output=True, timeout=20)


def main() -> int:
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(repo), help="Local repository or pinned GitHub URL")
    parser.add_argument("--output", help="Optional JSON result file outside the disposable project")
    args = parser.parse_args()
    npx = shutil.which("npx")
    if not npx:
        parser.error("This installation check needs Node.js with npx and Git; manual copy or pip install does not")

    expected = {name: manifest(repo / "skills" / name) for name in SKILLS}
    result = {
        "status": "failed",
        "skills": list(SKILLS),
        "skills_cli": CLI_VERSION,
        "targets": list(ROOTS),
    }
    try:
        with tempfile.TemporaryDirectory(prefix="evalskill-install-") as temporary:
            project = Path(temporary)
            command = [
                npx, "--yes", f"skills@{CLI_VERSION}", "add", args.source,
                "--skill", *SKILLS, "--agent", *ROOTS, "--copy", "--yes",
            ]
            env = {**os.environ, "DO_NOT_TRACK": "1"}
            install = subprocess.run(
                command, cwd=project, env=env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=180,
            )
            if install.returncode:
                raise ValueError(f"Skills CLI failed ({install.returncode}): {install.stdout}\n{install.stderr}")
            checks = []
            for skill_name in SKILLS:
                for agent, relative in ROOTS.items():
                    installed = project / relative / skill_name
                    actual = manifest(installed)
                    if actual != expected[skill_name]:
                        raise ValueError(f"{agent}/{skill_name}: installed file manifest differs from source")
                    checks.append({
                        "skill": skill_name, "agent": agent,
                        "project_path": f"{relative}/{skill_name}",
                        "files": len(actual), "sha256_match": True,
                    })
            for relative in sorted(set(ROOTS.values())):
                check_benchmark_doctor(project / relative / "benchmark-doctor", project)
                check_budget_planner(project / relative / "eval-budget-planner", project)
                check_m2m_audit(project / relative / "m2m-validity-audit", project)
            result.update(status="passed", checks=checks, all_three_skills_verified=True)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)

    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
