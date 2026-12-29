import pytest

from evalskill.core.tools.protocol_context import protocol_context


def test_protocol_changes_preserve_source_and_direction():
    change = dict(dimension="judge", before="grader A", after="grader B", source="Methods 3.1")
    assert protocol_context({"protocol_changes": [change]}) == [
        "judge: grader A → grader B (source: Methods 3.1)"
    ]
    assert protocol_context({}) == []


@pytest.mark.parametrize("changes", [
    None,
    [{"dimension": "judge", "before": "A", "after": "B"}],
    [{"dimension": "judge", "before": "A", "after": "A", "source": "Methods"}],
    [{"dimension": "judge", "before": "A\nB", "after": "C", "source": "Methods"}],
    [{"dimension": "judge", "before": "A", "after": j, "source": "Methods"} for j in ["B", "C"]],
])
def test_protocol_changes_reject_ambiguous_records(changes):
    with pytest.raises(ValueError):
        protocol_context({"protocol_changes": changes})
