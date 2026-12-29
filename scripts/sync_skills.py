#!/usr/bin/env python3
"""Synchronize shared deterministic modules from evalskill/ into self-contained skills/.

Each skill under skills/ must work completely standalone when installed via
`npx skills add ToadPresident/EvalSkill --skill <name>`. This script copies the
exact required modules from evalskill/ into each skill and verifies byte identity
under --check.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import shutil
import sys


REPO = Path(__file__).resolve().parents[1]
EVALSKILL = REPO / "evalskill"
CORE_SCRIPTS = EVALSKILL / "core" / "scripts"
CORE_TOOLS = EVALSKILL / "core" / "tools"
CORE_SCHEMA = EVALSKILL / "core" / "schema"

# Map skill_name -> list of (source_path, dest_relative_path)
SKILL_MANIFESTS: dict[str, list[tuple[Path, str]]] = {
    "benchmark-doctor": [
        (EVALSKILL / "adapters.py", "scripts/adapters.py"),
        (EVALSKILL / "linter.py", "scripts/linter.py"),
        (EVALSKILL / "xray_visual.py", "scripts/xray_visual.py"),
        (EVALSKILL / "quick.py", "scripts/quick.py"),
        (CORE_SCRIPTS / "quick_doctor.py", "scripts/quick_doctor.py"),
        (CORE_SCRIPTS / "benchmark_doctor.py", "scripts/benchmark_doctor.py"),
        (CORE_SCRIPTS / "design_study.py", "scripts/design_study.py"),
        (CORE_SCRIPTS / "doctor_judge.py", "scripts/doctor_judge.py"),
        (CORE_SCRIPTS / "doctor_version.py", "scripts/doctor_version.py"),
        (CORE_SCRIPTS / "doctor_budget.py", "scripts/doctor_budget.py"),
        (CORE_SCRIPTS / "doctor_report.py", "scripts/doctor_report.py"),
        (CORE_SCRIPTS / "matched_records.py", "scripts/matched_records.py"),
        (CORE_SCRIPTS / "answer_question.py", "scripts/answer_question.py"),
        (CORE_SCRIPTS / "repeat_analysis.py", "scripts/repeat_analysis.py"),
        (CORE_SCRIPTS / "disclosure.py", "scripts/disclosure.py"),
        (CORE_SCRIPTS / "question_report.py", "scripts/question_report.py"),
        (CORE_SCRIPTS / "verify_question_target.py", "scripts/verify_question_target.py"),
        (CORE_SCRIPTS / "verify_future_target.py", "scripts/verify_future_target.py"),
        (CORE_SCRIPTS / "measurement_tools.py", "scripts/measurement_tools.py"),
        (CORE_SCRIPTS / "metric_artifacts.py", "scripts/metric_artifacts.py"),
        (CORE_SCRIPTS / "validate_audit_summary.py", "scripts/validate_audit_summary.py"),
        (CORE_SCHEMA / "question.schema.json", "schema/question.schema.json"),
    ],
    "eval-budget-planner": [
        (EVALSKILL / "adapters.py", "scripts/adapters.py"),
        (EVALSKILL / "quick.py", "scripts/quick.py"),
        (CORE_SCRIPTS / "quick_plan.py", "scripts/quick_plan.py"),
        (CORE_SCRIPTS / "plan_measurement.py", "scripts/plan_measurement.py"),
        (CORE_SCRIPTS / "design_study.py", "scripts/design_study.py"),
        (CORE_SCRIPTS / "design_report.py", "scripts/design_report.py"),
        (CORE_SCRIPTS / "judge_rotation.py", "scripts/judge_rotation.py"),
        (CORE_SCRIPTS / "answer_question.py", "scripts/answer_question.py"),
        (CORE_SCRIPTS / "repeat_analysis.py", "scripts/repeat_analysis.py"),
        (CORE_SCRIPTS / "disclosure.py", "scripts/disclosure.py"),
        (CORE_SCRIPTS / "question_report.py", "scripts/question_report.py"),
        (CORE_SCRIPTS / "measurement_tools.py", "scripts/measurement_tools.py"),
        (CORE_SCRIPTS / "metric_artifacts.py", "scripts/metric_artifacts.py"),
        (CORE_SCRIPTS / "validate_audit_summary.py", "scripts/validate_audit_summary.py"),
        (CORE_SCHEMA / "question.schema.json", "schema/question.schema.json"),
    ],
    "m2m-validity-audit": [
        (CORE_SCRIPTS / "measurement_tools.py", "scripts/measurement_tools.py"),
        (CORE_SCRIPTS / "verify_evidence.py", "scripts/verify_evidence.py"),
        (CORE_SCRIPTS / "validate_audit_summary.py", "scripts/validate_audit_summary.py"),
        (CORE_SCRIPTS / "metric_artifacts.py", "scripts/metric_artifacts.py"),
        (CORE_SCRIPTS / "render_metric_report.py", "scripts/render_metric_report.py"),
        (CORE_TOOLS / "__init__.py", "tools/__init__.py"),
        (CORE_TOOLS / "_rubric_components.py", "tools/_rubric_components.py"),
        (CORE_TOOLS / "audit_primitives.py", "tools/audit_primitives.py"),
        (CORE_TOOLS / "g_theory.py", "tools/g_theory.py"),
        (CORE_TOOLS / "irt_diagnostics.py", "tools/irt_diagnostics.py"),
        (CORE_TOOLS / "protocol_context.py", "tools/protocol_context.py"),
        (CORE_TOOLS / "transfer_report.py", "tools/transfer_report.py"),
        (CORE_SCHEMA / "audit_summary.schema.json", "schema/audit_summary.schema.json"),
    ],
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sync(*, check: bool = False) -> list[str]:
    mismatches: list[str] = []
    for skill_name, pairs in SKILL_MANIFESTS.items():
        skill_root = REPO / "skills" / skill_name
        for src, rel in pairs:
            if not src.exists():
                raise FileNotFoundError(f"Missing canonical source: {src}")
            dst = skill_root / rel
            if check:
                if not dst.exists() or sha256(src) != sha256(dst):
                    mismatches.append(f"{skill_name}/{rel}")
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
    return mismatches


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Exit nonzero if any skill copy differs from evalskill/")
    args = parser.parse_args(argv)
    mismatches = sync(check=args.check)
    if args.check:
        if mismatches:
            print("Out-of-sync skill files:\n  " + "\n  ".join(mismatches), file=sys.stderr)
            return 1
        print("All 3 skills are byte-identical to evalskill/ sources.")
        return 0
    print("Synced all 3 skills from evalskill/ sources.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
