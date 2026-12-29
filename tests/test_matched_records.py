"""Known-answer tests for final outcome costs and fixed-answer grader flags."""
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys

import pytest

from evalskill.core.scripts import matched_records as mr

COST = (b"system,item,repeat,score,cost_usd,unresolved\n"
        b"A,1,1,0.4,1.00000000000000000001,0\nA,2,1,0,0,1\n"
        b"B,1,1,1,1.00,0\nB,2,1,.5,.3,0\n")
FLAGS = (b"system,item,repeat,score\nB,j,1,1\nA,k,1,0\nA,j,1,1\nB,k,1,1\n")


def totals(n, a, b):
    return json.dumps(dict(tasks=n, systems=dict(A=dict(repeats=1, successes=a),
                                                  B=dict(repeats=1, successes=b)))).encode()


def test_decimal_cutoff_and_zero_unresolved_stays_in_denominator():
    result = mr.evaluate(COST, "cost", cap_usd="1")
    assert result["input_sha256"] == sha256(COST).hexdigest()
    assert result["tasks"] == 2
    a, b = result["systems"].values()
    assert a["mean_score"] == .2 and a["mean_score_within_cap"] == 0
    assert a["unresolved"] == 1 and a["within_cap"] == 1
    assert b["mean_recorded_cost_usd"] == .65 and b["mean_score_within_cap"] == .75
    assert b["rerun_with_cap"] is a["rerun_with_cap"] is None
    assert mr.evaluate(COST, "cost", cap_usd=".30")["systems"]["B"]["mean_score_within_cap"] == .25
    assert mr.evaluate(COST, "cost", cap_usd="0")["systems"]["A"]["within_cap"] == 1


def test_grader_alignment_and_scope():
    r = mr.evaluate(FLAGS, "flags", same_answers=True)
    assert r["observed"] == dict(left_only=0, right_only=1, both_correct=1, neither_correct=0, changed=1)
    assert r["changed_rate"] == .5 == r["accuracy_right_minus_left"]
    assert "Strict preference reversal is unidentified" in r["interpretation"]
    domain = b"".join(b"reward," + row for row in FLAGS.splitlines(keepends=True))
    r2 = mr.evaluate(domain.replace(b"reward,", b"domain,", 1), "flags", same_answers=True)
    assert r["observed"] == r2["observed"]


def test_bounds_cover_exactly_all_feasible_joint_tables():
    for n in range(1, 8):
        for a in range(n + 1):
            for b in range(n + 1):
                r = mr.evaluate(totals(n, a, b), "bounds", same_answers=True)
                joint = {len(set(range(a)).intersection(y)) for y in combinations(range(n), b)}
                possible = {a+b-2*t for t in joint}
                lo, hi = r["sharp_bounds"]["changed"]
                assert set(range(lo, hi+1, r["changed_count_step"])) == possible
                assert r["sharp_bounds"]["both_correct"] == [min(joint), max(joint)]
                for label, target in [("min_changes_witness",lo), ("max_changes_witness",hi)]:
                    w = r[label]
                    assert w["changed"] == target == w["left_only"] + w["right_only"]
                    assert w["both_correct"] + w["left_only"] == a
                    assert w["both_correct"] + w["right_only"] == b
                    assert w["neither_correct"] + target + w["both_correct"] == n
                    assert min(w.values()) >= 0


@pytest.mark.parametrize("bad", [None, 1.0, "nan", "-1", "1/5", "1e3", "∞", "0_1"])
def test_reject_non_decimal_cost_threshold(bad):
    with pytest.raises(ValueError):
        mr.evaluate(COST, "cost", cap_usd=bad)


@pytest.mark.parametrize("raw", [
    COST.replace(b",0,0,1", b",1,0,1"), COST.replace(b",.3,", b",-1,"),
    COST.replace(b",0.4,", b",1.1,"), COST.replace(b",0.4,", b",nan,"),
    COST.replace(b",.3,0", b",.3,2"), COST.replace(b",.3,0", b",.3,0,0"),
])
def test_reject_bad_final_costs(raw):
    with pytest.raises(ValueError):
        mr.evaluate(raw, "cost", cap_usd="2")


@pytest.mark.parametrize("raw", [
    FLAGS + b"A,j,1,1\n", FLAGS.replace(b",k,1,", b",k,2,"),
    FLAGS.replace(b"B,j", b"B,x"), FLAGS.replace(b",0\n", b",.1\n"),
    FLAGS.replace(b",score", b",score,score"), FLAGS.replace(b"A,k", b"C,k"),
])
def test_reject_unmatched_or_invalid_flags(raw):
    with pytest.raises(ValueError):
        mr.evaluate(raw, "flags", same_answers=True)


@pytest.mark.parametrize("raw", [
    totals(3, True, 2), totals(3, 2, 4), totals(0, 0, 0),
    totals(2, 2, 2).replace(b'"repeats": 1', b'"repeats": 2'),
    totals(2, 2, 2).replace(b'"tasks": 2', b'"tasks": 2,"tasks": 2'),
])
def test_reject_bad_marginals(raw):
    with pytest.raises(ValueError):
        mr.evaluate(raw, "bounds", same_answers=True)


@pytest.mark.parametrize("mode,raw", [("flags", FLAGS), ("bounds", totals(5, 3, 2))])
def test_cli_requires_confirmation_and_writes_only_stdout(mode, raw, tmp_path):
    data = tmp_path / "input"
    data.write_bytes(raw)
    cmd = [sys.executable, "-I", "-B", mr.__file__, mode, "--input", data]
    failed = subprocess.run(cmd, capture_output=True, cwd=tmp_path)
    assert failed.returncode and not failed.stdout
    good = subprocess.run(cmd + ["--same-answers"], capture_output=True, check=True, cwd=tmp_path)
    assert json.loads(good.stdout) == mr.evaluate(raw, mode, same_answers=True)
    assert list(tmp_path.iterdir()) == [data] and data.read_bytes() == raw
