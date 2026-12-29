"""Deterministic, regularized joint MAP IRT for binary benchmark outcomes.

CLI: python tools/irt_diagnostics.py input.json (use "-" to read stdin).
The JSON object accepts exactly the keyword arguments of fit_irt(). The output
is a JSON object. Model and item parameter arrays follow their input IDs.

Each model-item cell contributes one Bernoulli log likelihood term. For R
attempts the primary fit uses its average over attempts (fractional successes),
and the comparison fit uses the all-R success indicator. A partially observed
cell is excluded from both fits. SE and RIR condition on fitted item parameters
and the items actually observed for each model. FIR uses the whole item bank.
The reliability shift is all-R theta minus mean-fit theta for the mean-fit
leader (first in input order for tied estimates). These separately calibrated
scales share priors; the difference is descriptive, without item anchoring.
"""
import argparse
import json
import sys

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scipy.stats import kendalltau


def _labels(ids, count, name):
    if ids is None:
        return [f"{name}_{i}" for i in range(count)]
    if not isinstance(ids, (list, tuple)) or len(ids) != count:
        raise ValueError(f"{name}_ids must identify every {name} in order")
    if not all(isinstance(i, str) and i.strip() for i in ids) or len(set(ids)) != count:
        raise ValueError(f"{name}_ids must be unique nonempty strings")
    return list(ids)


def _connected(observed):
    """Check that comparisons are linked by shared observed items."""
    reached = np.zeros(observed.shape[0], dtype=bool)
    reached[0] = True
    while True:
        shared = observed[reached].any(axis=0)
        linked = observed[:, shared].any(axis=1)
        if np.array_equal(reached, linked):
            return bool(linked.all())
        reached = linked


def _fit(scores, observed, two_pl):
    m, n = scores.shape
    filled = np.where(observed, scores, 0.0)

    def objective(params):
        theta, b, log_a = np.split(params, [m, m + n])
        a = np.exp(log_a) if two_pl else np.ones(n)
        logits = (theta[:, None] - b) * a
        losses = np.logaddexp(0.0, logits) - filled * logits
        # theta ~ N(0,1), b ~ N(0,4), log(a) ~ N(0,0.25).
        value = losses[observed].sum() + theta @ theta / 2 + b @ b / 8
        residual = np.where(observed, expit(logits) - filled, 0.0)
        slope_residual = residual * a
        grad = [theta + slope_residual.sum(axis=1), b / 4 - slope_residual.sum(axis=0)]
        if two_pl:
            value += 2 * (log_a @ log_a)
            grad.append((residual * logits).sum(axis=0) + 4 * log_a)
        return value, np.concatenate(grad)

    initial = np.zeros(m + n + (n if two_pl else 0))
    result = minimize(objective, initial, jac=True, method="L-BFGS-B",
                      options={"ftol": 1e-13, "gtol": 1e-7, "maxiter": 2000})
    if not result.success or not np.isfinite(result.fun) or not np.isfinite(result.x).all():
        return {"irt_eligible": False, "reason": f"MAP optimization failed: {result.message}"}
    theta, b, log_a = np.split(result.x, [m, m + n])
    a = np.exp(log_a) if two_pl else np.ones(n)
    return {"theta": theta, "a": a, "b": b, "negative_log_posterior": float(result.fun)}


def _item_rest(scores, observed):
    """Corrected point-biserial for binary cells, Pearson for cell means."""
    row_counts = observed.sum(axis=1)
    row_totals = np.nansum(scores, axis=1)
    correlations = []
    for i in range(scores.shape[1]):
        usable = observed[:, i] & (row_counts > 1)
        item = scores[usable, i]
        rest = (row_totals[usable] - item) / (row_counts[usable] - 1)
        if len(item) < 2 or np.ptp(item) < 1e-12 or np.ptp(rest) < 1e-12:
            correlations.append(None)
        else:
            correlations.append(float(np.corrcoef(item, rest)[0, 1]))
    return correlations


def _diagnostics(scores, observed, fit, model_ids, item_ids, top_k):
    theta, a, b = fit["theta"], fit["a"], fit["b"]
    quartile = np.quantile(theta, 0.75)
    lower, upper = theta.min(), theta.max()

    def information_mass(lo, hi):
        # The antiderivative of a^2 * P * (1-P) is a * P.
        return np.sum(a * (expit(a * (hi - b)) - expit(a * (lo - b))))

    mass = information_mass(lower, upper)
    fir = float(information_mass(quartile, upper) / mass) if upper - lower > 1e-10 and mass > 0 else None
    top_mean = float(np.mean(theta[theta >= quartile]))
    logits = a * (theta[:, None] - b)
    information = a**2 * expit(logits) * expit(-logits)
    se = 1 / np.sqrt(1 + np.sum(information * observed, axis=1))
    # Round optimizer noise for ties only. The predeclared input order breaks
    # ties at K, and top_model_ids makes that selection auditable.
    order = np.argsort(-np.round(theta, 9), kind="stable")[:top_k]
    left, right = np.triu_indices(len(order), k=1)
    m1, m2 = order[left], order[right]
    overlap = np.abs(theta[m1] - theta[m2]) < 1.96 * np.hypot(se[m1], se[m2])
    p_item = np.nanmean(scores, axis=0)
    probe = _item_rest(scores, observed)
    return {
        "theta": theta.tolist(), "a": a.tolist(), "b": b.tolist(), "se": se.tolist(),
        "negative_log_posterior": fit["negative_log_posterior"],
        "fir": fir, "frontier_band": [float(quartile), float(upper)],
        "top_band_mean_theta": top_mean, "ceiling_saturation": (
            bool(fir < 0.15 and top_mean > np.median(b) + 1.5) if fir is not None else None
        ),
        "n_eff_items": int(np.count_nonzero((p_item > 0) & (p_item < 1) & (a >= 0.3))),
        "item_rest_correlations": probe,
        "negative_discrimination_items": [i for i, r in zip(item_ids, probe) if r is not None and r < 0],
        "top_model_ids": [model_ids[i] for i in order],
        "rir": float(overlap.mean()), "rir_pairs": len(overlap),
        "rir_indistinguishable_pairs": int(overlap.sum()),
    }


