"""Exercise the report against computed results from both supported input forms."""
import pytest

from evalskill.core.scripts.disclosure import analyze
from evalskill.core.scripts.question_report import render
from evalskill.core.scripts.repeat_analysis import compare


def payload(mode="records", **changes):
    req = dict(condition="service", left="A", right="B", metrics=["all"], k=2)
    design = dict(missing="bounds", stopping="fixed", order="trial_numeric")
    return dict(mode=mode, request=req, design={**design, **changes}, data_origin="synthetic",
                benchmark=dict(name="Case", version="v1"), results={})


def add_records(case, metric, a, b):
    req = case["request"]
    profile = dict(benchmark=case["benchmark"], score_scale=dict(kind="binary"),
                   resampling=dict(unit="item", justification="Independent toy tasks"),
                   columns=dict(trial="trial"))
    records = [dict(system=req[side], item=str(i), trial=str(t), score=s,
                    version="v1", condition="service", cluster=str(i))
               for side, tasks in (("left", a), ("right", b))
               for i, trials in enumerate(tasks) for t, s in enumerate(trials)]
    params = dict(left=req["left"], right=req["right"], metric=metric, k=req["k"], **case["design"])
    case["results"][metric] = compare(records, profile, params, draws=100)


def add_aggregate(case, data):
    params = dict(left="A", right="B", k=case["request"]["k"], metric="all", **case["design"])
    case["results"]["all"] = analyze(data, params)


def test_scope_side_order_coverage_and_ordered_vs_unordered_results():
    case = payload()
    case["request"]["metrics"].append("first_all")
    for metric in ("all", "first_all"):
        add_records(case, metric, [[1, 1, 0], [1, 1, 1], [0]], [[1, 1], [0, 1]])
    md = render(case)
    assert "Synthetic demonstration" in md
    assert "Case · v1 · service" in md
    assert "| All of 2 | 66.67% | 50.00% | +16.67 |" in md
    assert "| All of the first 2 | 100.00% | 50.00% | +50.00 |" in md
    assert md.count("2/3 (1 excluded)") == 2
    assert "A minus B" in md and "7/7" in md and "4/4" in md
    assert "95% gap interval" in md and "resample tasks" in md


def test_ungraded_bounds_and_unknown_order():
    case = payload(order="none")
    for metric in ("all", "first_all"):
        add_records(case, metric, [[1, None], [1, 1]], [[0, 1], [1, 1]])
    md = render(case)
    assert "3/4 attempts graded (1 ungraded)" in md
    assert "| All of 2 | [50.00%, 100.00%] | 50.00% | [0.00, +50.00] | — |" in md
    assert "| All of the first 2 | — | — | — |" in md
    assert "ordered trial numbers" in md


def test_aggregate_bounds_and_joint_frequencies():
    case = payload(mode="aggregates")
    data = dict(tasks=2, systems={s: dict(repeats=2, successes=2) for s in "AB"})
    add_aggregate(case, data)
    totals = render(case)
    assert "[0.00%, 50.00%]" in totals and "[-50.00, +50.00]" in totals
    assert "What to retain next" in totals and "95% gap interval" not in totals
    data.update(joint_order=["A", "B"], joint=[[2, 0, 1], [0, 2, 1]])
    add_aggregate(case, data)
    md = render(case)
    assert "| All of 2 | 50.00% | 50.00% | 0.00 | 100.00 |" in md
    assert "at least once on **0**" in md and "at least one succeeded on **2**" in md
    case["request"]["k"] = 3
    add_aggregate(case, data)
    assert "| All of 3 | — | — | — | — |" in render(case)


def test_unsafe_labels_do_not_create_markdown_or_html():
    case = payload()
    case["benchmark"]["name"] = "# [look](https://invalid) <div>"
    case["request"]["left"] = "A|B\n# header <tag>"
    add_records(case, "all", [[1, 1]], [[0, 1]])
    md = render(case)
    assert "A|B" not in md and "<tag>" not in md and "<div>" not in md
    assert "[look](" not in md and "\n# header" not in md
    assert len({line.count("|") for line in md.splitlines() if line.startswith("|")}) == 1


def test_empty_result_cannot_yield_a_report():
    with pytest.raises(ValueError):
        render(payload())


@pytest.mark.parametrize("mode", ["records", "aggregates"])
def test_swapping_system_names_fails_even_for_identical_scores(mode):
    case = payload(mode)
    if mode == "aggregates":
        add_aggregate(case, dict(tasks=2, systems={s: dict(repeats=2, successes=4) for s in "AB"}))
    else:
        add_records(case, "all", [[1, 1], [1, 1]], [[1, 1], [1, 1]])
    case["request"].update(left="B", right="A")
    with pytest.raises(ValueError, match="system differs"):
        render(case)


def test_bootstrap_precision_caution_is_scoped_to_the_sensitive_result():
    from evalskill.core.scripts.repeat_analysis import _tail_check
    case = payload()
    add_records(case, "all", [[1, 1], [1, 0]], [[1, 1], [0, 1]])
    row = case["results"]["all"]
    assert row["bootstrap_precision"]["degenerate"]
    assert "cannot establish certainty" in render(case)
    row["bootstrap_precision"] = _tail_check([-1] * 47 + [1] * 1953)
    assert row["bootstrap_precision"]["zero_sensitive"]
    assert "nearby bootstrap ranks for All of 2" in render(case)
    assert not _tail_check([-1] * 500 + [1] * 1500)["zero_sensitive"]


def test_subprecision_bound_retains_its_unidentified_status():
    case = payload(mode="aggregates")
    data = dict(tasks=2, systems={"A":dict(repeats=100,successes=150), "B":dict(repeats=100,successes=200)})
    case["request"].update(metrics=["any"], k=50)
    case["results"]["any_50"] = analyze(data, dict(left="A",right="B",metric="any",k=50,**case["design"]))
    assert "range below display precision" in render(case)
