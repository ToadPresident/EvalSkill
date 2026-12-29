"""Independent completion checks and adversarial grader-comparison examples."""
from itertools import product
import json

import pytest

from evalskill.core.scripts.doctor_judge import analyze


REQUEST = dict(kind="judge", left="a", right="b", before="old", after="new", scale_min=0, scale_max=1)
H = "abc12300" * 8
OTHER = "f" * 64


def row(system, item, judge, score, digest=H):
    return dict(system=system, item=item, judge=judge, score=score, output_sha256=digest)


def panel(item, before, after):
    return [row(s, item, j, score) for j, pair in zip(("old", "new"), (before, after))
            for s, score in zip(("a", "b"), pair)]


def test_full_pairing_native_units_and_order():
    rows = panel("i", (1, 2), (2, 1)) + panel("j", (8, 8), (6, 8))
    rows[-1]["output_sha256"] = H.upper()
    query = dict(REQUEST, scale_min=1, scale_max=8)
    result = analyze(rows, query)
    assert result == analyze(rows[::-1], query)
    assert result["status"] == "exact"
    assert result["items"] == 2
    assert result["fixed"] == result["common"]
    assert result["fixed"]["left"] == dict(up=1, down=1, unchanged=0)
    assert result["fixed"]["right"] == dict(up=0, down=1, unchanged=1)
    assert result["fixed"]["before"] == dict(left=4.5, right=5, gap=-.5)
    assert result["fixed"]["after"] == dict(left=4, right=4.5, gap=-.5)
    assert result["target"]["gap_change"] == [0, 0]
    assert result["next_information"] == []
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_grader_ranking_reversal_with_no_answer_link_can_be_spurious():
    rows = panel("x", (1, 0), (0, 1))
    rows[2]["output_sha256"] = None
    rows[3]["output_sha256"] = OTHER
    r = analyze(rows, REQUEST)
    assert r["status"] == "bounded"
    assert r["common"]["gap_change"] == -2
    assert r["common"]["left"]["down"] == r["common"]["right"]["up"] == 1
    assert r["fixed"]["items"] == 0
    assert r["fixed"]["gap_change"] is None
    assert r["coverage"]["left"]["hash_missing"] == r["coverage"]["right"]["hash_changed"] == 1
    assert r["target"]["before_gap"] == [1, 1]
    assert r["target"]["after_gap"] == [-1, 1]
    assert r["target"]["gap_change"] == [-2, 0]
    assert any("mix grader" in text for text in r["limits"])
    assert len(r["next_information"]) == 2


def test_same_released_scores_and_ids_can_hide_opposite_effects():
    rows = panel("same", (0, 0), (1, 0))
    for r in rows:
        r["output_sha256"] = None
    release = analyze(rows, REQUEST)
    assert release["common"]["gap_change"] == 1
    assert release["target"]["gap_change"] == [-1, 1]
    assert release["coverage"]["left"]["hash_match"] == 0
    # The unlinked grades could be for completely different outputs in both worlds.
    for outcome, effect in [((0, 1), -1), ((1, 0), 1)]:
        complete = analyze(panel("same", (0, 0), outcome), REQUEST)
        assert complete["fixed"]["gap_change"] == effect


def test_partial_hash_and_score_information_exhaustive_nonunit_scale():
    query = dict(REQUEST, scale_min=-2, scale_max=3)
    rows = panel("1", (-2, 1), (3, 0)) + panel("2", (3, None), (2, 2)) + panel("3", (1, 0), (None, 1))
    rows[7]["output_sha256"] = OTHER
    r = analyze(rows, query)
    assert r["fixed"]["items"] == r["common"]["items"] == 1
    assert r["fixed"]["gap_change"] == 6
    assert r["coverage"]["left"]["fixed_graded"] == 2
    assert r["coverage"]["left"]["fixed_directions"] == dict(up=1, down=1, unchanged=0)
    assert r["coverage"]["right"]["fixed_graded"] == 2
    assert r["coverage"]["right"]["before_ungraded"] == r["coverage"]["left"]["after_ungraded"] == 1
    assert r["target"]["left"]["after"]["unknown"] == 1
    assert r["target"]["right"]["after"]["unknown"] == 1
    # Independent brute-force predictions for every integral completion.
    completions = []
    for old_b, new_b, new_a in product(range(-2, 4), repeat=3):
        before = (-2 + 3 + 1) - (1 + old_b + 0)
        after = (3 + 2 + new_a) - (0 + new_b + 1)
        completions.append((before / 3, after / 3, (after - before) / 3))
    for key, values in zip(("before_gap", "after_gap", "gap_change"), zip(*completions)):
        assert r["target"][key] == [min(values), max(values)]


def test_disjoint_records_same_hash_does_not_connect_items_or_replace_missing_score():
    rows = [row("a", "i", "old", 1), row("b", "i", "old", 0),
            row("b", "i", "new", 1), row("a", "j", "new", 1),
            row("a", "k", "old", None)]
    r = analyze(rows, REQUEST)
    assert r["items"] == 3
    assert r["item_ids"]["target"] == ["i"]
    assert r["coverage"]["left"]["hash_match"] == 0
    assert r["coverage"]["left"]["after_only"] == 1
    assert r["coverage"]["left"]["before_only"] == 2
    assert r["raw"]["before"]["left"] == dict(records=2, graded=1, mean=1)
    assert r["raw"]["after"]["gap"] == 0
    assert r["common"]["after"]["gap"] is None
    assert r["target"]["gap_change"] == [-2, -1]
    assert r["status"] == "bounded"


