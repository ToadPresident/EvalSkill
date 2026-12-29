"""Compare analytic results with exhaustive random assignments."""
from itertools import permutations, product
import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

CLI = Path(__file__).resolve().parents[1]/ "skills/eval-budget-planner/scripts/judge_rotation.py"


def panel(path, matrix, *, reverse=False):
    lines = [f"{s},{i},{j},{v if s=='A' else 0}" for s in "AB"
             for i, row in enumerate(matrix) for j, v in enumerate(row)]
    path.write_text("system,item,repeat,score\n"+"\n".join(lines[::-1] if reverse else lines)+"\n")
    return path


def run(path, depths="1", *, fixed=True, ok=True):
    cmd = [sys.executable, "-I", "-B", str(CLI), "--panel", str(path), "--left", "A", "--right", "B",
           "--pilot", "1", "--pilot-depth", "1", "--depths", depths]
    p = subprocess.run(cmd + (["--fixed-answers"] if fixed else []), capture_output=True, text=True)
    if not ok:
        assert p.returncode and not p.stdout
        return
    assert not p.returncode, p.stderr
    return json.loads(p.stdout)


@pytest.mark.parametrize("second,direction", [([1, 0], "lower"), ([0, 1], "higher"), ([1, 1], "equal")])
def test_cross_task_alignment_can_reverse_preference(tmp_path, second, direction):
    matrix = [[1, 0], second]
    x = run(panel(tmp_path/"p.csv", matrix))
    assert x["rotation_risk"] == direction
    assert x["mse_delta"] == -.5*x["gamma"]
    assert run(panel(tmp_path/"q.csv", matrix, reverse=True)) == x


def test_nonuniform_depths_match_permutation_enumeration(tmp_path):
    m = [[.2,.4,.1], [.2,1,0], [.1,.6,.9], [.3,.7,.2]]
    y = run(panel(tmp_path/"p.csv", m), "1,2")
    target = sum(map(sum, m))/12
    for key, schedule in (("prefix", [(0,), (0,), (0,1)]), ("rotation", [(0,), (1,), (2,0)])):
        errors = []
        for items, judges in product(permutations(range(4), 3), permutations(range(3))):
            est = sum(sum(m[i][judges[j]] for j in js)/len(js) for i,js in zip(items,schedule))/3
            errors.append((est-target)**2)
        assert y[key]["mse"] == pytest.approx(sum(errors)/len(errors))
        assert y[key]["rmse"] == pytest.approx(100*math.sqrt(sum(errors)/len(errors)))
        assert sum(y[key]["judge_weights"]) == pytest.approx(1)


def test_require_complete_fixed_crossing(tmp_path):
    p = panel(tmp_path/"p.csv", [[1,0], [0,1]])
    run(p, fixed=False, ok=False)
    for depths in ("0", "3", "1,1"):
        run(p, depths, ok=False)
    src = p.read_text().strip()
    for mutation in (src+"\nA,0,0,1", src.rsplit("\n",1)[0], src.replace(",1\n",",nan\n"),
                     src.replace(",1\n",",2\n")):
        p.write_text(mutation)
        run(p, ok=False)
