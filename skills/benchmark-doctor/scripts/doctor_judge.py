"""Separate grader comparisons by ID from regrading the original answers.

A row declares an answer record, even when its score or digest is unavailable.
Each (system, item, judge) appears at most once. Hashes must cover the same
answer bytes for the two graders. The supplied hashes cannot be authenticated
without those bytes. Item IDs are never used as proof of identical answers.
"""
import re
from fractions import Fraction
from math import inf, isfinite, nextafter
from typing import NamedTuple


_SIDES = ("left", "right")
_STAGES = ("before", "after")
_REQUEST = {"kind", "left", "right", "before", "after", "scale_min", "scale_max"}
_FIELDS = {"system", "item", "judge", "score", "output_sha256"}


class _Answer(NamedTuple):
    score: Fraction | None
    digest: str | None


def _identifier(value):
    if not isinstance(value, str) or not value or value.strip() != value or not value.isprintable():
        raise ValueError("Identifiers must be nonempty printable strings without outer whitespace")
    return value


def _number(value, field):
    if type(value) in (float, int):
        try:
            if isfinite(value):
                return Fraction(str(value))
        except OverflowError:
            pass
    raise ValueError(f"{field} must be a finite number")


def _read(rows, request):
    if not isinstance(request, dict) or set(request) != _REQUEST or request["kind"] != "judge":
        raise ValueError("Expected a judge request with " + ", ".join(sorted(_REQUEST)))
    systems = {_identifier(request[k]): k for k in _SIDES}
    judges = {_identifier(request[k]): k for k in _STAGES}
    if len(systems) != 2 or len(judges) != 2:
        raise ValueError("Specify two distinct systems and two distinct graders")
    low, high = (_number(request[k], k) for k in ("scale_min", "scale_max"))
    if low >= high:
        raise ValueError("scale_min must be less than scale_max")
    try:
        float(2 * (high - low))
    except OverflowError as exc:
        raise ValueError("Score scale too wide to report a gap change") from exc
    if not isinstance(rows, list) or not rows:
        raise ValueError("Provide a nonempty list of answer records")
    data = {side: {stage: {} for stage in _STAGES} for side in _SIDES}
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != _FIELDS:
            raise ValueError(f"Row {i} needs " + ", ".join(sorted(_FIELDS)))
        side = systems.get(_identifier(row["system"]))
        stage = judges.get(_identifier(row["judge"]))
        item = _identifier(row["item"])
        if side is None or stage is None:
            raise ValueError(f"Row {i} has an unrequested system or grader")
        if item in data[side][stage]:
            raise ValueError(f"Duplicate (system, item, judge) at row {i}")
        score, digest = row["score"], row["output_sha256"]
        if score is not None:
            score = _number(score, "score")
            if not low <= score <= high:
                raise ValueError(f"Row {i} score outside declared scale")
        if digest is not None:
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                raise ValueError(f"Row {i} output_sha256 must be 64 hexadecimal digits or null")
            digest = digest.lower()
        data[side][stage][item] = _Answer(score, digest)
    return data, low, high


def _raw(data, stage):
    result, means = {}, {}
    for side in _SIDES:
        records = data[side][stage]
        values = [v.score for v in records.values() if v.score is not None]
        means[side] = sum(values) / len(values) if values else None
        result[side] = dict(records=len(records), graded=len(values),
                            mean=float(means[side]) if values else None)
    result["gap"] = None if None in means.values() else float(means["left"] - means["right"])
    return result


def _directions(panel, items):
    differences = [panel["after"][i].score - panel["before"][i].score for i in items]
    return dict(up=sum(x > 0 for x in differences), down=sum(x < 0 for x in differences),
                unchanged=sum(x == 0 for x in differences))


def _coverage(panel):
    old, new = panel["before"], panel["after"]
    paired = old.keys() & new.keys()
    missing = {i for i in paired if old[i].digest is None or new[i].digest is None}
    matched = {i for i in paired - missing if old[i].digest == new[i].digest}
    graded = {i for i in paired if old[i].score is not None and new[i].score is not None}
    groups = dict(paired_records=paired, before_only=old.keys() - new.keys(),
                  after_only=new.keys() - old.keys(),
                  before_ungraded={i for i in old if old[i].score is None},
                  after_ungraded={i for i in new if new[i].score is None},
                  hash_match=matched, hash_changed=paired - missing - matched,
                  hash_missing=missing, paired_graded=graded, fixed_graded=graded & matched)
    summary = {key: len(ids) for key, ids in groups.items()}
    summary["fixed_directions"] = _directions(panel, groups["fixed_graded"])
    return summary, groups


def _comparison(data, items):
    result = dict(items=len(items), gap_change=None)
    gaps = {}
    for stage in _STAGES:
        result[stage] = dict(left=None, right=None, gap=None)
        if items:
            left, right = (sum(data[s][stage][i].score for i in items) / len(items) for s in _SIDES)
            gaps[stage] = left - right
            result[stage] = dict(left=float(left), right=float(right), gap=float(gaps[stage]))
    if items:
        result["gap_change"] = float(gaps["after"] - gaps["before"])
    for side in _SIDES:
        result[side] = _directions(data[side], items)
    return result


