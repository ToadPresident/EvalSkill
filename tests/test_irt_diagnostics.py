"""Numerical and contract checks for the MAP IRT audit."""
import itertools
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from scipy.integrate import quad
from scipy.special import expit

from evalskill.core.tools import irt_diagnostics as irt


def panel(models=16, items=22, attempts=None):
    rng = np.random.default_rng(815)
    ability = np.linspace(-2.5, 2.5, models)
    difficulty = np.linspace(-2.0, 2.0, items)
    p = expit(ability[:, None] - difficulty)
    if attempts is None:
        return rng.binomial(1, p)
    return rng.binomial(1, p[:, :, None], size=(models, items, attempts))


@pytest.mark.parametrize("m,n", [(9, 25), (20, 14)])
def test_size_gate_precedes_optimizer(m, n):
    with patch.object(irt, "minimize", side_effect=AssertionError("must abstain")):
        result = irt.fit_irt(panel(m, n))
    assert result["irt_eligible"] is False and result["reason"]


@pytest.mark.parametrize("m,n,model", [(10, 15, "1PL"), (19, 25, "1PL"), (20, 24, "1PL"), (20, 25, "2PL")])
def test_gates_and_independent_score_equations(m, n, model):
    y = panel(m, n)
    result = irt.fit_irt(y)
    assert result["model"] == model
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    theta, a, b = (np.array(result[key]) for key in ["theta", "a", "b"])
    eta = a * (theta[:, None] - b)
    residual = y - expit(eta)
    np.testing.assert_allclose(theta, np.sum(residual * a, axis=1), atol=2e-4)
    np.testing.assert_allclose(b / 4, -np.sum(residual * a, axis=0), atol=2e-4)
    if model == "1PL":
        np.testing.assert_array_equal(a, 1)
    else:
        assert np.all(a > 0)
        np.testing.assert_allclose(4 * np.log(a), np.sum(residual * eta, axis=0), atol=2e-4)


def test_fir_and_top_pair_rate_from_definitions():
    y = panel(25, 31)
    result = irt.fit_irt(y, top_k=7)
    theta, a, b = (np.array(result[key]) for key in ["theta", "a", "b"])

    def tif(t):
        p = expit(a * (t - b))
        return np.sum(a**2 * p * (1 - p))

    lo, hi = min(theta), max(theta)
    q75 = np.quantile(theta, .75)
    ratio = quad(tif, q75, hi)[0] / quad(tif, lo, hi)[0]
    assert result["fir"] == pytest.approx(ratio, abs=1e-10)
    assert result["ceiling_saturation"] == (ratio < .15 and theta[theta >= q75].mean() > np.median(b) + 1.5)
    se = np.array([1 / np.sqrt(1 + tif(t)) for t in theta])
    np.testing.assert_allclose(se, result["se"])
    pairs = list(itertools.combinations(np.argsort(-theta)[:7], 2))
    overlapping = sum(abs(theta[i] - theta[j]) < 1.96 * np.hypot(se[i], se[j]) for i, j in pairs)
    assert result["rir_pairs"] == len(pairs)
    assert result["rir"] == pytest.approx(overlapping / len(pairs))


def test_ceiling_flag_with_indistinguishable_frontier():
    rng = np.random.default_rng(3)
    y = rng.binomial(1, .96, size=(16, 50))
    y[:5] = rng.binomial(1, .3, size=(5, 50))
    result = irt.fit_irt(y)
    assert result["ceiling_saturation"] is True
    assert result["rir"] == 1.0


def test_corrected_item_rest_probe_and_effective_item_gate():
    y = np.zeros((16, 22), dtype=int)
    y[8:, :] = 1
    y[:, 0] = 1 - y[:, 0]
    y[:, 1] = 1
    result = irt.fit_irt(y, item_ids=[str(i) for i in range(22)])
    assert result["n_eff_items"] == 21
    assert result["item_rest_correlations"][0] == pytest.approx(-1)
    assert result["item_rest_correlations"][1] is None
    assert result["negative_discrimination_items"] == ["0"]


def test_reliability_shift_common_cells_opposed_rank_and_missing():
    y = panel(attempts=3).astype(float)
    # Model 0 almost always succeeds twice, but never three times. Model 1
    # succeeds on every attempt for exactly half of its tasks.
    y[0, :, :] = [1, 1, 0]
    y[1, ::2, :] = 1
    y[1, 1::2, :] = 0
    y[3, 4, 2] = np.nan
    out = irt.fit_irt(y)
    shift = out["reliability_shift"]
    assert out["n_observed_cells"] == y.shape[0] * y.shape[1] - 1
    all_r = np.nanmin(y, axis=2)
    all_r[3, 4] = np.nan
    direct = irt.fit_irt(all_r)
    assert shift["all_r"]["theta"] == direct["theta"]
    assert out["theta"][0] > out["theta"][1] and direct["theta"][0] < direct["theta"][1]
    assert shift["kendall_tau"] < 1
    leader = out["model_ids"].index(shift["top_model_id"])
    assert shift["delta_theta_rel"] == pytest.approx(direct["theta"][leader] - out["theta"][leader])


def test_identical_attempts_zero_shift():
    y = panel()
    single = irt.fit_irt(y)
    repeated = irt.fit_irt(np.repeat(y[:, :, None], 3, axis=2))
    assert repeated["theta"] == single["theta"]
    assert repeated["reliability_shift"]["kendall_tau"] == pytest.approx(1)
    assert repeated["reliability_shift"]["delta_theta_rel"] == 0


def test_flat_band_unavailable_fir_and_rir_at_tie():
    y = np.tile(np.arange(22) % 2, (16, 1))
    result = irt.fit_irt(y)
    assert result["fir"] is None and result["ceiling_saturation"] is None
    assert result["rir"] == 1 and result["n_eff_items"] == 0
    assert result["top_model_ids"] == result["model_ids"][:5]


def test_constant_all_r_preserves_mean_fit():
    y = np.stack([panel(), np.zeros((16, 22))], axis=2)
    result = irt.fit_irt(y)
    assert result["irt_eligible"] and result["reliability_shift"]["available"] is False


def test_reject_unknown_responses_and_unlinked_panels():
    with pytest.raises(ValueError, match="binary"):
        irt.fit_irt(np.full((16, 22), .5))
    with pytest.raises(ValueError, match="binary"):
        irt.fit_irt([["1"]])
    with pytest.raises(ValueError, match="top_k"):
        irt.fit_irt(panel(), top_k=1)
    y = panel().astype(float)
    y[0, :] = np.nan
    assert not irt.fit_irt(y)["irt_eligible"]
    y = panel().astype(float)
    y[:8, 11:] = np.nan
    y[8:, :11] = np.nan
    assert "disconnected" in irt.fit_irt(y)["reason"]
    assert not irt.fit_irt(np.ones((16, 22)))["irt_eligible"]


def test_cli_is_deterministic_and_json_serializable():
    data = json.dumps({"responses": panel().tolist()})
    script = Path(irt.__file__)
    result = subprocess.run([sys.executable, str(script), "-"], input=data, text=True,
                            capture_output=True, check=True)
    assert json.loads(result.stdout) == irt.fit_irt(panel())
