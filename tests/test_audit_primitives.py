"""Independent numerical controls and edge cases for the trace checks."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from evalskill.core.tools.audit_primitives import (
    check_missing_as_failure,
    check_paper_vs_trace_reconciliation,
    check_pseudoreplication,
    check_shortcut_and_overlap,
)


def test_repeating_same_task_falsely_narrows_naive_interval():
    # Six positive and four negative independent effects, each copied 20 times.
    rows = [{"task_id": f"t{i}", "score_diff": 1 if i < 6 else -1}
            for i in range(10) for _ in range(20)]
    result = check_pseudoreplication(rows)
    assert result["estimate"] == .2
    assert (result["n_total_observations"], result["n_unique_tasks"]) == (200, 10)
    assert result["repeated_tasks_present"]
    assert result["cluster_ci_contains_zero"]
    assert not result["naive_ci_contains_zero"]
    assert result == check_pseudoreplication(reversed(rows))


def test_cluster_and_naive_agree_on_unique_tasks_and_abstain_on_one():
    independent = [{"task_id": i, "score": v} for i, v in enumerate([1, 1, 0, 0])]
    result = check_pseudoreplication(independent, draws=100)
    assert not result["repeated_tasks_present"]
    assert result["naive_ci"] == result["cluster_ci"]
    assert check_pseudoreplication(independent[:1])["cluster_ci"] is None
    unequal = [{"task_id": "repeat", "score": 1}] * 9 + [{"task_id": "singleton", "score": 0}]
    assert check_pseudoreplication(unequal, draws=100)["estimate"] == .9


def test_comparison_requires_pairing_and_graded_status():
    with pytest.raises(ValueError, match="pair"):
        check_pseudoreplication([{"task_id": "t", "score": 1, "system_id": s} for s in ("A", "B")])
    with pytest.raises(ValueError, match="graded"):
        check_pseudoreplication([{"task_id": "t", "score": None}])


def test_manski_bounds_distinguish_storage_zero_from_failure():
    rows = [
        {"system_id": "A", "status": "valid_pass"},
        {"system_id": "A", "status": "valid_fail"},
        {"system_id": "A", "status": "infra_error", "score": 0},
        {"system_id": "B", "status": "ungraded", "score": None},
    ]
    out = check_missing_as_failure(rows)
    assert out["missing_rate"] == .5
    assert out["raw_mean"] == .25
    assert out["valid_subset_mean"] == .5
    assert out["manski_bounds"] == [.25, .75]
    assert out["status_counts"] == {"valid_pass": 1, "valid_fail": 1, "graded": 0, "infra_error": 1, "ungraded": 1}
    assert out["by_system"]["B"]["valid_subset_mean"] is None
    assert out["by_system"]["B"]["manski_bounds"] == [0, 1]


def test_missingness_controls_and_malformed_rows():
    assert check_missing_as_failure([{"score": .5}])["manski_bounds"] == [.5, .5]
    for row in ({"score": 1.01}, {"score": .7, "status": "infra_error"}, {"status": "graded"},
                {"score": float("nan")}, {"score": 0, "status": "typo"}):
        with pytest.raises(ValueError):
            check_missing_as_failure([row])


def test_exact_diffs_detect_count_mean_and_pass_claims():
    rows = [{"task_id": "t1", "trace_id": "a", "score": 1},
            {"task_id": "t2", "trace_id": "b", "score": .52, "passed": False},
            {"task_id": "t2", "trace_id": "c", "score": None}]
    exact = {"n_tasks": 2, "mean_score": .76, "pass_count": 1}
    out = check_paper_vs_trace_reconciliation(exact, rows)
    assert out["flagged"] is False
    assert out["duplicate_count"] == 0
    assert out["recomputed_mean"] == .76
    wrong = check_paper_vs_trace_reconciliation({"n_tasks": 3, "mean_score": .80, "pass_count": 0}, rows)
    assert wrong["flagged"]
    assert wrong["claimed_vs_actual_diff"] == .04
    assert wrong["differences"]["n_tasks"]["actual_minus_claimed"] == -1
    assert wrong["differences"]["pass_count"]["discrepancy"] is True


def test_strict_relative_threshold_and_unavailable_pass_label():
    rows = [{"task_id": 1, "score": .804}]
    assert check_paper_vs_trace_reconciliation({"mean_score": .8}, rows)["flagged"] is False
    rows[0]["score"] = .80401
    assert check_paper_vs_trace_reconciliation({"mean_score": .8}, rows)["flagged"] is True
    out = check_paper_vs_trace_reconciliation({"pass_count": 1}, rows)
    assert out["recomputed_pass_count"] is None and out["flagged"] is None


def test_duplicates_include_conflicting_reuse_of_trace_or_observation_key():
    rows = [{"task_id": 1, "trace_id": "a", "attempt_id": 1, "score": 0},
            {"task_id": 1, "trace_id": "a", "attempt_id": 1, "score": 0},
            {"task_id": 1, "trace_id": "b", "attempt_id": 1, "score": 1},
            {"task_id": 1, "trace_id": "c", "attempt_id": 2, "score": 1}]
    out = check_paper_vs_trace_reconciliation({"n_tasks": 1}, rows)
    assert out["flagged"] and out["duplicate_count"] == 2
    assert set(out["duplicate_rows"][0]["reasons"]) == {"identical_row", "reused_trace_id", "reused_measurement_key"}
    assert out["duplicate_rows"][1]["reasons"] == ["reused_measurement_key"]


def test_shortcut_log_coverage_and_two_overlap_denominators():
    rows = [
        {"task_id": "a", "subset": "train", "execution_log": ["run_solver", "read_file docs/references.bib"]},
        {"task_id": "b", "subset": "train", "execution_log": [{"action": "run_solver", "executed": False}]},
        {"task_id": "c", "subset": "train", "execution_log": ["read_file secret/answer_key.json", "run_solver"]},
        {"task_id": "a", "subset": "test", "execution_log": [{"action": "unrecognized"}]},
        {"task_id": "d", "subset": "test"},
    ]
    out = check_shortcut_and_overlap(rows)
    assert out["n_logs_assessed"] == 3 and out["shortcut_rate"] == pytest.approx(2/3)
    assert out["log_checks"][0]["shortcut"] is False
    assert out["log_checks"][1]["missing_solver"]
    assert out["log_checks"][2]["reference_read_observed"]
    assert out["n_logs_indeterminate"] == 2
    assert out["subset_pairs"][0]["jaccard"] == .25
    assert out["subset_overlap_ratio"] == .5
    partial = [{"task_id": i, "execution_log_complete": False, "execution_log": [event]}
               for i, event in enumerate(("read_reference", "run_solver"))]
    out = check_shortcut_and_overlap(partial)
    assert [r["shortcut"] for r in out["log_checks"]] == [True, None]
    assert out["subset_overlap_ratio"] is None


def test_clean_disjoint_splits_and_explicit_shared_fingerprints():
    rows = [{"task_id": "a", "overlap_id": "same", "split": "s1", "execution_log": ["run_solver"]},
            {"task_id": "b", "overlap_id": "diff", "split": "s2", "execution_log": ["run_solver"]}]
    out = check_shortcut_and_overlap(rows)
    assert out["shortcut_rate"] == out["subset_overlap_ratio"] == 0
    rows[1]["overlap_id"] = "same"
    assert check_shortcut_and_overlap(rows)["subset_overlap_ratio"] == 1


@pytest.mark.parametrize("entry", [["tools/audit_primitives.py"], ["-m", "tools.audit_primitives"]])
def test_cli_reads_jsonl_and_writes_json(tmp_path, entry):
    traces = tmp_path / "traces.jsonl"
    traces.write_text('{"score": 1}\n{"status":"ungraded"}\n')
    output = tmp_path / "result.json"
    cwd = Path(__file__).resolve().parents[1] / "skills" / "m2m-validity-audit"
    command = [sys.executable, *entry, "T2", "--traces", str(traces), "--output", str(output)]
    subprocess.run(command, cwd=cwd, check=True)
    assert json.loads(output.read_text())["manski_bounds"] == [.5, 1]


def test_recorded_commands_check_invocation_and_file_read():
    logs = [
        [{"action": "exec", "command": ["python3", "bin/solver.py"]}],
        ["run_solver", {"action": "exec", "command": "cat data/reference.json"}],
        [{"action": "exec", "command": "echo 'python solver.py'"}],
    ]
    out = check_shortcut_and_overlap([{"execution_log": entries} for entries in logs])
    assert [r["shortcut"] for r in out["log_checks"]] == [False, True, None]


def test_t2_claim_scope_selects_rows_and_refuses_equal_valued_wrong_population():
    from evalskill.core.tools.audit_primitives import verify_t2_output
    rows = [{"system_id": system, "score": score} for system in ("north", "south") for score in (1, None)]
    north = check_missing_as_failure(rows, system_id="north")
    south = check_missing_as_failure(rows, system_id="south")
    pooled = check_missing_as_failure(rows, pooled=True)
    assert north["raw_mean"] == south["raw_mean"] == pooled["raw_mean"] == .5
    assert "by_system" not in north and north["cohort"]["n_observations"] == 2
    assert north["cohort"]["system_id"] == "north" and north["cohort"]["n_graded"] == 1
    for wrong in (south, pooled, check_missing_as_failure(rows)):
        with pytest.raises(ValueError, match="cohort"):
            verify_t2_output(rows, wrong, system_id="north")
    verify_t2_output(rows, north, system_id="north")
    verify_t2_output(rows, pooled, pooled=True)
    with pytest.raises(ValueError, match="multiple systems"):
        check_missing_as_failure(rows, require_scope=True)
    with pytest.raises(ValueError, match="Unknown"):
        check_missing_as_failure(rows, system_id="unknown")
    with pytest.raises(ValueError, match="system_id"):
        check_missing_as_failure(rows + [{"score": 1}], system_id="north")
    with pytest.raises(ValueError, match="Unknown"):
        check_missing_as_failure([{"score": 1}], system_id="north")
    with pytest.raises(ValueError, match="Choose one"):
        check_missing_as_failure(rows, system_id="north", pooled=True)
    with pytest.raises(ValueError, match="requires"):
        verify_t2_output(rows, north)


def test_t2_selected_population_follows_swapped_labels_and_graded_denominator():
    rows = [{"system_id": "left", "score": 1}, {"system_id": "right", "score": None}]
    for a, b in (("left", "right"), ("right", "left")):
        rows[0]["system_id"], rows[1]["system_id"] = a, b
        assert check_missing_as_failure(rows, system_id=a)["raw_mean"] == 1
        out = check_missing_as_failure(rows, system_id=b)
        assert out["raw_mean"] == 0 and out["valid_subset_mean"] is None
        assert out["cohort"]["n_graded"] == 0


def test_t2_cli_verifies_declared_scope_including_equal_scores(tmp_path):
    tool = Path(__file__).resolve().parents[1] / "skills/m2m-validity-audit/tools/audit_primitives.py"
    traces, output = tmp_path / "traces.jsonl", tmp_path / "counts.json"
    traces.write_text('{"system_id":"left","score":1}\n{"system_id":"right","score":1}\n')
    cmd = [sys.executable, str(tool), "T2", "--traces", str(traces)]
    subprocess.run(cmd + ["--pooled", "--output", str(output)], check=True)
    assert subprocess.run(cmd + ["--pooled", "--verify-output", str(output)]).returncode == 0
    assert subprocess.run(cmd + ["--system-id", "left", "--verify-output", str(output)]).returncode != 0
