"""Cross-condition retest workflow, including the standalone installed entry point."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from evalskill.core.tools.transfer_report import compare

TOOL = Path(__file__).resolve().parents[1] / "skills/m2m-validity-audit/tools/transfer_report.py"


def rows(item, a, b):
    return [{"item": item, "system": system, "score": value} for system, value in (("A", a), ("B", b))]


def packet(mode="same_items"):
    original = rows("s", 0.75, 0.25) if mode == "new_items" else (
        rows("test", 0.75, 0.25) + rows("bridge", 0.25, 0.5))
    return {
        "panel": "Example", "mode": mode, "scale": "0..1",
        "pairs": [{"a": "A", "b": "B"}], "source_rows": original,
        "anchor_rows": rows("bridge", 0.75, 0.25), "test_items": ["test"],
    }


class TransferForecast(unittest.TestCase):
    def test_grader_change_uses_old_test_and_paired_calibration(self):
        result = compare(packet())
        p = result["predictions"][0]
        self.assertEqual((p["source_gap"], p["source_anchor_gap"], p["target_anchor_gap"]), (0.5, -0.25, 0.5))
        self.assertEqual((p["estimated_change"], p["estimate"]), (0.75, 0.875))
        self.assertEqual((result["reference_item_count"], result["source_item_count"]), (1, 2))
        self.assertIsNone(result["target_prediction_interval"])

    def test_new_batch_uses_different_item_sets(self):
        data = packet("new_items")
        data["anchor_rows"] = rows("bridge", 0, 0.75)
        row = compare(data)["predictions"][0]
        self.assertEqual((row["estimated_change"], row["estimate"]), (-1.25, -0.125))
        self.assertIsNone(row["source_anchor_gap"])
        self.assertEqual(compare(data, "source")["predictions"][0]["estimate"], 0.5)

    def test_zero_anchors_and_missing_cells(self):
        data = packet()
        data["anchor_rows"] = []
        source = compare(data)["predictions"][0]
        self.assertEqual(source["estimate"], 0.5)
        self.assertIsNone(source["estimated_change"])
        self.assertIsNone(compare(data, "half")["predictions"][0]["estimate"])
        incomplete = packet()
        incomplete["anchor_rows"][0]["score"] = None
        unavailable = compare(incomplete)["predictions"][0]
        self.assertEqual((unavailable["status"], unavailable["estimate"]), ("unavailable", None))
        self.assertEqual(unavailable["anchor_pairs_observed"], 0)
        self.assertEqual(compare(incomplete, "source")["predictions"][0]["estimate"], 0.5)

    def test_explicit_answer_ids_must_match(self):
        data = packet()
        data["source_rows"][2]["answer_id"] = "A1"
        with self.assertRaisesRegex(ValueError, "both grades"):
            compare(data)
        data["anchor_rows"][0]["answer_id"] = "A2"
        with self.assertRaisesRegex(ValueError, "Different answers"):
            compare(data)
        data["anchor_rows"][0]["answer_id"] = "A1"
        self.assertEqual(compare(data)["predictions"][0]["estimate"], 0.875)

    def test_no_holdout_leakage_or_malformed_input(self):
        data = packet()
        for change in (
            {"test_items": ["bridge"]}, {"test_rows": []}, {"scale": "1..5"},
            {"anchor_rows": data["anchor_rows"] * 2}, {"budget": 2},
            {"pairs": [{"a": "A", "b": "B"}, {"a": "B", "b": "A"}]},
            {"mode": "new_items"}, {"anchor_rows": rows("unmapped", 0, 1)},
            {"anchor_rows": rows("bridge", float("nan"), 1)},
            {"anchor_rows": rows("bridge", True, 1)},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare({**data, **change})

    def test_mirror_and_saturation(self):
        data = packet()
        data["source_rows"] = rows("test", 1, 0) + rows("bridge", 0, 1)
        p = compare(data)["predictions"][0]
        self.assertEqual(p["estimate"], 1)
        data["pairs"] = [{"a": "B", "b": "A"}]
        self.assertEqual(compare(data)["predictions"][0]["estimate"], -1)

    def test_standalone_render_verification_catches_changed_markdown_and_json(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = packet()
            data["protocol_changes"] = [{"dimension": "Judge", "before": "old", "after": "new", "source": "Spec, §1"}]
            source, out = root / "packet.json", root / "output"
            source.write_text(json.dumps(data), encoding="utf-8")
            command = [sys.executable, str(TOOL), str(source), "--output-dir", str(out)]
            subprocess.run(command, cwd=root, capture_output=True, check=True)
            self.assertNotEqual(subprocess.run(command, cwd=root, capture_output=True).returncode, 0)
            report = (out / "report.md").read_text(encoding="utf-8")
            self.assertIn("Judge: old → new (source: Spec, §1)", report)
            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(result["input_sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertIn(f"{result['predictions'][0]['estimate'] * 100:+.2f}", report)
            subprocess.run(command + ["--verify"], cwd=root, capture_output=True, check=True)
            for name in ("report.md", "result.json"):
                target = out / name
                original = target.read_bytes()
                target.write_bytes(original + b" ")
                checked = subprocess.run(command + ["--verify"], cwd=root, capture_output=True)
                self.assertNotEqual(checked.returncode, 0)
                self.assertIn(name, checked.stderr.decode())
                target.write_bytes(original)
