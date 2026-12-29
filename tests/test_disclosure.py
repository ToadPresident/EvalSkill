"""Small exhaustive references plus two observed aggregate regression cases."""
from collections import defaultdict
from itertools import combinations, permutations, product
from statistics import mean, stdev

import pytest

from evalskill.core.scripts.disclosure import analyze


def query(metric="all", k=4, **options):
    req = dict(left="A", right="B", k=k, metric=metric, missing="exclude", stopping="fixed", order="none")
    return {**req, **options}


def release(t, a, b):
    return {"tasks": t, "systems": {"A": a, "B": b}}


def test_tau_retail_totals_histograms_and_joint():
    data = release(115, dict(repeats=4, successes=278), dict(repeats=8, successes=637))
    totals = analyze(data, query())
    assert totals["status"] == "bounded"
    assert totals["left"]["lower"] == 0
    assert totals["left"]["upper"] == 69 / 115
    assert totals["paired_se"] is None
    data["systems"]["A"]["histogram"] = [22, 18, 9, 22, 44]
    data["systems"]["B"]["histogram"] = [7, 8, 7, 7, 6, 10, 11, 18, 41]
    result = analyze(data, query())
    assert result["status"] == "point"
    assert result["left"]["value"] == 44 / 115
    assert result["right"]["value"] == pytest.approx(.4622360248447205)
    assert result["difference"]["value"] == pytest.approx(-.07962732919254656)
    se = result["paired_se"]
    assert se["lower"] == pytest.approx(.01816986572864522)
    assert se["upper"] == pytest.approx(.08186938922396883)
    assert se["value"] is None
    for key in ("lower", "upper"):
        witness = dict(data, joint_order=["A", "B"], joint=se["witnesses"][key])
        assert analyze(witness, query())["paired_se"]["value"] == se[key]

    data.update(joint_order=["A", "B"], joint=[
        [0, 0, 4], [0, 1, 4], [0, 2, 3], [0, 3, 2], [0, 4, 2], [0, 5, 4], [0, 6, 2], [0, 8, 1],
        [1, 0, 1], [1, 1, 3], [1, 2, 2], [1, 3, 2], [1, 4, 1], [1, 5, 2], [1, 6, 2], [1, 7, 1],
        [1, 8, 4], [2, 4, 1], [2, 5, 2], [2, 6, 1], [2, 7, 3], [2, 8, 2], [3, 0, 2], [3, 1, 1],
        [3, 2, 1], [3, 3, 1], [3, 4, 1], [3, 6, 3], [3, 7, 3], [3, 8, 10], [4, 2, 1], [4, 3, 2],
        [4, 4, 1], [4, 5, 2], [4, 6, 3], [4, 7, 11], [4, 8, 24]])
    paired = analyze(data, query())
    assert paired["paired_se"]["value"] == pytest.approx(.04681152311575624)
    assert paired["next_information"] == []
    # A paired count table still does not tell us whether the first four trials passed.
    prefix = analyze(data, query("first_all", order="trial_numeric"))
    assert prefix["left"]["value"] == 44 / 115
    assert prefix["right"]["value"] is None
    assert prefix["right"]["lower"] == 41 / 115
    assert prefix["right"]["upper"] == 86 / 115
    assert "first" in prefix["next_information"][0]


def test_tb_identical_histograms_do_not_imply_identical_coverage():
    side = dict(repeats=3, successes=15, histogram=[59, 8, 2, 1])
    data = release(70, side, side)
    summary = analyze(data, query("any", 3))
    assert summary["left"]["value"] == 11 / 70
    assert summary["difference"]["value"] == 0
    assert summary["ever_success"] == {
        "intersection": {"lower": 0, "upper": 11, "value": None},
        "union": {"lower": 11, "upper": 22, "value": None}}
    del side["histogram"]
    data.update(joint_order=["A", "B"], joint=[
        [0, 0, 50], [0, 1, 6], [0, 2, 2], [0, 3, 1], [1, 0, 6], [1, 1, 2], [2, 0, 2], [3, 0, 1]])
    result = analyze(data, query("any", 3))
    assert result["ever_success"]["intersection"]["value"] == 2
    assert result["ever_success"]["union"]["value"] == 20


def observed(bits, metric, k):
    if metric == "single":
        return mean(bits)
    if metric == "first_all":
        return all(bits[:k])
    rule = any if metric == "any" else all
    return mean(rule(subset) for subset in combinations(bits, k))


@pytest.mark.parametrize("metric", ["single", "all", "any", "first_all"])
def test_sharp_bounds_and_witnesses_exhaust_all_ordered_binary_panels(metric):
    tasks, depth = 3, 3
    for k in (range(1, depth + 1) if metric != "single" else [1]):
        reference = defaultdict(list)
        for panel in product(product([0, 1], repeat=depth), repeat=tasks):
            hist = tuple([sum(sum(r) == i for r in panel) for i in range(depth + 1)])
            total = sum(map(sum, panel))
            score = mean(observed(r, metric, k) for r in panel)
            reference[total, hist].append(score)
            reference[total, None].append(score)
        for (total, hist), scores in reference.items():
            a = dict(repeats=depth, successes=total)
            if hist is not None:
                a["histogram"] = list(hist)
            b = dict(repeats=depth, successes=0)
            result = analyze(release(tasks, a, b), query(metric, k))
            assert result["difference"]["lower"] == pytest.approx(min(scores))
            assert result["difference"]["upper"] == pytest.approx(max(scores))
            for end in ("lower", "upper"):
                w = result["left"]["witnesses"][end]
                sample = []
                for s, count in w["successes_frequency"]:
                    bits = [1] * s + [0] * (depth - s)
                    if w.get("successes_placed") == "last":
                        bits.reverse()
                    sample.extend([bits] * count)
                assert len(sample) == tasks and sum(map(sum, sample)) == total
                assert mean(observed(x, metric, k) for x in sample) == pytest.approx(result["left"][end])


