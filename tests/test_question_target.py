"""Check a proposed answer against an independent target and the real executed bundle."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

SKILL = Path(__file__).resolve().parents[1] / "skills" / "benchmark-doctor"
CLI = SKILL / "scripts" / "verify_question_target.py"
ANSWER_CLI = SKILL / "scripts" / "answer_question.py"


def answer(packet, output, request):
    req_path = output.parent / "_run_question.json"
    req_path.write_text(json.dumps(request), encoding="utf-8")
    subprocess.run(
        [sys.executable, "-I", "-B", str(ANSWER_CLI), "--packet", str(packet),
         "--request", str(req_path), "--output", str(output)],
        check=True, capture_output=True, text=True,
    )
REQUEST = dict(condition="group", left="A", right="B", k="common",
               metrics=["single", "any", "all", "first_all"])
TARGET = dict(condition="group", left="A", right="B", k=2, metric="all",
              scope="recorded_attempts", mode="records")


def write(file, value):
    file.write_text(json.dumps(value), encoding="utf-8")
    return str(file)


def create(tmp_path, *, aggregate=False, request=REQUEST):
    packet = tmp_path / "packet"
    packet.mkdir()
    profile = dict(schema_version=1, data_origin="observed", benchmark=dict(name="Study", version="v2"),
                   condition="group", score_scale={"kind": "binary"},
                   repeat_design=dict(order="trial_numeric", stopping="fixed", missing="bounds"))
    if aggregate:
        profile["complete_matched_tasks"] = True
        write(packet / "aggregates.json", dict(tasks=3, systems={
            "A": dict(repeats=3, successes=6), "B": dict(repeats=2, successes=3)}))
    else:
        profile.update(columns={k: k for k in ("system", "item", "score", "trial")},
                       units=dict(system="agent", item="task", score="reward"))
        # All rows at k >= 2 coincide numerically. One task is left-only.
        (packet / "observations.csv").write_text(
            "system,item,score,trial\nA,x,1,0\nA,x,1,1\nA,x,1,2\nB,x,0,0\nB,x,0,1\nB,x,0,2\nA,y,0,0\n",
            encoding="utf-8")
    write(packet / "profile.json", profile)
    write(tmp_path / "question.json", request)
    answer(packet, tmp_path / "bundle", request)


def call(folder, target=TARGET, *extra, succeeds=True):
    cmd = [sys.executable, "-I", "-B", str(CLI), "--packet", str(folder / "packet"),
           "--request", str(folder / "question.json"), "--output", str(folder / "bundle"),
           "--target", write(folder / "target.json", target), *extra]
    run = subprocess.run(cmd, cwd=folder, capture_output=True, text=True)
    if succeeds:
        assert run.returncode == 0, run.stderr
        return json.loads(run.stdout)
    assert run.returncode != 0 and not run.stdout
    assert "Target verification failed" in run.stderr
    return run.stderr


def test_replay_an_answer_and_reject_a_coherent_wrong_row(tmp_path):
    create(tmp_path)
    full = call(tmp_path, TARGET, "--selection", "all_2")
    assert full["coverage"] == {"eligible": 1, "total": 2, "basis": "pair_observed_union"}
    assert full["bounds"]["difference_left_minus_right"] == [1, 1]
    assert full["result_pointer"] == "/results/all_2"
    path = tmp_path / "claim.json"
    assert call(tmp_path, TARGET, "--claim", write(path, full)) == full
    for edit, key in [({"k": 3}, "all_3"), ({"metric": "any"}, "any_2"),
                      ({"metric": "first_all"}, "first_all_2")]:
        other = call(tmp_path, {**TARGET, **edit})
        assert other["artifact_id"] == full["artifact_id"] and other["bounds"] == full["bounds"]
        assert "Selected comparison" in call(tmp_path, TARGET, "--selection", key, succeeds=False)
        assert "Claim differs" in call(tmp_path, TARGET, "--claim", write(path, other), succeeds=False)


def test_claim_denominator_direction_precision_and_result_integrity(tmp_path):
    create(tmp_path)
    full = call(tmp_path)
    for edit in [
        dict(coverage={**full["coverage"], "eligible": True}),
        dict(coverage={**full["coverage"], "eligible": 2}),
        dict(bounds={**full["bounds"], "difference_left_minus_right": [-1, -1]}),
        dict(target={**TARGET, "right": "A", "left": "B"}),
        dict(result_pointer="/results/any_2"), dict(artifact_id="0" * 64), dict(extra="wrong")
    ]:
        path = write(tmp_path / "claim.json", {**full, **edit})
        call(tmp_path, TARGET, "--claim", path, succeeds=False)
    path = tmp_path / "rounded.json"
    path.write_text(json.dumps(full).replace('[1.0, 1.0]', '[1.00000000000000000001, 1.0]'))
    assert "1.000000" in path.read_text()
    call(tmp_path, TARGET, "--claim", str(path), succeeds=False)
    (tmp_path / "bundle" / "report.md").write_text("edited")
    assert "differs" in call(tmp_path, succeeds=False)


def test_not_all_targets_can_be_established(tmp_path):
    create(tmp_path)
    for edit in [dict(left="B", right="A"), dict(k=4), dict(k="common"), dict(k=True),
                 dict(metric="single"), dict(scope="future_attempts"), dict(mode="aggregates"),
                 dict(condition="wrong"), dict(formula="override")]:
        call(tmp_path, {**TARGET, **edit}, succeeds=False)
    assert call(tmp_path, {**TARGET, "metric": "single", "k": 1})["result_pointer"] == "/results/single_1"


def test_aggregates_keep_the_range_and_refuse_unavailable_depth(tmp_path):
    create(tmp_path, aggregate=True, request={**REQUEST, "k": 2})
    target = {**TARGET, "mode": "aggregates"}
    result = call(tmp_path, target)
    assert result["status"] == "bounded" and result["coverage"]["eligible"] == 3
    assert result["bounds"]["right"] == [0, 1 / 3]
    bad = write(tmp_path / "bad.json", {**result, "status": "point"})
    call(tmp_path, target, "--claim", bad, succeeds=False)
    call(tmp_path, {**target, "k": 1}, succeeds=False)
    new = tmp_path / "unsupported"
    new.mkdir()
    create(new, aggregate=True, request={**REQUEST, "metrics": ["all"], "k": 3})
    assert "unavailable" in call(new, {**target, "k": 3}, succeeds=False)
