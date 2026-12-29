"""Deterministic T5/T6 checks, exported by audit_primitives.

Rubrics and component definitions are measurement contracts supplied by the
analyst. Category names, tolerances and intended use must come from evidence.
"""
from collections import defaultdict
import math


def _object(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    return value


def _label(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonblank string")
    return value


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return value


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _rubric_leaves(root):
    """Propagate normalized sibling weights and nearest ancestor categories."""
    leaves = {}

    def visit(node, mass, category):
        _object(node, "rubric node")
        category = node.get("category", category)
        children = node.get("children", [])
        if not isinstance(children, list):
            raise ValueError("children must be a list")
        if children:
            for child in children:
                _object(child, "rubric child")
            weighted = ["weight" in child for child in children]
            if any(weighted) and not all(weighted):
                raise ValueError("sibling weights must either all be supplied or all omitted")
            weights = [_number(child.get("weight", 1), "weight") for child in children]
            weight_sum = math.fsum(weights)
            if min(weights) < 0 or weight_sum <= 0:
                raise ValueError("sibling weights must be nonnegative with a positive sum")
            for child, weight in zip(children, weights):
                visit(child, mass * (weight / weight_sum), category)
        else:
            leaf_id = _label(node.get("id"), "leaf id")
            if leaf_id in leaves:
                raise ValueError(f"duplicate rubric leaf id {leaf_id}")
            threshold = _number(node.get("pass_threshold", 1.0), "leaf pass_threshold")
            if not 0 <= threshold <= 1:
                raise ValueError("leaf pass_threshold must be in [0, 1]")
            leaves[leaf_id] = (_label(category, "leaf category"), mass, threshold)

    visit(root, 1.0, None)
    return leaves


def check_rubric_weight_distortion(rubric_json, traces):
    """Compare leaf counts, possible points and earned points by category.

    Accept a bare root or an object with ``root`` and optional ``core_category``
    (default ``core``). Nodes have ``children`` or a unique leaf ``id``. Leaves
    inherit ``category``. Optional sibling ``weight`` values are relative to
    their parent. An entirely unweighted sibling group divides points equally.
    Each trace maps ``leaf_scores`` to normalized numeric grades or booleans.
    A leaf passes at its ``pass_threshold`` (default 1). Missing grades stay
    unknown. Category pass rates pool observed leaf grades. Earned points and
    their shares use the same complete traces across all categories. No verdict
    about scientific importance follows solely from a difference in shares.
    """
    _object(rubric_json, "rubric")
    core = _label(rubric_json.get("core_category", "core"), "core_category")
    leaves = _rubric_leaves(rubric_json.get("root", rubric_json))
    by_category = defaultdict(list)
    for leaf, (category, _, _) in leaves.items():
        by_category[category].append(leaf)

    observed = dict.fromkeys(by_category, 0)
    passed = dict.fromkeys(by_category, 0)
    earned = dict.fromkeys(by_category, 0.0)
    n_rows = n_complete = 0
    for row in traces:
        scores = _object(_object(row, "trace").get("leaf_scores", {}), "leaf_scores")
        if unknown := scores.keys() - leaves.keys():
            raise ValueError(f"unknown rubric leaf ids: {sorted(unknown)}")
        n_rows += 1
        complete = all(scores.get(leaf) is not None for leaf in leaves)
        n_complete += complete
        for leaf, grade in scores.items():
            if grade is None:
                continue
            grade = int(grade) if isinstance(grade, bool) else _number(grade, "leaf score")
            if not 0 <= grade <= 1:
                raise ValueError("leaf score must be in [0, 1]")
            category, weight, threshold = leaves[leaf]
            observed[category] += 1
            passed[category] += grade >= threshold
            if complete:
                earned[category] += weight * grade

    categories = {}
    total_earned = math.fsum(earned.values())
    for category, members in by_category.items():
        share = len(members) / len(leaves)
        weight = math.fsum(leaves[leaf][1] for leaf in members)
        categories[category] = {
            "n_leaves": len(members), "leaf_count_share": share, "max_weight_share": weight,
            "weight_minus_leaf_share": weight - share,
            "n_observed_grades": observed[category], "n_missing_grades": len(members) * n_rows - observed[category],
            "pass_rate": _ratio(passed[category], observed[category]),
            "mean_realized_contribution": _ratio(earned[category], n_complete),
            "realized_share_of_earned_score": _ratio(earned[category], total_earned),
        }
    core_result = categories.get(core, {})
    return {
        "n_traces": n_rows, "n_complete_traces": n_complete, "n_leaves": len(leaves),
        "categories": categories, "mean_total_score": _ratio(total_earned, n_complete),
        "core_category": core, "core_weight_share": core_result.get("max_weight_share"),
        "core_pass_rate": core_result.get("pass_rate"),
    }


def _component_names(intended_use, key):
    names = intended_use.get(key)
    if not isinstance(names, list) or not names:
        raise ValueError(f"{key} must be a nonempty list")
    for name in names:
        _label(name, key)
    if len(set(names)) != len(names):
        raise ValueError(f"{key} must contain distinct names")
    return names


def _component_outcome(value):
    if value is None or isinstance(value, bool):
        return value
    _object(value, "component outcome")
    expected = _number(value.get("expected"), "expected")
    if "atol" not in value and "rtol" not in value:
        raise ValueError("numeric components require an explicit atol or rtol (zero allowed)")
    atol = _number(value.get("atol", 0), "atol")
    rtol = _number(value.get("rtol", 0), "rtol")
    if min(atol, rtol) < 0:
        raise ValueError("atol and rtol must be nonnegative")
    if value.get("actual") is None:
        return None
    actual = _number(value["actual"], "actual")
    return abs(actual - expected) <= atol + rtol * abs(expected)


def _conjunction(outcomes):
    if False in outcomes:
        return False
    return None if None in outcomes else True


def check_component_vs_whole(traces, intended_use):
    """Compute component and strict conjunction rates with known denominators.

    ``intended_use`` declares nonempty ``required_components`` for whole-task
    delivery and its nonempty subset ``core_components``, plus ``scope`` of
    ``whole``, ``core`` or ``core_component_mean``. Optionally give ``reported_metric`` in the same terms
    to check whether the metric used for the claim matches its intended use.
    ``core`` in a scope means the conjunction of core requirements. The output
    also reports the pooled per-component success rate (``core_component_mean``).
    Each trace has a ``components`` map: booleans, null, or numeric objects
    ``{actual, expected, atol, rtol}`` with at least one tolerance. Absent
    component results are unknown. A known failure settles a conjunction even
    if other required outcomes are missing. Rates use determinate outcomes.
    """
    _object(intended_use, "intended_use")
    required = _component_names(intended_use, "required_components")
    core = _component_names(intended_use, "core_components")
    if not set(core) <= set(required):
        raise ValueError("core_components must be a subset of required_components")
    scope, report = intended_use.get("scope"), intended_use.get("reported_metric")
    scopes = ("core", "whole", "core_component_mean")
    if scope not in scopes or (report is not None and report not in scopes):
        raise ValueError(f"scope and reported_metric must be in {scopes}")

    known = dict.fromkeys(required, 0)
    passed = dict.fromkeys(required, 0)
    n_rows = n_core = n_whole = n_paired = disagreements = core_passes = whole_passes = 0
    for row in traces:
        components = _object(_object(row, "trace").get("components", {}), "components")
        n_rows += 1
        outcomes = {name: _component_outcome(components.get(name)) for name in required}
        for name, result in outcomes.items():
            known[name] += result is not None
            passed[name] += result is True
        core_ok = _conjunction([outcomes[name] for name in core])
        whole_ok = _conjunction(list(outcomes.values()))
        n_core += core_ok is not None
        n_whole += whole_ok is not None
        core_passes += core_ok is True
        whole_passes += whole_ok is True
        if core_ok is not None and whole_ok is not None:
            n_paired += 1
            disagreements += core_ok != whole_ok

    per_component = {name: {"n_known": known[name], "n_missing": n_rows - known[name],
                            "pass_rate": _ratio(passed[name], known[name])} for name in required}
    # Scope is a semantic comparison of declared scoring rules; similarly named
    # rates can happen to agree on every sampled output.
    # A mean of a single binary component is its pass rate. A conjunction of
    # identical core and required sets is also the same scoring rule.
    rules = {"whole": ("all", frozenset(required)), "core": ("all", frozenset(core)),
             "core_component_mean": ("mean" if len(core) > 1 else "all", frozenset(core))}
    return {
        "n_traces": n_rows, "per_component": per_component,
        "whole_pass_rate": _ratio(whole_passes, n_whole), "n_whole_known": n_whole,
        "core_pass_rate": _ratio(core_passes, n_core), "n_core_known": n_core,
        "core_component_pass_rate": _ratio(sum(passed[k] for k in core), sum(known[k] for k in core)),
        "n_paired_known": n_paired, "n_paired_disagreements": disagreements,
        "scope": scope, "reported_metric": report,
        "conflation_flag": None if report is None else rules[scope] != rules[report],
    }
