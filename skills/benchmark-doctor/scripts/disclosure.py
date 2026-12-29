"""Exact finite-record comparisons from progressively richer aggregate releases.

Inputs attest to the same T equally weighted tasks, fixed within-system depth,
binary scores and no missing grades. This module cannot check those declarations
against the original logs. A histogram is indexed by successes per task. Optional
sparse joint rows [s_left, s_right, count] preserve the paired counts, not time.
"""
from collections import Counter
from decimal import Decimal, localcontext
from fractions import Fraction
from math import comb, inf, nextafter
from typing import NamedTuple


class _Side(NamedTuple):
    public: dict
    lower: Fraction
    upper: Fraction
    score_hist: dict | None


def _integer(n, field, minimum=0, maximum=None):
    if type(n) is not int or n < minimum or (maximum is not None and n > maximum):
        raise ValueError(f"{field} must be an integer in range")
    return n


def _read(data, names):
    if not isinstance(data, dict) or set(data) - {"tasks", "systems", "joint", "joint_order"}:
        raise ValueError("Unexpected aggregate fields")
    tasks = _integer(data.get("tasks"), "tasks", 1)
    systems = data.get("systems")
    if not isinstance(systems, dict) or set(systems) != set(names):
        raise ValueError("systems must match the two requested IDs")
    margins = []
    for name in names:
        raw = systems[name]
        if not isinstance(raw, dict) or set(raw) - {"repeats", "successes", "histogram"}:
            raise ValueError(f"Unexpected aggregate fields for {name}")
        n = _integer(raw.get("repeats"), "repeats (maximum 1024)", 1, 1024)
        s = _integer(raw.get("successes"), "successes", 0, tasks * n)
        hist = None
        if "histogram" in raw:
            h = raw["histogram"]
            if not isinstance(h, list) or len(h) != n + 1:
                raise ValueError("histogram must give task counts at 0 through repeats successes")
            hist = {i: freq for i, freq in enumerate(h) if _integer(freq, "histogram frequency")}
            if sum(hist.values()) != tasks or sum(i * freq for i, freq in hist.items()) != s:
                raise ValueError("histogram disagrees with tasks or successes")
        margins.append((n, s, hist))
    if "joint" not in data and "joint_order" not in data:
        return tasks, margins, None
    joint = data.get("joint")
    if not isinstance(joint, list) or data.get("joint_order") != names:
        raise ValueError("Provide joint rows and joint_order matching [left, right]")
    observed = [Counter(), Counter()]
    seen = set()
    for row in joint:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("Each joint row needs [left successes, right successes, frequency]")
        freq = _integer(row[2], "joint frequency", 1)
        for i, (n, _, _) in enumerate(margins):
            observed[i][_integer(row[i], "joint successes", 0, n)] += freq
        if tuple(row[:2]) in seen:
            raise ValueError("Duplicate joint cell")
        seen.add(tuple(row[:2]))
    for i, (n, s, hist) in enumerate(margins):
        h = observed[i]
        if (sum(h.values()) != tasks or sum(c * f for c, f in h.items()) != s
                or (hist is not None and h != hist)):
            raise ValueError("joint disagrees with the declared margins")
        margins[i] = (n, s, dict(sorted(h.items())))
    return tasks, margins, joint


def _range(lo, hi, convert=float):
    a, b = convert(lo), convert(hi)
    # Distinct rational endpoints can round to the same binary float.
    if lo != hi and a == b:
        if (Fraction(a)**2 if convert is _root else a) > lo:
            a = nextafter(a, -inf)
        if (Fraction(b)**2 if convert is _root else b) < hi:
            b = nextafter(b, inf)
    return {"lower": a, "upper": b, "value": a if lo == hi else None}


def _root(v):
    # A representable standard error may have an unrepresentably small variance.
    with localcontext() as ctx:
        ctx.prec = 45
        return float((Decimal(v.numerator) / Decimal(v.denominator)).sqrt())