def _subtract(a, b):
    return a[0] - b[1], a[1] - b[0]


def _interval(bounds):
    low, high = bounds
    a, b = float(low), float(high)
    if low < high and a == b:
        # Rounding must not display a nonzero interval as point-identified.
        if a > low:
            a = nextafter(a, -inf)
        if b < high:
            b = nextafter(b, inf)
    return [a, b]


def _target(data, groups, items, low, high):
    """Every unknown original-answer grade can attain either scale endpoint.

    Each grade appears just once in a gap change, so its sign determines which
    endpoint attains each extremum. Known grades on one side remain informative
    even if the other side is entirely ungraded.
    """
    if not items:
        return None
    result = dict(items=len(items))
    means, known, pending = {}, {}, {}
    for side in _SIDES:
        result[side] = {}
        for stage in _STAGES:
            use = items if stage == "before" else items & groups[side]["hash_match"]
            valid = {i for i in use if data[side][stage][i].score is not None}
            pending[side, stage] = sorted(items - valid)
            missing = len(items) - len(valid)
            total = sum((data[side][stage][i].score for i in valid), Fraction())
            known[side, stage] = total
            means[side, stage] = tuple((total + missing * x) / len(items) for x in (low, high))
            result[side][stage] = dict(unknown=missing, mean=_interval(means[side, stage]))
    gaps = {stage: _subtract(means["left", stage], means["right", stage]) for stage in _STAGES}
    # Compare sums on identical denominators. The exact cutoff avoids deciding
    # a close race using rounded displayed means.
    result["ordering"] = {}
    for stage, (a, b) in gaps.items():
        direction = "left" if a > 0 else "right" if b < 0 else "tie" if a == b == 0 else "unresolved"
        entry = dict(direction=direction, missing_left=pending["left", stage],
                     missing_right=pending["right", stage])
        if direction == "unresolved":
            threshold = known["right", stage] - known["left", stage]
            entry["left_minus_right_missing_sum_cutoff"] = dict(numerator=threshold.numerator,
                                                                denominator=threshold.denominator)
        result["ordering"][stage] = entry
    result.update(before_gap=_interval(gaps["before"]), after_gap=_interval(gaps["after"]),
                  gap_change=_interval(_subtract(gaps["after"], gaps["before"])))
    return result


def analyze(rows, request):
    """Report native-scale left minus right gaps and their after minus before change."""
    data, low, high = _read(rows, request)
    items = set().union(*(p.keys() for panel in data.values() for p in panel.values()))
    coverage, groups = {}, {}
    for side in _SIDES:
        coverage[side], groups[side] = _coverage(data[side])
    common = groups["left"]["paired_graded"] & groups["right"]["paired_graded"]
    fixed = groups["left"]["fixed_graded"] & groups["right"]["fixed_graded"]
    original = data["left"]["before"].keys() & data["right"]["before"].keys()
    target = _target(data, groups, original, low, high)
    limits = [
        "Gaps are left minus right on the declared scale. Changes are after minus before.",
        "Raw means use each grader's available scores. Common items require all four scores.",
        "The fixed subset also requires matching answer hashes within each system and item. "
        "This assumes comparable grading inputs and accurate hashes. It does not establish grader correctness.",
        "The target gives equal weight to items with both original answers recorded. "
        "Unknown original-answer grades can independently take either scale endpoint. "
        "These are completion bounds, not sampling intervals.",
    ]
    more = []
    if common - fixed:
        limits.append("On some common items the answer may have changed. "
                      "The observed shift can mix grader and answer effects.")
    if items - original:
        more.append("Recover original answer records for both systems on excluded items to expand the target.")
    if any(original & g["hash_missing"] for g in groups.values()):
        more.append("Hash the exact saved answer bytes used by each grader. If identity cannot be "
                    "verified, rescore the original answer with the after grader and retain its hash.")
    if any(original & (g["hash_changed"] | g["before_only"]) for g in groups.values()):
        more.append("Have the after grader rescore the saved original answers and retain their hashes.")
    if any(original & (g["before_ungraded"] | (g["after_ungraded"] - g["hash_changed"]))
           for g in groups.values()):
        more.append("Recover missing scores on original answers or regrade those answers with the specified grader.")
    ids = {s: {k: sorted(v) for k, v in g.items()} for s, g in groups.items()}
    ids.update(common=sorted(common), fixed=sorted(fixed), target=sorted(original))
    return dict(status="unavailable" if not original else "exact" if fixed == original else "bounded",
                items=len(items), raw={stage: _raw(data, stage) for stage in _STAGES}, coverage=coverage,
                common=_comparison(data, common), fixed=_comparison(data, fixed), target=target,
                item_ids=ids, next_information=more, limits=limits)