def fit_irt(responses, *, model_ids=None, item_ids=None, top_k=5):
    """Fit a model-by-item binary panel or a model-by-item-by-attempt tensor.

    Values are 0, 1, or null (NaN for Python input). Dimensions with no complete
    model-item cell, disconnected panels, and undersized panels abstain before
    fitting. Real-valued progress scores are invalid. A flat ability band has
    undefined FIR and ceiling flag (JSON null). Positive discrimination
    parameters are supplemented by an unrestricted corrected item-rest probe.
    """
    raw = np.asarray(responses)
    if raw.ndim not in (2, 3) or raw.ndim == 3 and raw.shape[2] == 0:
        raise ValueError("responses must be a rectangular M x N or M x N x R array with R >= 1")
    if raw.dtype.kind not in "biufO" or (raw.dtype.kind == "O" and any(
        v is not None and not isinstance(v, (int, float, bool, np.integer, np.floating, np.bool_))
        for v in raw.flat
    )):
        raise ValueError("responses must contain numeric binary outcomes or null")
    raw = raw.astype(float)
    if not np.all(np.isnan(raw) | (raw == 0) | (raw == 1)):
        raise ValueError("responses must contain binary outcomes or null")
    if isinstance(top_k, bool) or not isinstance(top_k, (int, np.integer)) or top_k < 2:
        raise ValueError("top_k must be an integer >= 2")

    m, n = raw.shape[:2]
    model_ids = _labels(model_ids, m, "model")
    item_ids = _labels(item_ids, n, "item")
    scores = raw.mean(axis=2) if raw.ndim == 3 else raw
    observed = ~np.isnan(scores)
    repeats = raw.shape[2] if raw.ndim == 3 else 1
    meta = {"n_models": m, "n_items": n, "n_attempts": repeats, "n_observed_cells": int(observed.sum()),
            "n_excluded_cells": int(observed.size - observed.sum())}

    def abstain(reason):
        return {**meta, "irt_eligible": False, "reason": reason}

    if m < 10 or n < 15:
        return abstain("requires at least 10 models and 15 items")
    if not observed.any(axis=0).all() or not observed.any(axis=1).all():
        return abstain("every supplied model and item needs at least one complete response cell")
    if not _connected(observed):
        return abstain("disconnected panel: models cannot be linked through shared observed items")
    if np.ptp(scores[observed]) == 0:
        return abstain("all observed model-item responses have the same value")

    two_pl = m >= 20 and n >= 25
    fit = _fit(scores, observed, two_pl)
    if "reason" in fit:
        return abstain(fit["reason"])
    primary = _diagnostics(scores, observed, fit, model_ids, item_ids, top_k)
    result = {**meta, "irt_eligible": True, "model": "2PL" if two_pl else "1PL",
              "model_ids": model_ids, "item_ids": item_ids, **primary, "reliability_shift": None}
    if repeats > 1:
        consistent = np.where(observed, np.all(raw == 1, axis=2).astype(float), np.nan)
        if np.ptp(consistent[observed]) == 0:
            result["reliability_shift"] = {"available": False, "reason": "constant all-R responses"}
            return result
        all_fit = _fit(consistent, observed, two_pl)
        if "reason" in all_fit:
            result["reliability_shift"] = {"available": False, "reason": all_fit["reason"]}
            return result
        mean_rank_values = np.round(fit["theta"], 9)
        all_rank_values = np.round(all_fit["theta"], 9)
        tau = None
        if np.ptp(mean_rank_values) > 0 and np.ptp(all_rank_values) > 0:
            tau = float(kendalltau(mean_rank_values, all_rank_values, variant="b").statistic)
        leader = int(np.argmax(mean_rank_values))
        result["reliability_shift"] = {
            "available": True, "kendall_tau": tau, "top_model_id": model_ids[leader],
            "delta_theta_rel": float(all_fit["theta"][leader] - fit["theta"][leader]),
            "all_r": _diagnostics(consistent, observed, all_fit, model_ids, item_ids, top_k),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", help="JSON object with responses and optional model_ids, item_ids, top_k (- for stdin)")
    args = parser.parse_args()
    try:
        if args.input == "-":
            data = json.load(sys.stdin)
        else:
            with open(args.input, encoding="utf-8") as source:
                data = json.load(source)
        result = fit_irt(**data)
    except (TypeError, ValueError, OSError) as exc:
        parser.exit(2, f"IRT input error: {exc}\n")
    print(json.dumps(result, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