def _score(s, n, k, metric, early=False):
    if metric == "first_all":
        # Put all failures first for the lower endpoint, all successes first for the upper.
        return Fraction(int(s >= k if early else s == n))
    if metric == "any":
        return 1 - Fraction(comb(n - s, k), comb(n, k))
    return Fraction(comb(s, k), comb(n, k))


def _spread(tasks, successes):
    q, r = divmod(successes, tasks)
    return {q: tasks - r, **({q + 1: r} if r else {})}


def _pack(tasks, successes, capacity):
    q, r = divmod(successes, capacity)
    parts = ((capacity, q), (r, int(r > 0)), (0, tasks - q - int(r > 0)))
    return dict(sorted((s, f) for s, f in parts if f))


def _side(name, tasks, margin, k, metric):
    n, successes, hist = margin
    # C(s,k) is discretely convex in s, while 1-C(n-s,k)/C(n,k) is concave.
    # Spreading as evenly as possible and packing into full tasks attain the extremes.
    spread, packed = _spread(tasks, successes), _pack(tasks, successes, n)
    if hist is not None:
        lo = hi = hist
    elif metric == "first_all":
        lo = spread
        hi = _pack(tasks, successes, k) if successes < k * tasks else spread
    elif metric == "any":
        lo, hi = packed, spread
    else:
        lo, hi = spread, packed
    low = sum(_score(s, n, k, metric) * f for s, f in lo.items()) / tasks
    high = sum(_score(s, n, k, metric, True) * f for s, f in hi.items()) / tasks
    witnesses = {}
    for key, h in (("lower", lo), ("upper", hi)):
        witnesses[key] = {"successes_frequency": [[s, f] for s, f in h.items()]}
        if metric == "first_all":
            witnesses[key]["successes_placed"] = "last" if key == "lower" else "first"
    side = dict(_range(low, high), system=name, repeats=n, successes=successes, witnesses=witnesses)
    # If the two extreme allocations coincide, totals alone determine the histogram.
    # A forced zero or one also fixes every task score even when counts vary.
    if hist is None and (packed == spread or low == high == 0 or low == high == 1):
        hist = spread
    return _Side(side, low, high, hist if low == high else None)


def _couple(a, b, reverse=False):
    """Pair ranks in blocks, avoiding allocation of one record per task."""
    left = iter(sorted(a.items()))
    right = iter(sorted(b.items(), reverse=reverse))
    i, u = next(left)
    j, v = next(right)
    rows = []
    remaining = sum(a.values())
    while remaining:
        freq = min(u, v)
        rows.append([i, j, freq])
        u, v = u - freq, v - freq
        remaining -= freq
        if not remaining:
            break
        if not u:
            i, u = next(left)
        if not v:
            j, v = next(right)
    return rows


def _precision(tasks, margins, hists, joint, k, metric):
    if tasks < 2 or None in hists:
        return None
    scores = [{s: _score(s, m[0], k, metric) for s in h} for m, h in zip(margins, hists)]

    def variance(rows):
        # Var(sample mean of paired differences), conditional on the within-task scores.
        first = second = Fraction(0)
        for i, j, freq in rows:
            d = scores[0][i] - scores[1][j]
            first += freq * d
            second += freq * d * d
        return (second - first * first / tasks) / (tasks * (tasks - 1))

    if joint is not None:
        v = variance(joint)
        return dict(_range(v, v, _root), method="observed_joint")
    # Marginal score functions are nondecreasing. The rearrangement inequality
    # maximizes covariance at aligned ranks and minimizes it at opposite ranks.
    same, opposite = _couple(*hists), _couple(*hists, reverse=True)
    return dict(_range(variance(same), variance(opposite), _root), method="compatible_pairings",
                witnesses={"lower": same, "upper": opposite})


