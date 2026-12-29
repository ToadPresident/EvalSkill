"""Compare timely passing submissions with passing states in one recorded panel.

The caller must supply one condition and scoring protocol. Each trial records
the grade of the state at the specified stop. A submission refers to that same
artifact. A prefix needs its own grade, never a grade copied from a later step.
An over-cap record can establish late delivery but supplies no at-cap grade.
Independent denotes execution under this cap, not statistical independence.
"""
from collections import defaultdict
from fractions import Fraction


_SIDES = ("left", "right")
_ENDPOINTS = ("delivery", "state", "undelivered")
_REQUEST = {"kind", "left", "right", "cap", "missing"}
_FIELDS = {"system", "item", "trial", "cap", "submitted", "steps", "score", "independent"}


def _identifier(value):
    if not isinstance(value, str) or not value or value != value.strip() or not value.isprintable():
        raise ValueError("Expected a nonempty, printable, trimmed identifier")
    return value


def _read(rows, request):
    if not isinstance(request, dict) or set(request) != _REQUEST or request["kind"] != "budget":
        raise ValueError("Expected a budget request with " + ", ".join(sorted(_REQUEST)))
    sides = {_identifier(request[k]): k for k in _SIDES}
    if len(sides) != 2:
        raise ValueError("Specify two distinct systems")
    if type(request["cap"]) is not int or request["cap"] < 1:
        raise ValueError("Expected a positive integer cap")
    if request["missing"] not in ("failure", "bounds"):
        raise ValueError("Use failure or bounds for missing outcomes")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty list of budget rows")
    data = {side: defaultdict(dict) for side in _SIDES}
    modes = set()
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != _FIELDS:
            raise ValueError(f"Row {i} needs " + ", ".join(sorted(_FIELDS)))
        side = sides.get(_identifier(row["system"]))
        if side is None:
            raise ValueError(f"Row {i} belongs to an unrequested system")
        item, trial = _identifier(row["item"]), _identifier(row["trial"])
        if trial in data[side][item]:
            raise ValueError(f"Duplicate (system, item, trial) at row {i}")
        if type(row["cap"]) is not int or row["cap"] != request["cap"]:
            raise ValueError(f"Row {i} does not record the requested cap")
        if type(row["independent"]) is not bool:
            raise ValueError(f"Row {i} needs a boolean independent flag")
        modes.add(row["independent"])
        if len(modes) > 1:
            raise ValueError("Separate capped executions from recorded prefixes")
        steps, score, submitted = row["steps"], row["score"], row["submitted"]
        if submitted is not None and type(submitted) is not bool:
            raise ValueError(f"Row {i} needs a boolean or null submitted flag")
        if steps is not None and (type(steps) is not int or steps < 0):
            raise ValueError(f"Row {i} needs nonnegative integer steps or null")
        if score is not None and (type(score) is not int or score not in (0, 1)):
            raise ValueError(f"Row {i} needs an integer binary score or null")
        if steps is not None and steps > request["cap"] and score is not None:
            raise ValueError(f"Row {i} exceeds the cap. Use null for score or supply an at-cap record.")
        data[side][item][trial] = row
    return data, modes.pop()


def _split(row):
    """Partition a passing state into delivered and undelivered at the slot level."""
    score, steps = row["score"], row["steps"]
    if score == 0:
        return 0, 0
    if row["submitted"] is False or (steps is not None and steps > row["cap"]):
        return 0, score
    if row["submitted"] is True and steps is not None:
        return score, 0
    return None, None


def _coverage(panel, common):
    rows = [r for cell in panel.values() for r in cell.values()]
    depths = [len(panel[item]) for item in common]
    return dict(records=len(rows), items=len(panel), used_records=sum(depths),
                excluded_items=sorted(panel.keys() - common),
                min_trials=min(depths, default=0), max_trials=max(depths, default=0),
                ungraded=sum(r["score"] is None for r in rows),
                steps_missing=sum(r["steps"] is None for r in rows),
                submission_unknown=sum(r["submitted"] is None for r in rows),
                not_submitted=sum(r["submitted"] is False for r in rows),
                over_cap=sum(r["steps"] is not None and r["steps"] > r["cap"] for r in rows))


def _counts(values):
    return dict(total=len(values), passed=values.count(1), unknown=values.count(None))


def _interval(low, high, operational):
    point = low if low == high else operational
    return dict(lower=float(low), upper=float(high), value=float(point) if point is not None else None)


