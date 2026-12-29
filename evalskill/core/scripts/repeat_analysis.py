"""Equal-item, matched comparisons of recorded binary trials, using only the standard library.

The caller supplies records from a passed, single-condition measurement_tools.inspect
audit and handles the synthetic-data gate. No trial pairing across systems is assumed.
"""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from math import ceil, comb, fsum, inf, nextafter, sqrt
import random


_CHOICES = {
    "metric": ("single", "any", "all", "first_all"),
    "missing": ("exclude", "failure", "bounds"),
    "stopping": ("fixed", "outcome_dependent"),
    "order": ("none", "trial_numeric"),
}
_FIELDS = set(_CHOICES) | {"left", "right", "k"}
_MAX_BOOTSTRAP_BLOCKS = 20_000_000


def _validate(profile, request, draws, seed):
    if not isinstance(request, dict) or set(request) != _FIELDS:
        raise ValueError("Repeat request requires exactly " + ", ".join(sorted(_FIELDS)))
    for key, values in _CHOICES.items():
        if request[key] not in values:
            raise ValueError(f"{key} must be one of {', '.join(values)}")
    for name in ("left", "right"):
        label = request[name]
        if not isinstance(label, str) or not label.strip() or label.strip() != label:
            raise ValueError(f"{name} must be a nonempty, trimmed system ID")
    if request["left"] == request["right"]:
        raise ValueError("Specify two distinct systems")
    if type(request["k"]) is not int or request["k"] < 1:
        raise ValueError("k must be a positive integer")
    if request["metric"] == "single" and request["k"] != 1:
        raise ValueError("single uses k=1")
    if type(draws) is not int or not 100 <= draws <= 100000 or type(seed) is not int:
        raise ValueError("Use 100 to 100000 bootstrap draws and an integer seed")
    if profile.get("score_scale", {}).get("kind") != "binary":
        raise ValueError("Repeat analysis requires a binary score scale")
    sampling = profile.get("resampling", {"unit": "none"})
    if sampling.get("unit") not in ("none", "item", "cluster"):
        raise ValueError("Unknown resampling unit")
    if sampling["unit"] != "none" and not str(sampling.get("justification") or "").strip():
        raise ValueError("Declare a resampling justification")
    if sampling["unit"] == "cluster" and not profile["columns"].get("cluster"):
        raise ValueError("Cluster resampling requires columns.cluster")
    return sampling


def _group(records, profile, systems):
    cells = {name: defaultdict(dict) for name in systems}
    clusters = {}
    versions, conditions = set(), set()
    for row in records:
        versions.add(row["version"])
        conditions.add(row["condition"])
        if row["system"] not in cells:
            continue
        item, trial, score = row["item"], row["trial"], row["score"]
        group = cells[row["system"]][item]
        if trial in group:
            raise ValueError("Duplicate system, item and trial")
        if score not in (0, 1, None):
            raise ValueError("Expected binary or explicitly ungraded records")
        group[trial] = score
        if clusters.setdefault(item, row["cluster"]) != row["cluster"]:
            raise ValueError("Inconsistent cluster for paired item")
    if len(versions) > 1 or len(conditions) > 1:
        raise ValueError("Filter one condition and version before comparing systems")
    if versions and versions != {profile["benchmark"]["version"]}:
        raise ValueError("Records differ from the declared version")
    if conditions and "condition" in profile and conditions != {profile["condition"]}:
        raise ValueError("Records differ from the declared condition")
    inventory = profile.get("item_inventory", {}).get("ids")
    if inventory is not None and not set(clusters).issubset(inventory):
        raise ValueError("Observed items outside the declared inventory")
    return cells, clusters, sorted(inventory if inventory is not None else clusters)


def _coverage(groups):
    graded = [sum(value is not None for value in cell.values()) for cell in groups.values()]
    attempted = sum(len(cell) for cell in groups.values())
    depths = [len(cell) for cell in groups.values()]
    return {"attempted_items": len(groups), "graded_items": sum(n > 0 for n in graded),
            "min_attempts": min(depths, default=0), "max_attempts": max(depths, default=0),
            "attempted_trials": attempted, "graded_trials": sum(graded),
            "ungraded_trials": attempted - sum(graded)}