def _ever(tasks, margins, joint):
    if joint is not None:
        both = sum(f for i, j, f in joint if i and j)
        either = sum(f for i, j, f in joint if i or j)
        return {"intersection": _range(both, both, int), "union": _range(either, either, int)}
    limits = []
    for n, s, hist in margins:
        if hist is None:
            limits.append(((s + n - 1) // n, min(tasks, s)))
        else:
            limits.append((tasks - hist.get(0, 0),) * 2)
    (a, b), (c, d) = limits
    return {"intersection": _range(max(0, a + c - tasks), min(b, d), int),
            "union": _range(max(a, c), min(tasks, b + d), int)}


def analyze(data, request):
    """Compute attainable endpoints, not confidence limits or future probabilities."""
    fields = {"left", "right", "metric", "k", "stopping", "missing", "order"}
    if not isinstance(request, dict) or set(request) != fields:
        raise ValueError("Expected a complete aggregate request with " + ", ".join(sorted(fields)))
    names = [request.get("left"), request.get("right")]
    if not all(isinstance(s, str) and s.strip() == s and s for s in names) or names[0] == names[1]:
        raise ValueError("Specify two distinct systems")
    metric = request.get("metric")
    if metric not in ("single", "any", "all", "first_all"):
        raise ValueError("Invalid metric")
    k = _integer(request.get("k"), "k", 1)
    if metric == "single" and k != 1:
        raise ValueError("single uses k=1")
    if (request.get("stopping") not in ("fixed", "outcome_dependent")
            or request.get("missing") not in ("exclude", "failure", "bounds")
            or request.get("order") not in ("none", "trial_numeric")):
        raise ValueError("Declare stopping, missing and order")
    tasks, margins, joint = _read(data, names)
    out = dict(tasks=tasks, status="unavailable", reason=None, left=None, right=None, difference=None,
               paired_se=None, ever_success=None, next_information=[], metric=metric, k=k)
    if request["stopping"] != "fixed":
        out["reason"] = "A fixed-depth comparison needs records unaffected by outcome-dependent stopping."
        out["next_information"].append("Supply fixed-depth runs or the complete stopping histories.")
        return out
    if any(k > n for n, _, _ in margins):
        out["reason"] = "k exceeds the recorded depth of at least one system."
        out["next_information"].append("Add trials to reach k per task or specify a smaller common k.")
        return out

    left, right = [_side(name, tasks, m, k, metric) for name, m in zip(names, margins)]
    lo, hi = left.lower - right.upper, left.upper - right.lower
    se = _precision(tasks, margins, [left.score_hist, right.score_hist], joint, k, metric)
    out.update(status="point" if lo == hi else "bounded", left=left.public, right=right.public,
               difference=_range(lo, hi), paired_se=se, ever_success=_ever(tasks, margins, joint),
               notes=["All tasks are common, equally weighted and fully graded by declaration.",
                      "Bounds describe compatible records. The gap is left minus right.",
                      "Paired SE uses independent tasks and holds the recorded trials fixed.",
                      "Ever-success counts use each system's entire recorded depth."])
    more = out["next_information"]
    if lo != hi:
        if metric == "first_all":
            more.append("Provide each system's count of tasks passing all first k trials, or ordered trials.")
        elif all(n == k for n, _, _ in margins):
            more.append("Provide the count of tasks meeting this success rule for each system.")
        else:
            more.append("For one k, request the count of k-trial subsets meeting the rule, summed across tasks. "
                        "For several k, supply each missing histogram of tasks by success count.")
    if tasks < 2:
        more.append("Paired SE needs at least two independent tasks.")
    elif se is None or se["value"] is None:
        if metric == "first_all" and lo != hi:
            more.append("For paired SE, supply the joint table of first-k pass indicators.")
        else:
            more.append("For paired SE, supply joint success counts or paired task-level records.")
    if any(x["value"] is None for x in out["ever_success"].values()):
        more.append("For overlap, supply the two-by-two joint table of ever-passed indicators.")
    return out