def _endpoint(per_item, endpoint, missing):
    result, bounds, operational = {}, {}, {}
    for side in _SIDES:
        cells = [r[side][endpoint] for r in per_item]
        low = sum(Fraction(c["passed"], c["total"]) for c in cells) / len(cells)
        high = low + sum(Fraction(c["unknown"], c["total"]) for c in cells) / len(cells)
        bounds[side] = low, high
        # Under failure, a known pass with unknown delivery counts as
        # operationally undelivered. It remains uncertain in the bounds.
        if missing == "failure":
            operational[side] = low
            if endpoint == "undelivered":
                operational[side] = sum(
                    Fraction(r[side]["state"]["passed"] - r[side]["delivery"]["passed"],
                             r[side]["state"]["total"]) for r in per_item
                ) / len(per_item)
        result[side] = {key: sum(c[key] for c in cells) for key in ("total", "passed", "unknown")}
        result[side].update(_interval(low, high, operational.get(side)))
    a, b = bounds["left"], bounds["right"]
    # Bounds allow opposite completions on the two sides of the contrast.
    gap = operational["left"] - operational["right"] if operational else None
    result["gap"] = _interval(a[0] - b[1], a[1] - b[0], gap)
    return result


def _reversals(result):
    """Use state gap = delivery gap + undelivered gap to rule out reversals."""
    a, b, u = (result[k]["gap"] for k in _ENDPOINTS)
    x, y = a["value"], b["value"]
    observed = None if x is None or y is None else (x < 0 < y or y < 0 < x)
    robust = None
    if a["lower"] > 0 > b["upper"] or b["lower"] > 0 > a["upper"]:
        robust = True
    elif not ((a["upper"] > 0 > b["lower"] and u["lower"] < 0) or
              (b["upper"] > 0 > a["lower"] and u["upper"] > 0)):
        robust = False
    return observed, robust


def analyze(rows, request):
    """Describe recorded slots on common items with endpoint-wise sharp bounds."""
    data, independent = _read(rows, request)
    common = data["left"].keys() & data["right"].keys()
    union = data["left"].keys() | data["right"].keys()
    missing = request["missing"]
    per_item, unresolved = [], []
    for item in sorted(common):
        entry = dict(item=item)
        for side in _SIDES:
            values = {key: [] for key in _ENDPOINTS}
            for trial, row in sorted(data[side][item].items()):
                delivered, undelivered = _split(row)
                values["delivery"].append(delivered)
                values["state"].append(row["score"])
                values["undelivered"].append(undelivered)
                fields = ["score"] if row["score"] is None else []
                if delivered is None:
                    fields.extend(k for k in ("submitted", "steps") if row[k] is None)
                if fields:
                    unresolved.append(dict(side=side, item=item, trial=trial, fields=fields))
            entry[side] = {k: _counts(v) for k, v in values.items()}
        per_item.append(entry)
    follow_up = []
    if common != union:
        follow_up.append("Obtain the other system's records for excluded items before comparing the union.")
    if unresolved:
        follow_up.append(f"Recover the listed fields for {len(unresolved)} unresolved slots "
                         "from original execution records and grades at the specified stop.")
    coverage = {s: _coverage(data[s], common) for s in _SIDES}
    if any(c["over_cap"] for c in coverage.values()):
        follow_up.append("For late records obtain the actual state at the cap and grade that checkpoint. "
                         "Do not substitute a later grade.")
    if not independent:
        follow_up.append(f"Run both systems with cap {request['cap']} set at launch to test capped behavior.")
    limits = ["Recorded capped executions only." if independent else
              "Recorded prefixes only. A shorter budget at launch may change behavior.",
              "Coverage counts include excluded items. Endpoint counts include every recorded common-item slot.",
              "Bounds cover missing fields in the recorded slots only. They give no prediction for new runs.",
              "Undelivered counts passing states without a timely passing submission. "
              "Its bounds use the same artifact for both outcomes.",
              "A null robust_reversal means the three gap ranges leave the reversal unresolved."]
    if missing == "failure":
        limits.append("Unknown state and delivery outcomes count as zero for operational rates. "
                      "An unverified delivery of a known pass counts as operationally undelivered. "
                      "The passed counts retain confirmed cases only.")
    result = dict(status="unavailable", cap=request["cap"], independent=independent, missing=missing,
                  items=len(union), common_items=len(common), per_item=per_item,
                  coverage=coverage,
                  weighting="Equal common-item weights. Equal trials within each system and item. No seed pairing.",
                  delivery=None, state=None, undelivered=None, reversal=None, robust_reversal=None,
                  next_information=follow_up, limits=limits, unresolved_slots=unresolved)
    if common:
        result["status"] = "bounded" if unresolved else "exact"
        for endpoint in _ENDPOINTS:
            result[endpoint] = _endpoint(per_item, endpoint, missing)
        result["reversal"], result["robust_reversal"] = _reversals(result)
    return result