@pytest.mark.parametrize("metric,k", [("single", 1), ("any", 2), ("all", 2), ("first_all", 3)])
def test_paired_se_extrema_match_all_task_pairings(metric, k):
    a, b = (0, 1, 2, 3), (0, 1, 1, 2)
    def margin(seq):
        return dict(repeats=3, successes=sum(seq), histogram=[seq.count(i) for i in range(4)])
    def score(s):
        return observed([1] * s + [0] * (3 - s), metric, k)
    values = [stdev(score(i) - score(j) for i, j in zip(a, order)) / 2 for order in permutations(b)]
    out = analyze(release(4, margin(a), margin(b)), query(metric, k))
    assert out["paired_se"]["lower"] == pytest.approx(min(values))
    assert out["paired_se"]["upper"] == pytest.approx(max(values))


@pytest.mark.parametrize("patch", [
    {"tasks": True}, {"tasks": 0}, {"joint_order": ["A", "B"]},
    {"joint": [[1, 1, 2]]}, {"joint_order": ["B", "A"], "joint": [[1, 1, 2]]},
    {"joint_order": ["A", "B"], "joint": [[1, 1, 1], [1, 1, 1]]},
    {"joint_order": ["A", "B"], "joint": [[0, 0, 1], [2, 2, 1]]},
    {"joint_order": ["A", "B"], "joint": [[1, 2, 2]]},
    {"joint_order": ["A", "B"], "joint": [[1, 1, False]]},
    {"joint_order": ["A", "B"], "joint": [[1, 1]]}, {"weights": [0.2, 0.8]}])
def test_no_ambiguous_or_inconsistent_pairings(patch):
    side = dict(repeats=2, successes=2, histogram=[0, 2, 0])
    with pytest.raises(ValueError):
        analyze({**release(2, side, side), **patch}, query(k=2))


@pytest.mark.parametrize("patch", [
    {"repeats": 0}, {"repeats": False}, {"successes": 3.4}, {"successes": 12},
    {"histogram": [0, -1, 1, 0, 2]}, {"histogram": [1]}, {"histogram": [0, 0, 2, 0, 0]},
    {"ungraded": 1}])
def test_no_rounded_incomplete_or_ungraded_totals(patch):
    a = dict(repeats=4, successes=3)
    with pytest.raises(ValueError):
        analyze(release(2, {**a, **patch}, a), query())


def test_unavailable_single_task_and_blocked_designs():
    a = dict(repeats=4, successes=3)
    b = dict(repeats=5, successes=4)
    data = release(1, a, b)
    assert analyze(data, query())["paired_se"] is None
    for req in (query(k=5), query(stopping="outcome_dependent")):
        result = analyze(data, req)
        assert result["status"] == "unavailable" and result["reason"]
        assert result["difference"] is None
    for req in (query(k=True), query(left="B"), query("single", 4), query(unknown="test")):
        with pytest.raises(ValueError):
            analyze(data, req)


def test_sufficient_statistics_do_not_expand_one_row_per_task():
    t = 10**10
    a = dict(repeats=2, successes=t, histogram=[t // 2, 0, t // 2])
    out = analyze(release(t, a, a), query(k=2))
    assert out["paired_se"]["lower"] == 0
    assert out["paired_se"]["upper"] == pytest.approx((t - 1) ** -.5)


def test_unknown_ever_success_overlap_and_union_match_all_task_assignments():
    possibilities = defaultdict(list)
    for a, b in product(product(range(3), repeat=3), product(range(4), repeat=3)):
        events = list(zip(a, b))
        both = sum(bool(i and j) for i, j in events)
        either = sum(bool(i or j) for i, j in events)
        possibilities[sum(a), sum(b)].append((both, either))
    for (s, t), pairs in possibilities.items():
        data = release(3, dict(repeats=2, successes=s), dict(repeats=3, successes=t))
        result = analyze(data, query(k=2))["ever_success"]
        for name, counts in zip(["intersection", "union"], zip(*pairs)):
            assert result[name]["lower"] == min(counts)
            assert result[name]["upper"] == max(counts)


def test_close_but_unidentified_endpoints_and_representable_tiny_se():
    near = release(2, dict(repeats=100,successes=150), dict(repeats=100,successes=200))
    row = analyze(near, query("any", 50))
    assert row["left"]["value"] is None and row["left"]["lower"] < row["left"]["upper"]
    tiny = release(2, dict(repeats=1024,successes=512), dict(repeats=1024,successes=0))
    tiny.update(joint_order=["A","B"], joint=[[0,0,1],[512,0,1]])
    row = analyze(tiny, query("all", 512))
    assert 0 < row["paired_se"]["value"] == row["difference"]["value"]
