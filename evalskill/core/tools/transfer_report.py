"""Forecast a held-out A-minus-B score gap under a declared change of measurement conditions.

All scores enter on a common 0..1 scale. Only source and calibration scores are accepted.
"""
import argparse
import hashlib
import json
import math
import os
import statistics
import tempfile
from pathlib import Path

if __package__:
    from .protocol_context import protocol_context
else:
    from protocol_context import protocol_context


METHODS = ("auto", "source", "half")
DESIGNS = {
    "same_items": "Fixed answers regraded on the same items",
    "new_items": "A distinct target batch",
}


def identifier(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip() or not value.isprintable():
        raise ValueError("Use nonempty, printable identifiers without surrounding whitespace")
    return value


def read_list(packet, name, *, empty=False):
    rows = packet.get(name)
    if not isinstance(rows, list) or (not empty and not rows):
        raise ValueError(f"{name} must be a{' nonempty' if not empty else ''} list")
    return rows


def index_rows(rows):
    scores, answers = {}, {}
    for row in rows:
        if not isinstance(row, dict) or "score" not in row:
            raise ValueError("Each score row needs item, system and score")
        key = identifier(row.get("item")), identifier(row.get("system"))
        score = row["score"]
        if key in scores:
            raise ValueError(f"Duplicate item/system cell: {key}")
        if score is not None and (type(score) not in (int, float) or not 0 <= score <= 1):
            raise ValueError(f"Expected a finite score in [0,1] or null at {key}")
        scores[key] = score
        if "answer_id" in row:
            answers[key] = identifier(row["answer_id"])
    return scores, answers


def paired_mean(scores, items, a, b):
    differences = [scores[item, a] - scores[item, b] for item in items
                   if scores.get((item, a)) is not None and scores.get((item, b)) is not None]
    if not differences or len(differences) != len(items):
        return None, len(differences)
    return statistics.fmean(differences), len(differences)


def compare(packet, method="auto"):
    if not isinstance(packet, dict) or packet.get("mode") not in DESIGNS or method not in METHODS:
        raise ValueError("Expected mode same_items or new_items and a supported method")
    if packet.get("scale") != "0..1":
        raise ValueError("Declare scale '0..1' and normalize both conditions identically")
    panel = identifier(packet.get("panel"))
    mode = packet["mode"]
    source, source_answers = index_rows(read_list(packet, "source_rows"))
    anchors, anchor_answers = index_rows(read_list(packet, "anchor_rows", empty=True))
    if any(k in packet for k in ("target_rows", "test_rows", "outcomes")):
        raise ValueError("Keep held-out target scores outside the forecast packet")
    test_ids = [identifier(i) for i in read_list(packet, "test_items")]
    source_ids = sorted({item for item, _ in source})
    anchor_ids = sorted({item for item, _ in anchors})
    if len(set(test_ids)) != len(test_ids) or set(test_ids).intersection(anchor_ids):
        raise ValueError("Test items must be unique and disjoint from calibration items")
    if "budget" in packet and (type(packet["budget"]) is not int or packet["budget"] != len(anchor_ids)):
        raise ValueError("Declared calibration budget disagrees with observed item count")
    if mode == "new_items" and set(source_ids).intersection(test_ids + anchor_ids):
        raise ValueError("new_items requires distinct source and target item IDs")
    if mode == "same_items" and not set(anchor_ids).issubset(source_ids):
        raise ValueError("A same_items calibration item has no source record")
    if mode == "same_items" and (source_answers or anchor_answers):
        for key in anchors.keys() & source.keys():
            if (key in source_answers) != (key in anchor_answers):
                raise ValueError(f"Supply answer_id in both grades for {key}")
            if source_answers.get(key) != anchor_answers.get(key):
                raise ValueError(f"Different answers were graded at {key}")
    reference = test_ids if mode == "same_items" else source_ids
    chosen = ("half" if anchor_ids else "source") if method == "auto" else method
    records, seen = [], set()
    for pair in read_list(packet, "pairs"):
        if not isinstance(pair, dict):
            raise ValueError("Each pair needs a and b system IDs")
        a, b = identifier(pair.get("a")), identifier(pair.get("b"))
        key = frozenset((a, b))
        if a == b or key in seen:
            raise ValueError(f"Repeated or identical system pair: {a}, {b}")
        seen.add(key)
        original, n_source = paired_mean(source, reference, a, b)
        updated, n_bridge = paired_mean(anchors, anchor_ids, a, b)
        old_bridge, n_old_bridge = (paired_mean(source, anchor_ids, a, b)
                                    if mode == "same_items" else (None, None))
        base = old_bridge if mode == "same_items" else original
        change = updated - base if updated is not None and base is not None else None
        half = (max(-1.0, min(1.0, original + 0.5 * change))
                if original is not None and change is not None else None)
        point = original if chosen == "source" else half
        reason = ""
        if point is None:
            reason = ("Incomplete paired source coverage" if original is None else
                      "No calibration items" if not anchor_ids else "Incomplete paired calibration coverage")
        records.append({
            "a": a, "b": b, "method": chosen, "status": "estimated" if point is not None else "unavailable",
            "reason": reason, "source_gap": original, "source_anchor_gap": old_bridge,
            "target_anchor_gap": updated, "estimated_change": change, "half_adjusted_gap": half,
            "estimate": point, "reference_pairs_observed": n_source, "anchor_pairs_observed": n_bridge,
            "source_anchor_pairs_observed": n_old_bridge,
        })
    return {
        "schema_version": 1, "panel": panel, "mode": mode, "requested_method": method,
        "method": chosen, "units": "difference on the 0..1 scale; A minus B",
        "source_item_count": len(source_ids), "reference_item_count": len(reference),
        "target_test_item_count": len(test_ids), "anchor_item_count": len(anchor_ids),
        "protocol_context": protocol_context(packet), "predictions": records,
        "target_prediction_interval": None,
        "interval_reason": "Target-condition prediction coverage has not been calibrated.",
    }


def display_id(value):
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "&#124;")


