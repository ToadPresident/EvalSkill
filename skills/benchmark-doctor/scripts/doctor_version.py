"""Compare release manifests on literal IDs, without reading task content.

Hashes must describe the same representation in both releases. Equality here
means fingerprint equality, not equivalent difficulty, validity or scores.
Missing fingerprints are unconstrained per cell. If releases share a global
grader or environment, encode that information explicitly in the manifest.
"""
from collections import defaultdict
import re


_CONTENT = ("wording", "reference", "options")
_FIELDS = _CONTENT + ("environment", "grader")
_COLUMNS = {"version", "item"} | {f"{field}_sha256" for field in _FIELDS}


def _identifier(value):
    if not isinstance(value, str) or not value or not value.isprintable() or value != value.strip():
        raise ValueError("Expected a nonempty, printable, trimmed version or item ID")
    return value


def _hash(value):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise ValueError("Expected a SHA-256 hex digest or null")
    return value.lower()


def _read(rows, request):
    if (not isinstance(request, dict) or set(request) != {"kind", "before", "after"}
            or request["kind"] != "version"):
        raise ValueError("Expected a version request with before and after")
    before, after = _identifier(request["before"]), _identifier(request["after"])
    if before == after:
        raise ValueError("Two distinct versions required")
    if not isinstance(rows, list):
        raise ValueError("Expected a list of version rows")
    panel = {before: {}, after: {}}
    for row in rows:
        if not isinstance(row, dict) or set(row) != _COLUMNS:
            raise ValueError("Each version row needs version, item and exactly five hash fields")
        version, item = _identifier(row["version"]), _identifier(row["item"])
        if version not in panel or item in panel[version]:
            raise ValueError("Unexpected version or duplicate item ID within version")
        panel[version][item] = {field: _hash(row[field + "_sha256"]) for field in _FIELDS}
    if not panel[before] or not panel[after]:
        raise ValueError("Each requested version needs at least one item")
    return panel[before], panel[after]


def _compare(x, y):
    if x is None or y is None:
        return "unknown"
    return "same" if x == y else "changed"


def _unique_content(panel):
    # Count across the entire release, including IDs that appear in both.
    index = defaultdict(list)
    for item, row in panel.items():
        signature = tuple(row[field] for field in _CONTENT)
        if None not in signature:
            index[signature].append(item)
    return {sig: ids[0] for sig, ids in index.items() if len(ids) == 1}


def _rename_checks(before, after):
    a, b = _unique_content(before), _unique_content(after)
    pairs = sorted((a[s], b[s]) for s in a.keys() & b.keys() if a[s] != b[s])
    return [dict(before=x, after=y,
                 environment=_compare(before[x]["environment"], after[y]["environment"]),
                 grader=_compare(before[x]["grader"], after[y]["grader"])) for x, y in pairs]


def _bounds(comparisons, fields):
    # Every unresolved, uncontradicted ID can independently be completed
    # with all matches, or with a mismatch in one unknown field. Both ends
    # and all intermediate integer counts are attainable under this contract.
    lower = sum(all(row[f] == "same" for f in fields) for row in comparisons)
    upper = sum(all(row[f] != "changed" for f in fields) for row in comparisons)
    return dict(lower=lower, upper=upper, value=lower if lower == upper else None)


def analyze(rows, request):
    """Return nested exact intersections or sharp bounds on common-ID matches.

    'wording_only' refers to changes within the three content fields. A
    rename candidate matches all three and has no known context difference.
    It never alters the ID-based denominators or intersections.
    """
    before, after = _read(rows, request)
    shared = sorted(before.keys() & after.keys())
    removed = sorted(before.keys() - after.keys())
    added = sorted(after.keys() - before.keys())
    counts = {f: dict(same=0, changed=0, unknown=0) for f in _FIELDS}
    patterns = defaultdict(list)
    comparisons, possible, follow_up = [], [], []
    nested = {"wording_reference": [], "content": []}
    for item in shared:
        x, y = before[item], after[item]
        row = {f: _compare(x[f], y[f]) for f in _FIELDS}
        comparisons.append(row)
        for f, flag in row.items():
            counts[f][flag] += 1
        patterns[tuple(row.values())].append(item)
        for goal, fields in (("wording_reference", _CONTENT[:2]), ("content", _CONTENT)):
            if all(row[f] != "changed" for f in fields) and any(row[f] == "unknown" for f in fields):
                nested[goal].append(dict(item=item, missing_before=[f for f in fields if x[f] is None],
                                         missing_after=[f for f in fields if y[f] is None]))
        if "changed" not in row.values():
            possible.append(item)
            if "unknown" in row.values():
                follow_up.append(dict(item=item, missing_before=[f for f in _FIELDS if x[f] is None],
                                      missing_after=[f for f in _FIELDS if y[f] is None]))

    unchanged = dict(wording_reference=_bounds(comparisons, _CONTENT[:2]),
                     content=_bounds(comparisons, _CONTENT),
                     full=_bounds(comparisons, _FIELDS))
    joint = []
    for pattern, ids in sorted(patterns.items()):
        group = dict(same=[], changed=[], unknown=[], ids=ids)
        for field, flag in zip(_FIELDS, pattern):
            group[flag].append(field)
        joint.append(group)
    only = {f: sum(row[f] == "changed" and all(row[g] == "same" for g in _CONTENT if g != f)
                   for row in comparisons) for f in _CONTENT}
    checks = _rename_checks(before, after)
    candidates = [dict(before=c["before"], after=c["after"]) for c in checks
                  if "changed" not in (c["environment"], c["grader"])]
    limits = [
        "Fingerprint comparisons assume identical normalization across releases. "
        "A wording edit alone cannot establish a change in meaning, difficulty or scores.",
        "Counts refer to IDs shared by these manifests. Full agreement requires five matching hashes."
    ]
    next_information = []
    if not shared:
        next_information.append("Obtain a verified ID crosswalk before any paired comparison.")
    if follow_up:
        missing = {f for r in follow_up for f in r["missing_before"] + r["missing_after"]}
        fields = ", ".join(f for f in _FIELDS if f in missing)
        next_information.append(
            f"Resolve {len(follow_up)} possible matches in unresolved_matches using missing {fields} "
            "hashes. Stop on the first mismatch per ID.")
    for goal, checks_needed in nested.items():
        if checks_needed:
            next_information.append(f"For {goal.replace('_', ' ')} agreement, inspect {len(checks_needed)} "
                                    f"unresolved IDs in nested_checks.{goal}.")
    if candidates:
        limits.append("Rename candidates are unique among complete content fingerprints. "
                      "Incomplete records may hide duplicates. No IDs were remapped.")
        next_information.append(
            "Check candidate renames against release history and context hashes before remapping IDs.")
    return dict(status="unavailable" if not shared else "bounded" if follow_up or any(nested.values()) else "exact",
                before_count=len(before), after_count=len(after), shared=len(shared),
                before_only=len(removed), after_only=len(added), fields=counts, unchanged=unchanged,
                wording_only=only["wording"], reference_changed=counts["reference"]["changed"],
                possible_full_ids=possible, rename_candidates=candidates, next_information=next_information,
                limits=limits,
                details=dict(before_only_ids=removed, after_only_ids=added, joint=joint,
                             only_in_content=only, nested_checks=nested, follow_up=follow_up, rename_checks=checks))