def _proportion(successes, n, k, metric):
    # Count feasible subsets directly. For 'any', avoid floating-point cancellation.
    if min(k, n - k) > 4096:
        raise ValueError("Subset calculation exceeds the supported combination size")
    total = comb(n, k)
    count = total - comb(n - successes, k) if metric == "any" else comb(successes, k)
    return Fraction(count, total)


def _blocked(profile, request):
    if request["metric"] == "first_all":
        if request["order"] != "trial_numeric" or not profile["columns"].get("trial"):
            return "first_all requires declared trial_numeric order and a trial column"
    elif request["stopping"] == "outcome_dependent":
        return "Outcome-dependent stopping does not support random subsets as fixed-budget estimates"
    return None


def _eligible(trials, request):
    """Return eligible attempts and a reason when the requested k cannot be met."""
    if not trials:
        return [], "unmatched"
    if request["metric"] == "first_all":
        # A missing grade in the prefix cannot be replaced by a later attempt.
        if any(not t.isascii() or not t.isdecimal() for t in trials):
            raise ValueError("trial_numeric requires nonnegative integer trial IDs")
        if len(set(map(int, trials))) != len(trials):
            raise ValueError("Numeric trial IDs tie within an item")
        values = [trials[t] for t in sorted(trials, key=int)]
        if request["missing"] == "exclude" and None in values:
            return values[:values.index(None)], "ungraded_prefix"
    else:
        values = list(trials.values())
        if request["missing"] == "exclude":
            values = [x for x in values if x is not None]
    return values, "insufficient_k"


def feasible_k(records, profile, request):
    """Find the largest comparison depths for any paired overlap and for full coverage."""
    if not isinstance(request, dict) or set(request) != _FIELDS - {"k"}:
        raise ValueError("Supply a complete request without k")
    _validate(profile, {**request, "k": 1}, 2000, 17)
    cells, _, items = _group(records, profile, [request["left"], request["right"]])
    depths = []
    if not _blocked(profile, request):
        for item in items:
            depth = min(len(_eligible(group.get(item), request)[0]) for group in cells.values())
            depths.append(min(depth, 1) if request["metric"] == "single" else depth)
    return {"max_common_k": max(depths, default=0), "max_full_coverage_k": min(depths, default=0),
            "total_items": len(items)}


def _cell(trials, request):
    values, reason = _eligible(trials, request)
    metric, k = request["metric"], request["k"]
    if len(values) < k:
        return None, reason
    if metric == "first_all":
        values = values[:k]
    n = len(values)
    successes = values.count(1)
    # Every supported outcome is monotone in each unknown binary grade.
    high = successes + (values.count(None) if request["missing"] == "bounds" else 0)
    return [_proportion(s, n, k, metric) for s in (successes, high)], n


def _tail_check(sample):
    """Probe each percentile at nearby ranks. This is a computation diagnostic."""
    size = len(sample)
    tails = []
    for p in (.025, .975):
        rank = (size - 1) * p
        # Approximate two binomial rank standard deviations, clipped at the edges.
        radius = 2 * sqrt(size * p * (1 - p))
        lo = sample[max(0, int(rank - radius))]
        hi = sample[min(size - 1, ceil(rank + radius))]
        tails.append([lo, hi])
    return {"endpoint_ranges": tails,
            "zero_sensitive": any(lo != hi and lo <= 0 <= hi for lo, hi in tails),
            "degenerate": sample[0] == sample[-1]}


def _interval(result, unit, draws, seed):
    if result["status"] != "computed":
        return "No point-identified paired difference to resample"
    if unit == "none":
        return "No resampling unit declared"
    if result["stopping"] != "fixed":
        return "Outcome-dependent stopping permits observed prefix descriptions only"
    groups = defaultdict(list)
    for row in result["per_item"]:
        groups[row[unit]].append(row["left"][0] - row["right"][0])
    n = result["resampling_units"] = len(groups)
    if n < 2:
        return "Fewer than two independent resampling units"
    if n * draws > _MAX_BOOTSTRAP_BLOCKS:
        return "Bootstrap work limit exceeded. Reduce draws or use a dedicated analysis."
    # Each sampled cluster contributes all its items. Recompute the denominator
    # on every draw to preserve equal item weights for unequal cluster sizes.
    blocks = [(fsum(groups[key]), len(groups[key])) for key in sorted(groups)]
    rng = random.Random(seed)
    sample = []
    for _ in range(draws):
        selected = rng.choices(blocks, k=n)
        sample.append(fsum(v for v, _ in selected) / sum(m for _, m in selected))
    sample.sort()

    def percentile(p):
        x = p * (draws - 1)
        lo = int(x)
        return sample[lo] + (x - lo) * (sample[lo+1] - sample[lo])

    result["percentile_95_interval"] = [percentile(.025), percentile(.975)]
    result["bootstrap_precision"] = _tail_check(sample)
    return "Paired bootstrap over declared units, conditional on the recorded within-item trials"


