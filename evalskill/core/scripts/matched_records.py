"""Read final framework outcomes or paired grader flags. No simulation or code execution."""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _number(text: str) -> Decimal:
    _require(isinstance(text, str) and re.fullmatch(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", text) is not None,
             "Expected a nonnegative decimal literal")
    return Decimal(text)


def _id(name: str) -> bool:
    return isinstance(name, str) and bool(name) and name.strip() == name and name.isprintable()


def _table(text: str, cost: bool) -> dict[str, dict]:
    reader = csv.reader(StringIO(text, newline=""), strict=True)
    columns = next(reader, [])
    expected = {"system", "item", "repeat", "score"}
    if cost:
        expected.update(("cost_usd", "unresolved"))
    if "domain" in columns:
        expected.add("domain")
    _require(set(columns) == expected and len(columns) == len(expected), "Unexpected CSV columns")
    systems = {}
    domains = set()
    for values in reader:
        _require(len(values) == len(columns), "Incomplete or malformed CSV row")
        row = dict(zip(columns, values))
        domains.add(row.get("domain", "default"))
        s, i = row["system"], row["item"]
        _require(_id(s) and _id(i) and row["repeat"] == "1", "Require identified single final records")
        cells = systems.setdefault(s, {})
        _require(i not in cells, "Duplicate item in one system")
        if cost:
            _require(max(len(row["score"]), len(row["cost_usd"])) <= 256, "Oversize numeric record")
            score, price = _number(row["score"]), _number(row["cost_usd"])
            _require(score <= 1 and row["unresolved"] in ("0", "1"), "Invalid score or unresolved flag")
            unresolved = int(row["unresolved"])
            _require(not unresolved or score == 0, "Unresolved final records must have zero score")
            cells[i] = (Fraction(score), price, unresolved)
        else:
            _require(row["score"] in ("0", "1"), "Expected binary correctness flags")
            cells[i] = int(row["score"])
    _require(len(domains) == 1 and _id(next(iter(domains))), "Require one nonempty domain")
    _require(len(systems) == 2, "Expected exactly two systems")
    a, b = systems.values()
    _require(a.keys() == b.keys(), "The two sets of items must match exactly")
    return systems


def _cost(records: dict, cap: Decimal) -> dict:
    result = {}
    for system, items in sorted(records.items()):
        rows = items.values()
        n = len(items)
        means = dict(mean_score=sum(x for x, _, _ in rows) / n,
                     mean_recorded_cost_usd=sum(Fraction(p) for _, p, _ in rows) / n,
                     mean_score_within_cap=sum((x for x, p, _ in rows if p <= cap), Fraction()) / n)
        result[system] = dict(**{k: float(v) for k, v in means.items()},
                              exact_fractions={k: str(v) for k, v in means.items()},
                              within_cap=sum(p <= cap for _, p, _ in rows),
                              unresolved=sum(u for _, _, u in rows), rerun_with_cap=None)
    return dict(tasks=n, systems=result, cap_usd=str(cap),
                interpretation="Every task stays in the denominator. A recorded cost above the cap contributes "
                               "zero reward. Only archived final costs are included. New capped runs and "
                               "intermediate outcomes are unknown.")


def _object(pairs: list) -> dict:
    result = dict(pairs)
    _require(len(result) == len(pairs), "Duplicate aggregate JSON key")
    return result


def _margins(text: str) -> tuple[int, dict]:
    data = json.loads(text, object_pairs_hook=_object)
    _require(isinstance(data, dict) and set(data) == {"tasks", "systems"}, "Invalid aggregate schema")
    n, systems = data["tasks"], data["systems"]
    _require(type(n) is int and n > 0 and isinstance(systems, dict) and len(systems) == 2,
             "Expected positive task count and two graders")
    totals = {}
    for key, row in systems.items():
        _require(_id(key) and isinstance(row, dict) and set(row) == {"repeats", "successes"}
                 and type(row["repeats"]) is int and row["repeats"] == 1
                 and type(row["successes"]) is int and 0 <= row["successes"] <= n,
                 "Require a single binary grade per pair and feasible integer totals")
        totals[key] = row["successes"]
    return n, totals


def _flags(text: str, paired: bool) -> dict:
    if paired:
        records = _table(text, False)
        totals = {k: sum(v.values()) for k, v in records.items()}
        n = len(next(iter(records.values())))
    else:
        n, totals = _margins(text)
    left, right = sorted(totals)
    a, b = totals[left], totals[right]

    def cells(both: int) -> dict:
        return dict(left_only=a-both, right_only=b-both, both_correct=both,
                    neither_correct=n-a-b+both, changed=a+b-2*both)

    if paired:
        both = sum(records[left][i] * records[right][i] for i in records[left])
        observed = cells(both)
        result = dict(observed=observed, changed_rate=observed["changed"]/n)
    else:
        # Every integer intersection from lo to hi gives a feasible 2 x 2 table.
        lo, hi = max(0, a+b-n), min(a, b)
        least, most = cells(hi), cells(lo)
        result = dict(sharp_bounds={k: sorted([least[k], most[k]]) for k in least},
                      changed_count_step=2, min_changes_witness=least, max_changes_witness=most)
    return dict(tasks=n, left=left, right=right, successes=totals,
                accuracy={k: v/n for k, v in totals.items()}, accuracy_right_minus_left=(b-a)/n,
                interpretation="Same fixed answer pairs confirmed externally. Grader correctness flags "
                               "can change when one judge ties. Strict preference reversal is unidentified.",
                **result)


def evaluate(data: bytes, mode: str, *, cap_usd: str | None = None, same_answers: bool = False) -> dict:
    """Use exact decimal comparisons and require external confirmation of the fixed answers."""
    _require(type(data) is bytes and mode in ("cost", "flags", "bounds") and type(same_answers) is bool,
             "Invalid input bytes, mode or confirmation")
    text = data.decode("utf-8-sig")
    if mode == "cost":
        _require(not same_answers and cap_usd is not None, "Specify only the recorded cost threshold")
        result = _cost(_table(text, True), _number(cap_usd))
        result["left"], result["right"] = sorted(result["systems"])
    else:
        _require(same_answers and cap_usd is None, "Confirm the same fixed answer pairs with --same-answers")
        result = _flags(text, mode == "flags")
    return dict(mode=mode, input_sha256=sha256(data).hexdigest(), **result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("cost", "flags", "bounds"))
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--cap-usd", help="Inclusive decimal threshold on recorded final costs")
    parser.add_argument("--same-answers", action="store_true",
                        help="I verified that both graders evaluated the same fixed answer pairs")
    args = parser.parse_args()
    try:
        _require(args.input.is_file(), "Expected a regular input file")
        result = evaluate(args.input.read_bytes(), args.mode, cap_usd=args.cap_usd, same_answers=args.same_answers)
        print(json.dumps(result, sort_keys=True, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, csv.Error, RecursionError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
