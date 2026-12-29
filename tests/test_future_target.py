"""CLI checks for a host-fixed predictive comparison, including coherent wrong horizons."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

SKILL = Path(__file__).resolve().parents[1] / "skills" / "benchmark-doctor"

CLI = SKILL / "scripts" / "verify_future_target.py"
TARGET = dict(scope="future_attempts", condition="test", left="A", right="B",
              event="any", k=2, model="beta_1_1", attempts=dict(left=2, right=3))


def write(file, obj):
    file.write_text(json.dumps(obj), encoding="utf-8")
    return str(file)


@pytest.fixture
def packet(tmp_path):
    packet = tmp_path / "packet"
    packet.mkdir()
    write(packet / "profile.json", dict(
        schema_version=1, benchmark=dict(name="Example", version="r1"),
        condition="test", data_origin="observed", score_scale=dict(kind="binary"),
        repeat_design=dict(stopping="fixed", missing="bounds", order="trial_numeric"),
        units=dict(system="configuration", item="task", score="pass"),
        columns={k: k for k in ("system", "item", "trial", "score", "status")}))
    (packet / "observations.csv").write_text(
        "system,item,trial,score,status\n"
        "A,x,0,1,graded\nA,x,1,1,graded\nA,y,0,0,graded\nA,y,1,0,graded\n"
        "B,x,0,1,graded\nB,x,1,1,graded\nB,x,2,0,graded\n"
        "B,y,0,1,graded\nB,y,1,0,graded\nB,y,2,0,graded\n", encoding="utf-8")
    return packet


def run(packet, target=TARGET, *extra, ok=True):
    path = write(packet.parent / "target.json", target)
    p = subprocess.run([sys.executable, "-I", "-B", str(CLI), "--packet", str(packet),
                        "--target", path, *extra], cwd=packet.parent, text=True, capture_output=True)
    if ok:
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)
    assert p.returncode != 0 and not p.stdout and "Future verification failed" in p.stderr
    return p.stderr


def test_joint_predictions_equal_weighted_over_tasks_and_allow_longer_horizons(packet):
    # x and y posteriors for A are Beta(3,1) and Beta(1,3). For B, Beta(3,2) and Beta(2,3).
    # Joint two-success probabilities average to .35 and .30. Plugging in each mean
    # first would instead give .3125 and .26. Random subsets of old runs differ too.
    all_two = run(packet, dict(TARGET, event="all"))
    assert all_two["status"] == "conditional"
    assert all_two["values"] == dict(left=.35, right=.30, difference_left_minus_right=.05)
    assert all_two["coverage"]["tasks"] == 2
    both = run(packet, TARGET, "--selection", "future_any_2")
    assert both["values"] == dict(left=.65, right=.70, difference_left_minus_right=-.05)
    assert both["exact"]["difference_left_minus_right"] == "-1/20"
    assert run(packet, dict(TARGET, k=3))["exact"]["left"] == "29/40"


def test_no_model_is_a_distinct_unidentified_target(packet):
    target = dict(TARGET, model="none")
    answer = run(packet, target, "--selection", "unidentified_any_2")
    assert answer["status"] == "unidentified" and answer["values"] is None and "exact" not in answer
    assert "Selected result" in run(packet, target, "--selection", "future_any_2", ok=False)
    run(packet, TARGET, "--claim", write(packet.parent / "other.json", answer), ok=False)
    run(packet, dict(TARGET, scope="recorded_attempts"), ok=False)


def test_refuse_coherent_wrong_rows_and_categorical_substitutions(packet):
    claim = packet.parent / "claim.json"
    valid = run(packet)
    reordered = dict(reversed(list(TARGET.items())))
    assert run(packet, reordered, "--claim", write(claim, valid)) == valid
    for t in (dict(TARGET, k=3), dict(TARGET, event="all"),
              dict(TARGET, left="B", right="A", attempts=dict(left=3, right=2))):
        bad = run(packet, t)
        assert "Claim differs" in run(packet, TARGET, "--claim", write(claim, bad), ok=False)
    for row in ("future_any_3", "future_all_2", "any_2", "first_all_2"):
        run(packet, TARGET, "--selection", row, ok=False)
    for change in (dict(values=dict(valid["values"], left=.6501)),
                   dict(exact=dict(valid["exact"], left="1/3")),
                   dict(target=dict(TARGET, k=True)), dict(status="observed")):
        run(packet, TARGET, "--claim", write(claim, dict(valid, **change)), ok=False)


def test_input_changes_detected_even_when_predictions_are_equal(packet):
    p = packet / "observations.csv"
    first = run(packet)
    # Renumbering a trial changes evidence provenance without changing success counts.
    p.write_text(p.read_text().replace("B,y,2,0", "B,y,4,0"))
    later = run(packet)
    assert later["values"] == first["values"]
    assert later["inputs"]["data_sha256"] != first["inputs"]["data_sha256"]
    run(packet, TARGET, "--claim", write(packet.parent / "claim.json", first), ok=False)


def test_invalid_design_and_incomplete_data_fail_closed(packet):
    path = packet / "profile.json"
    profile = json.loads(path.read_bytes())
    for edits in (dict(repeat_design=dict(profile["repeat_design"], stopping="outcome_dependent")),
                  dict(item_inventory=dict(ids=["x", "y", "z"], source_locator="registry", version="r1")),
                  dict(source=dict(sha256="0"*64)), dict(data_origin="synthetic")):
        write(path, dict(profile, **edits))
        run(packet, ok=False)
    assert run(packet, TARGET, "--allow-demo")["data_origin"] == "synthetic"
    write(path, profile)
    p = packet / "observations.csv"
    raw = p.read_text()
    for replacement in ("", "B,y,2,,ungraded\n", "B,y,01,0,graded\n"):
        p.write_text(raw.replace("B,y,2,0,graded\n", replacement))
        run(packet, ok=False)
    p.unlink()
    write(path, dict(profile, complete_matched_tasks=True))
    write(packet / "aggregates.json", {})
    assert "individual trial records" in run(packet, ok=False)


def test_invalid_target_never_defaults_to_a_model(packet):
    run(packet, {k: v for k, v in TARGET.items() if k != "model"}, ok=False)
    for edits in (dict(k=True), dict(k=0), dict(k="common"), dict(k=1.5), dict(event="first_all"),
                  dict(attempts=dict(left=True, right=3)), dict(attempts=dict(left=2, right=2)),
                  dict(condition="other"), dict(model="plug_in"), dict(extra=3), dict(left="B")):
        run(packet, dict(TARGET, **edits), ok=False)