def _endpoints(pair):
    """Keep an unresolved interval distinct from a point even at float precision."""
    low, high = pair
    a, b = float(low), float(high)
    if low != high and a == b:
        if a > low:
            a = nextafter(a, -inf)
        if b < high:
            b = nextafter(b, inf)
    return [a, b]


def compare(records, profile, request, draws=2000, seed=17):
    """Compare left minus right over common eligible items within one audited panel.

    'single' averages item means. 'all' and 'any' average over unordered subsets
    of k different attempts per item. 'first_all' uses the declared numeric order.
    Missing policies apply only to recorded attempts, never to absent tasks.
    """
    sampling = _validate(profile, request, draws, seed)
    sides = ("left", "right")
    cells, clusters, items = _group(records, profile, [request[side] for side in sides])
    coverage = {side: _coverage(cells[request[side]]) for side in sides}
    coverage.update(total_items=len(items), common_items=0, excluded_items=[],
                    basis="declared_item_inventory" if "item_inventory" in profile else "pair_observed_union")
    blocked = _blocked(profile, request)
    rows = []
    for item in items:
        row = {"item": item, "cluster": clusters.get(item)}
        reasons = []
        if blocked:
            reasons.append(blocked)
        else:
            for side in sides:
                trials = cells[request[side]].get(item)
                interval, detail = _cell(trials, request)
                if interval is None:
                    reasons.append(f"{side}:{detail}")
                else:
                    row[side] = interval
                    row[side+"_trials"] = detail
                    row[side+"_attempted_trials"] = len(trials)
                    row[side+"_graded_trials"] = sum(x is not None for x in trials.values())
        if reasons:
            coverage["excluded_items"].append({"item": item, "reasons": reasons})
        else:
            rows.append(row)
    coverage["common_items"] = len(rows)
    bounds = {"left": None, "right": None, "difference_left_minus_right": None}
    limits = [
        "Equal weight per common eligible item. Excluded items do not enter either system mean.",
        "Recorded attempts only. No deployment probability or score on unseen tasks is established.",
        "Missing-grade bounds are feasible ranges, separate from sampling intervals.",
        "Intervals hold trials fixed and are unadjusted for multiple comparisons. Zero width does not prove certainty.",
    ]
    if request["stopping"] == "outcome_dependent":
        limits.append("Only observed prefixes reaching k are described. Their selection may depend on prior outcomes.")
    result = {**request, "coverage": coverage, "per_item": rows, "bounds": bounds,
              "left_value": None, "right_value": None, "difference_left_minus_right": None,
              "percentile_95_interval": None, "resampling_units": 0,
              "bootstrap": {**sampling, "draws": draws, "seed": seed}, "limits": limits,
              "status": "unavailable", "reason": blocked or "No common eligible items"}
    if rows:
        # Resolve equality and identification before rounding. For example,
        # three item differences 1/3, 2/3 and -1 must give an exact tie.
        for side in sides:
            lo, hi = bounds[side] = [sum(row[side][j] for row in rows) / len(rows) for j in (0, 1)]
            if lo == hi:
                result[side+"_value"] = float(lo)
        # The two systems' unknown grades can be completed independently.
        low, high = bounds["difference_left_minus_right"] = [
            bounds["left"][j] - bounds["right"][1-j] for j in (0, 1)]
        if low == high:
            result.update(status="computed", reason=None, difference_left_minus_right=float(low))
        else:
            result.update(status="bounded", reason="Unknown grades allow multiple completions")
            if float(low) == float(high):
                limits.append("The gap endpoints differ below the displayed numeric precision.")
        for key in bounds:
            bounds[key] = _endpoints(bounds[key])
    result["interval_status"] = _interval(result, sampling["unit"], draws, seed)
    for row in rows:
        for side in sides:
            row[side] = _endpoints(row[side])
    return result
