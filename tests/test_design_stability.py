"""Deletion diagnostics must preserve the full pilot's allocation and target."""
from collections import Counter
from pathlib import Path
import json
import numpy as np
import pytest
from evalskill.core.scripts.design_study import plan


@pytest.mark.parametrize('design', ['nested', 'crossed'])
@pytest.mark.parametrize('setup', [0, 2])
def test_refits_match_deleted_pilots(design, setup):
    scores = np.random.default_rng(42).random((4, 7, 4))
    args = (design, 49, 5, 24, setup, 1)
    main = plan(scores, *args)
    axes = {'task': 1, 'judge': 2} if design == 'crossed' else {'task': 1}
    assert set(main['leave_one']) == set(axes)
    for facet, axis in axes.items():
        check = main['leave_one'][facet]
        assert check['status'] == 'checked'
        assert check['total'] == scores.shape[axis]
        refits = [plan(np.delete(scores, i, axis=axis), *args) for i in range(scores.shape[axis])]
        assert {(c['n'], c['k']): c['count'] for c in check['choices']} == Counter(
            (f['selected']['n'], f['selected']['k']) for f in refits)
        assert check['changed'] == sum(f['selected']['k'] != main['selected']['k'] for f in refits)
        assert check['no_variation'] == sum(f['status'] == 'no_pilot_variation' for f in refits)
        assert check['tied'] == sum(f['status'] == 'projected' and len(f['same_projected_loss_depths']) > 1
                                    for f in refits)


def test_failed_identification_never_counted_as_stability():
    flat = plan(np.zeros((2, 3, 2)), 'crossed', 20, 5, 24, 0, 1)
    assert flat['leave_one']['task']['no_variation'] == 3
    assert flat['leave_one']['task']['tied'] == 0
    assert flat['leave_one']['judge'] == dict(status='too_few', total=2)
    assert plan(np.zeros((2, 2, 4)), 'nested', 20, 4, 24, 0, 1)['leave_one'] == {
        'task': dict(status='too_few', total=2)}


def test_large_axis_skips_full_scan_without_reporting_zero_instability():
    a = plan(np.zeros((2, 2000, 2)), 'nested', 20, 4, 24, 0, 1)
    assert a['leave_one']['task'] == dict(status='work_limit', total=2000)
    assert a['selected']['n'] == 20


def test_tie_break_preserves_breadth_and_counts_ties():
    x = np.zeros((2, 4, 2))
    x[0, :, 0] = 1
    d = plan(x, 'nested', 40, 4, 24, 0, 1)
    assert d['same_projected_loss_depths'] == [1, 2, 3, 4]
    assert d['leave_one']['task'] == dict(
        status='checked', total=4, changed=0, tied=4, no_variation=0,
        choices=[dict(n=24, k=1, count=4)])


def test_report_flags_unstable_judge_selection_and_binds_counts(monkeypatch):
    scripts = Path(__file__).resolve().parents[1]/'skills'/'eval-budget-planner'/'scripts'
    monkeypatch.syspath_prepend(str(scripts))
    from plan_measurement import files_for
    scores = np.random.default_rng(1).integers(0, 2, (3, 8, 3))
    study = plan(scores, 'crossed', 63, 5, 24, 0, 1)
    payload = dict(benchmark=dict(name='Diagnostic', version='fixture'), data_origin='synthetic',
                   context='Repeated ratings of fixed responses', source='Synthetic',
                   systems=['A', 'B', 'C'], request=dict(budget=24, setup=0, unit=1),
                   inputs=dict(request_sha256='f'*64), results=dict(design=study))
    files = files_for(payload)
    check = study['leave_one']['judge']
    assert check['changed'] == 2 and len(check['choices']) == 3
    for file in ['report.html', 'report.md']:
        text = files[file].decode()
        assert 'changes after a single deletion' in text
        assert 'shared pilot judge at a time changed the choice in 2/3' in text
        assert 'Fixed options within the new budget' in text
        assert 'needs validation on separate data' in text
    summary = json.loads(files['question_summary.json'])
    key = 'design.leave_one.judge.changed'
    assert summary['verified_metrics'][key] == 2
    assert summary['metric_sources'][key]['metric_key'] == '/results/design/leave_one/judge/changed'
    del study['leave_one']
    assert b'Fixed options' in files_for(payload)['report.md']


@pytest.mark.parametrize('design', ['nested', 'crossed'])
def test_budget_only_matches_exhaustive_check(design):
    from evalskill.core.scripts.design_study import budget_only
    # Include small censuses, setup fees, indivisible budgets and tied choices.
    for T in (2, 4, 8, 31):
        for R in (1, 3, 5):
            for setup, unit in ((0, 1), (2, 1), (1, 3)):
                for cap in range(2*(setup+unit), 40):
                    feasible = [(n, k) for n in range(2, T+1) for k in range(1, R+1)
                                if n*(setup+k*unit) <= cap]
                    axes = [lambda n, k: n, lambda n, k: n*k]
                    if design == 'crossed':
                        axes.append(lambda n, k: k)
                    maxima = [max(f(*z) for z in feasible) for f in axes]
                    optima = [z for z in feasible if [f(*z) for f in axes] == maxima]
                    actual = budget_only(design, T, R, cap, setup, unit)
                    if optima:
                        assert (actual['n'], actual['k']) in optima
                        assert actual['cost'] == actual['n']*(setup+actual['k']*unit)
                    else:
                        assert actual is None


def test_no_automatic_breadth_when_small_target_caps_task_count():
    from evalskill.core.scripts.design_study import budget_only
    assert budget_only('nested', 62, 3, 24, 0, 1) == {'n': 24, 'k': 1, 'cost': 24}
    assert budget_only('nested', 5, 3, 10, 0, 1) == {'n': 5, 'k': 2, 'cost': 10}
    assert budget_only('nested', 5, 3, 9, 0, 1) is None
    assert budget_only('crossed', 62, 3, 24, 0, 1) is None
    assert budget_only('crossed', 5, 3, 15, 0, 1) == {'n': 5, 'k': 3, 'cost': 15}