def display_gap(value):
    return "—" if value is None else f"{value * 100:+.2f}"


def render(result):
    rows = result["predictions"]
    nr, na = result["reference_item_count"], result["anchor_item_count"]
    protocol = [f"- {display_id(line)}" for line in result["protocol_context"]]
    if not protocol:
        protocol = ["Change details and their source were not supplied."]
    same = result["mode"] == "same_items"
    lines = [
        f"# Retest forecast · {display_id(result['panel'])}", "",
        f"**{DESIGNS[result['mode']]}.** Forecast the mean score of A minus B on "
        f"{result['target_test_item_count']} held-out target items. Positive values favor A.", "",
        *protocol, "",
        f"Source pool: {result['source_item_count']} items. Reference: {nr} items. "
        f"Target calibration: {na} items. Gaps are percentage points of the full scale.", "",
        ("Source gaps use the old grades of the exact held-out answers. The calibration change is the "
         "new judge's gap minus the old judge's gap on the same calibration answers."
         if same else
         "Source gaps use the source batch. The calibration change is the new calibration gap minus "
         "the source gap. Differences can include both task mix and scoring changes."), "",
        ("The selected forecast carries the source gap forward." if result["method"] == "source" else
         "The selected forecast adds half of the observed calibration change to the source gap, "
         "bounded by the score scale."), "",
        "| A | B | Paired reference | Paired calibration | Source gap | Calibration change | Forecast |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows[:6]:
        calibration = f"{row['anchor_pairs_observed']}/{na}"
        if same and row["source_anchor_pairs_observed"] != row["anchor_pairs_observed"]:
            calibration += f" (old {row['source_anchor_pairs_observed']}/{na})"
        lines.append(f"| {display_id(row['a'])} | {display_id(row['b'])} | "
                     f"{row['reference_pairs_observed']}/{nr} | {calibration} | "
                     f"{display_gap(row['source_gap'])} | {display_gap(row['estimated_change'])} | "
                     f"{display_gap(row['estimate']) if row['estimate'] is not None else row['reason']} |")
    lines += ["", f"The table shows the first {min(len(rows),6)} of {len(rows)} requested pairs in input order. "
              "The machine-readable result contains all pairs and exact values.", "",
              f"**Uncertainty.** {result['interval_reason']} An estimated zero is a point forecast. "
              "Establishing practical equivalence requires a margin and uncertainty evidence.", "",
              f"Input SHA-256: `{result['input_sha256']}`", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path, help="New directory for result.json and report.md")
    parser.add_argument("--method", choices=METHODS, default="auto", help="auto uses half with anchors and source otherwise")
    parser.add_argument("--verify", action="store_true", help="Recompute and match both existing files using the same method")
    args = parser.parse_args()
    try:
        raw = args.packet.read_bytes()
        result = compare(json.loads(raw), args.method)
        result["input_sha256"] = hashlib.sha256(raw).hexdigest()
        result["implementation_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        outputs = {"report.md": render(result),
                   "result.json": json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"}
        if args.verify:
            for name, value in outputs.items():
                if (args.output_dir / name).read_bytes() != value.encode():
                    raise ValueError(f"{name} differs from the recomputed {args.method} result")
            print("Verified result.json and report.md against the supplied packet.")
            return
        args.output_dir.parent.mkdir(parents=True, exist_ok=True)
        if args.output_dir.exists():
            raise ValueError("Choose a new output directory or use --verify")
        with tempfile.TemporaryDirectory(dir=args.output_dir.parent) as temp:
            staged = Path(temp) / "bundle"
            staged.mkdir()
            for name, value in outputs.items():
                (staged / name).write_bytes(value.encode())
            os.rename(staged, args.output_dir)
        print(args.output_dir / "report.md")
    except (OSError, TypeError, ValueError) as exc:
        parser.exit(2, f"transfer_report: {exc}\n")


if __name__ == "__main__":
    main()
