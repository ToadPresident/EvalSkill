"""Pilot-only decision study for estimating average system-pair gaps.

The planning target is a separate finite panel. Its systems are fixed and
each pair has equal weight. The pilot must represent the same task and facet
population. Scores are normalized to a unit scale. See references/design-study.md.
"""
from math import sqrt
import numpy as np


def _check_menu(design, target_tasks, target_depth, budget, setup, unit):
    if design not in ("nested", "crossed"):
        raise ValueError("Specify nested runs or crossed judges")
    for key, value, minimum in (("target_tasks", target_tasks, 2), ("target_depth", target_depth, 1),
                                ("budget", budget, 1), ("unit", unit, 1), ("setup", setup, 0)):
        if type(value) is not int or not minimum <= value <= 10**12:
            raise ValueError(f"{key} must be an integer from {minimum} to 10^12")
    if budget < 2 * (setup + unit):
        raise ValueError("Budget cannot cover two tasks per system")
    if min(target_depth, (budget // 2 - setup) // unit) > 10000:
        raise ValueError("Menu would exceed 10000 depths. Specify a practical available depth.")


def budget_only(design, target_tasks, target_depth, budget, setup, unit):
    """A weak optimum for every nonnegative component vector, or None.

    For a nested design the two loss coefficients decrease with n and n*k.
    For crossed judges the additional judge coefficient decreases with k.
    A common maximizer is sufficient and necessary for a universal optimum
    when the component vectors are allowed to vary freely. This does not
    estimate the error or optimize an unbalanced design.
    """
    _check_menu(design, target_tasks, target_depth, budget, setup, unit)
    limit = min(target_depth, (budget // 2 - setup) // unit)
    n = min(target_tasks, budget // (setup + unit))
    k = min(limit, (budget // n - setup) // unit)
    if design == "crossed":
        if k < limit:
            return None
    elif any(min(target_tasks, budget // (setup + d * unit)) * d > n*k
             for d in range(k+1, limit+1)):
        return None
    return dict(n=n, k=k, cost=n*(setup + k*unit))


def _check(scores, design, target_tasks, target_depth, budget, setup, unit):
    _check_menu(design, target_tasks, target_depth, budget, setup, unit)
    if np.ma.isMaskedArray(scores) and np.ma.getmaskarray(scores).any():
        raise ValueError("Do not drop masked pilot outcomes")
    x = np.asarray(scores)
    if x.dtype.kind not in "iuf" or x.ndim != 3 or min(x.shape) < 2:
        raise ValueError("Need >=2 systems, >=2 pilot items, >=2 runs or judges")
    if not np.all((x >= 0) & (x <= 1)):
        raise ValueError("Pilot scores must be finite and in [0,1]")
    return x.astype(np.float64, copy=False)


def _components(x, design):
    """Average mean squares over all fixed system contrasts, then truncate.

    The mean squared difference over unordered system pairs equals twice
    the sample variance across systems. Center before summing to avoid a
    materialized systems^2 x tasks x repeats tensor.
    """
    _, p, q = x.shape
    means = x.mean(axis=2)
    rows = means - means.mean(axis=1, keepdims=True)
    row_ms = float(2 * np.var(rows, axis=0, ddof=1).sum() / (p - 1))
    if design == "nested":
        # Each side draws its own attempts. No matching by seed or position.
        noise = float(2 * np.var(x, axis=2, ddof=1).mean())
        raw = dict(task=row_ms - noise / q, run=noise)
        naive = dict(task=row_ms, run=noise)
    else:
        centered = x - means[:, :, None]
        columns = centered.mean(axis=1)
        col_ms = float(2 * np.var(columns, axis=0, ddof=1).sum() / (q - 1))
        residue = centered - columns[:, None, :]
        noise = float(2 * np.var(residue, axis=0, ddof=1).sum() / ((p - 1) * (q - 1)))
        raw = dict(task=row_ms - noise / q, judge=col_ms - noise / p, interaction=noise)
        naive = dict(task=row_ms, judge=col_ms, interaction=0.0)
    # Identical normalized contrasts may differ by floating-point roundoff.
    # Preserve raw estimates for audit but suppress sub-resolution variance.
    floor = float(64 * np.finfo(float).eps) ** 2
    return raw, {key: value if value > floor else 0. for key, value in raw.items()}, naive


def _risk(component, n, k, tasks, depth):
    # Expected squared error against the full *finite* panel of T x R.
    # A random task effect is shared within row, a judge effect within column.
    return (component["task"] * (1 / n - 1 / tasks)
            + component.get("judge", 0.) * (1 / k - 1 / depth)
            + (component.get("run", 0.) + component.get("interaction", 0.))
            * (1 / (n * k) - 1 / (tasks * depth)))


def _best(rows, field):
    # Rounding only defines a tie for identical theoretical risks at float precision.
    return min(rows, key=lambda r: (round(r[field], 15), -r["n"], r["cost"], r["k"]))


def _leave_one(x, axis, design, candidates, selected, tasks, depth):
    """Remove each pilot task or common judge once, holding the target and menu fixed.

    A change is relative to the full pilot's deterministic choice. Record ties
    and zero-variation fallbacks separately so agreement cannot hide either.
    """
    size = x.shape[axis]
    if size <= 2:
        return dict(status="too_few", total=size)
    # Bound both array scans and menu searches. Never present a partial
    # sequence of deletions as a complete check.
    if size * x.size > 10_000_000 or size * len(candidates) > 250_000:
        return dict(status="work_limit", total=size)
    counts = {}
    ties = flat = 0
    for i in range(size):
        _, components, _ = _components(np.delete(x, i, axis=axis), design)
        losses = [round(_risk(components, c["n"], c["k"], tasks, depth), 15)
                  for c in candidates]
        # The menu is in increasing k, hence nonincreasing n. At equal n,
        # lower k also costs less. The first minimum matches _best.
        minimum = min(losses)
        key = losses.index(minimum)
        counts[key] = counts.get(key, 0) + 1
        if not any(components.values()):
            flat += 1
        elif losses.count(minimum) > 1:
            ties += 1
    choices = [dict(n=candidates[i]["n"], k=candidates[i]["k"], count=counts[i])
               for i in sorted(counts)]
    changed = sum(c["count"] for c in choices if c["k"] != selected["k"])
    return dict(status="checked", total=size, changed=changed, tied=ties,
                no_variation=flat, choices=choices)


def plan(scores, design, target_tasks, target_depth, budget, setup, unit):
    """Choose once using ONLY pilot observations and future design parameters.

    The budget is for the new study and applies separately to each system.
    Each k has a weakly dominating largest affordable n. At least two items
    are required to leave a task contrast. Pilot overhead is charged separately.
    """
    x = _check(scores, design, target_tasks, target_depth, budget, setup, unit)
    m, p, q = x.shape
    raw, components, naive = _components(x, design)
    candidates = []
    for k in range(1, min(target_depth, (budget // 2 - setup) // unit) + 1):
        n = min(target_tasks, budget // (setup + unit * k))
        risk = _risk(components, n, k, target_tasks, target_depth)
        candidates.append(dict(n=n, k=k, cost=n * (setup + unit * k),
                               predicted_mse=risk, predicted_rmse=sqrt(risk),
                               naive_mse=_risk(naive, n, k, target_tasks, target_depth)))
    selected = _best(candidates, "predicted_mse")
    fallback = not any(components.values())
    paid = budget + p*(setup+unit*q)
    alternatives = []
    for k in (1, 2):
        n = min(target_tasks, paid // (setup + k * unit))
        if n >= 2 and k <= target_depth:
            alternatives.append(dict(n=n, k=k, cost=n*(setup + k*unit)))
    tied = [c["k"] for c in candidates if round(c["predicted_mse"],15) == round(selected["predicted_mse"],15)]
    checks = {"task": _leave_one(x, 1, design, candidates, selected, target_tasks, target_depth)}
    if design == "crossed":
        checks["judge"] = _leave_one(x, 2, design, candidates, selected, target_tasks, target_depth)
    return dict(design=design, target_tasks=target_tasks, target_depth=target_depth,
                systems=m, pairs=m * (m-1) // 2, pilot_tasks=p, pilot_depth=q,
                pilot_cost=p * (setup + unit*q), cost_with_pilot=p*(setup+unit*q)+selected["cost"],
                objective="mean_squared_pair_gap_error", raw_components=raw,
                components=components,
                clipped=[key for key, v in raw.items() if v < -(64 * np.finfo(float).eps)**2],
                same_projected_loss_depths=tied, fixed_without_pilot=alternatives,
                leave_one=checks,
                budget_only=budget_only(design, target_tasks, target_depth, budget, setup, unit),
                status="no_pilot_variation" if fallback else "projected",
                selected=selected, naive_selected=_best(candidates, "naive_mse"),
                candidates=candidates)