def test_target_unavailable_when_no_joint_original_records():
    rows = [row("a", "i", "old", None), row("b", "j", "old", 1), row("b", "j", "new", 0)]
    r = analyze(rows, REQUEST)
    assert r["status"] == "unavailable"
    assert r["target"] is None
    assert r["raw"]["before"]["gap"] is None
    assert r["raw"]["after"]["left"] == dict(records=0, graded=0, mean=None)
    assert r["next_information"]


def test_ungraded_regrade_keeps_matching_digest_and_other_side_information():
    r = analyze(panel("x", (1, 1), (None, 1)), REQUEST)
    assert r["status"] == "bounded"
    assert r["coverage"]["left"]["hash_match"] == 1
    assert r["target"]["gap_change"] == [-1, 0]
    assert "missing scores" in r["next_information"][0]


@pytest.mark.parametrize("patch", [dict(kind="other"), dict(kind=None), dict(right="a"),
                                   dict(before="new"), dict(after=" "), dict(scale_min=1),
                                   dict(scale_max=True), dict(scale_min=float("nan")),
                                   dict(scale_max=float("inf")), dict(extra="x")])
def test_invalid_request(patch):
    with pytest.raises(ValueError):
        analyze(panel("x", (0, 0), (1, 1)), dict(REQUEST, **patch))


@pytest.mark.parametrize("patch", [dict(item=""), dict(item="x\ny"), dict(system="other"),
                                   dict(judge="unknown"), dict(output_sha256=""), dict(output_sha256=1),
                                   dict(output_sha256="a" * 63), dict(output_sha256="z" * 64),
                                   dict(score=False), dict(score="1"), dict(score=2),
                                   dict(score=float("inf")), dict(extra=1)])
def test_invalid_row(patch):
    rows = panel("x", (0, 0), (1, 1))
    rows[0].update(patch)
    with pytest.raises(ValueError):
        analyze(rows, REQUEST)


def test_missing_key_empty_and_duplicate():
    rows = panel("x", (0, 0), (1, 1))
    with pytest.raises(ValueError, match="Duplicate"):
        analyze(rows + [rows[2]], REQUEST)
    with pytest.raises(ValueError):
        analyze([], REQUEST)
    rows[0].pop("output_sha256")
    with pytest.raises(ValueError):
        analyze(rows, REQUEST)


def test_all_ungraded_and_unknown_hashes_keep_full_scale_bounds():
    rows = panel("x", (None, None), (None, None))
    for r in rows:
        r["output_sha256"] = None
    result = analyze(rows, dict(REQUEST, scale_min=1, scale_max=5))
    assert result["status"] == "bounded"
    assert result["target"]["gap_change"] == [-8, 8]
    assert result["target"]["before_gap"] == result["target"]["after_gap"] == [-4, 4]
    assert result["raw"]["before"]["left"]["graded"] == 0
    assert any("missing scores" in t for t in result["next_information"])


def test_swapping_sides_reverses_the_partial_bounds():
    rows = panel("x", (1, .2), (.3, .5)) + panel("y", (.2, .1), (None, .6))
    rows[3]["output_sha256"] = OTHER
    direct = analyze(rows, REQUEST)
    reversed_sides = analyze(rows, dict(REQUEST, left="b", right="a"))
    for key in ("before_gap", "after_gap", "gap_change"):
        lo, hi = direct["target"][key]
        assert reversed_sides["target"][key] == [-hi, -lo]
    assert reversed_sides["common"]["left"] == direct["common"]["right"]


@pytest.mark.parametrize("reverse", [False, True])
def test_incomplete_answer_totals_determine_exact_cutoff(reverse):
    rows = panel("x", (8, 7), (8, None)) + panel("y", (9, 7), (8, None))
    q = dict(REQUEST, scale_min=1, scale_max=10)
    if reverse:
        q.update(left="b", right="a")
    rule = analyze(rows, q)["target"]["ordering"]["after"]
    assert rule["direction"] == "unresolved"
    assert rule["missing_left" if reverse else "missing_right"] == ["x", "y"]
    sign = -1 if reverse else 1
    assert rule["left_minus_right_missing_sum_cutoff"] == dict(numerator=-16 * sign, denominator=1)
    for a, b in product(range(1, 11), repeat=2):
        full = panel("x", (8, 7), (8, a)) + panel("y", (9, 7), (8, b))
        delta = (16 - a - b) * sign
        direction = analyze(full, q)["target"]["ordering"]["after"]["direction"]
        assert direction == ("left" if delta > 0 else "right" if delta < 0 else "tie")


def test_missing_scores_can_leave_the_order_settled():
    rows = panel("i", (1, 1), (10, 1)) + panel("j", (1, 1), (None, 8))
    result = analyze(rows, dict(REQUEST, scale_min=1, scale_max=10))
    rule = result["target"]["ordering"]["after"]
    assert rule == dict(direction="left", missing_left=["j"], missing_right=[])
