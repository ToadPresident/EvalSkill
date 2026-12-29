"""Version comparisons use observable fields only, never semantics or scores."""
from hashlib import sha256
from itertools import product
import json
import unittest

from evalskill.core.scripts.doctor_version import analyze


REQUEST = dict(kind="version", before="v1", after="v2")
FIELDS = ("wording", "reference", "options", "environment", "grader")


def digest(value):
    return sha256(value.encode()).hexdigest()


def record(version, item, *, source=None, **changes):
    values = {field + "_sha256": digest(f"{source or item}/{field}") for field in FIELDS}
    return dict(version=version, item=item, **{**values, **changes})


def pair(item, **changes):
    return [record("v1", item), record("v2", item, **changes)]


class VersionTests(unittest.TestCase):
    def test_joint_changes_composition_and_order(self):
        rows = (pair("anchor") + pair("edit", wording_sha256=digest("typo"))
                + pair("key", reference_sha256=digest("revised answer"))
                + pair("context", grader_sha256=digest("fix"), environment_sha256=digest("new"))
                + pair("options", options_sha256=digest("alternative"))
                + [record("v1", "removed"), record("v2", "added"), record("v2", "extra")])
        report = analyze(rows, REQUEST)
        self.assertEqual("exact", report["status"])
        self.assertEqual([report[k] for k in ("before_count", "after_count", "shared",
                                             "before_only", "after_only")], [6, 7, 5, 1, 2])
        self.assertEqual(report["details"]["before_only_ids"], ["removed"])
        self.assertEqual(report["details"]["after_only_ids"], ["added", "extra"])
        for field in FIELDS:
            self.assertEqual(report["fields"][field], dict(same=4, changed=1, unknown=0))
        for group, n in (("wording_reference", 3), ("content", 2), ("full", 1)):
            self.assertEqual(report["unchanged"][group], dict(lower=n, upper=n, value=n))
        self.assertEqual(report["wording_only"], 1)
        self.assertEqual(report["reference_changed"], 1)
        self.assertEqual(report["details"]["only_in_content"], dict(wording=1, reference=1, options=1))
        self.assertEqual(report["possible_full_ids"], ["anchor"])
        self.assertEqual(report["next_information"], [])
        self.assertEqual(report, analyze(rows[::-1], REQUEST))
        self.assertEqual(report, json.loads(json.dumps(report)))

    def test_every_count_in_bounds_is_attainable(self):
        rows = pair("known") + pair("uncertain", grader_sha256=None) + pair("other", options_sha256=None)
        rows[2]["grader_sha256"] = None
        rows += pair("ruled-out", wording_sha256=None, reference_sha256=digest("wrong"))
        report = analyze(rows, REQUEST)
        self.assertEqual("bounded", report["status"])
        self.assertEqual(report["fields"]["grader"], dict(same=3, changed=0, unknown=1))
        self.assertEqual(report["possible_full_ids"], ["known", "other", "uncertain"])
        self.assertEqual(report["details"]["follow_up"], [
            dict(item="other", missing_before=[], missing_after=["options"]),
            dict(item="uncertain", missing_before=["grader"], missing_after=["grader"])])
        self.assertNotIn("wording", report["next_information"][0])
        self.assertEqual(report["unchanged"]["full"], dict(lower=1, upper=3, value=None))
        self.assertEqual(report["unchanged"]["content"], dict(lower=2, upper=3, value=None))
        self.assertEqual(report["unchanged"]["wording_reference"], dict(lower=3, upper=3, value=3))
        # Exhaust completions without using the production comparison logic.
        achieved = set()
        for left, right, options, wording in product((True, False), repeat=4):
            completed = [dict(row) for row in rows]
            completed[2]["grader_sha256"] = digest(str(left))
            completed[3]["grader_sha256"] = digest(str(right))
            completed[5]["options_sha256"] = rows[4]["options_sha256"] if options else digest("new")
            completed[7]["wording_sha256"] = rows[6]["wording_sha256"] if wording else digest("new")
            count = sum(all(a[f + "_sha256"] == b[f + "_sha256"] for f in FIELDS)
                        for a, b in zip(completed[::2], completed[1::2]))
            achieved.add(count)
            self.assertEqual(analyze(completed, REQUEST)["unchanged"]["full"]["value"], count)
        self.assertEqual(achieved, {1, 2, 3})

    def test_same_visible_inputs_allow_different_full_truths(self):
        worlds = [pair("a"), pair("a", environment_sha256=digest("updated"))]
        self.assertEqual([analyze(w, REQUEST)["unchanged"]["full"]["value"] for w in worlds], [1, 0])
        visible = [analyze([{**row, "environment_sha256": None} for row in w], REQUEST) for w in worlds]
        self.assertEqual(visible[0], visible[1])
        self.assertEqual(visible[0]["unchanged"]["full"], dict(lower=0, upper=1, value=None))

    def test_intersection_cannot_be_inferred_from_field_totals(self):
        rewrite, key = dict(wording_sha256=digest("revise")), dict(reference_sha256=digest("revise"))
        a = analyze(pair("a", **rewrite, **key) + pair("b"), REQUEST)
        b = analyze(pair("a", **rewrite) + pair("b", **key), REQUEST)
        self.assertEqual(a["fields"], b["fields"])
        self.assertEqual(a["unchanged"]["full"]["value"], 1)
        self.assertEqual(b["unchanged"]["full"]["value"], 0)
        self.assertEqual((a["wording_only"], b["wording_only"]), (0, 1))

    def test_resolved_full_comparison_can_leave_content_uncertain(self):
        report = analyze(pair("x", options_sha256=None, grader_sha256=digest("changed")), REQUEST)
        self.assertEqual(report["status"], "bounded")
        self.assertEqual(report["unchanged"]["full"]["value"], 0)
        self.assertFalse(report["details"]["follow_up"])
        self.assertEqual(report["details"]["nested_checks"]["content"][0]["missing_after"], ["options"])
        self.assertTrue(report["next_information"])

    def test_mismatch_suffices_even_with_missing_fields(self):
        report = analyze(pair("x", environment_sha256=None, grader_sha256=digest("changed")), REQUEST)
        self.assertEqual(report["status"], "exact")
        self.assertEqual(report["unchanged"]["full"]["value"], 0)
        self.assertFalse(report["details"]["follow_up"])
        self.assertFalse(report["next_information"])

    def test_unique_rename_is_only_a_candidate_without_shared_ids(self):
        report = analyze([record("v1", "old"), record("v2", "new", source="old")], REQUEST)
        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(report["rename_candidates"], [dict(before="old", after="new")])
        self.assertEqual((report["shared"], report["before_only"], report["after_only"]), (0, 1, 1))
        self.assertEqual(report["possible_full_ids"], [])
        self.assertTrue(report["next_information"])

    def test_already_shared_id_can_be_reassigned(self):
        rows = [record("v1", "a"), record("v1", "b"), record("v2", "a", source="b"),
                record("v2", "b", source="a", environment_sha256=None)]
        report = analyze(rows, REQUEST)
        self.assertEqual(report["rename_candidates"], [dict(before="a", after="b"), dict(before="b", after="a")])
        self.assertEqual(report["unchanged"]["full"]["value"], 0)
        self.assertEqual(report["details"]["rename_checks"][0]["environment"], "unknown")

    def test_ambiguous_incomplete_and_changed_context_do_not_imply_rename(self):
        source = record("v1", "old")
        target = record("v2", "new", source="old")
        for panel in ([source, target, record("v2", "copy", source="old")],
                      [source, target, record("v1", "new", source="old")],
                      [source, {**target, "options_sha256": None}],
                      [source, {**target, "reference_sha256": digest("revision")}],
                      [source, {**target, "grader_sha256": digest("revision")}]):
            with self.subTest(panel=panel):
                self.assertFalse(analyze(panel, REQUEST)["rename_candidates"])

    def test_digest_case_and_missing_both(self):
        report = analyze(pair("x", wording_sha256=digest("x/wording").upper()), REQUEST)
        self.assertEqual(report["unchanged"]["full"]["value"], 1)
        missing = {f + "_sha256": None for f in FIELDS}
        report = analyze([record(v, "x", **missing) for v in ("v1", "v2")], REQUEST)
        for field in FIELDS:
            self.assertEqual(report["fields"][field], dict(same=0, changed=0, unknown=1))
        self.assertEqual(report["unchanged"]["full"], dict(lower=0, upper=1, value=None))

    def test_invalid_rows_and_requests(self):
        x, y = pair("x")
        for invalid in (None, {}, [], [x], [x, y, x], [x, 0], [x, {**y, "version": "v3"}],
                        [x, {**y, "answer": 0}], [x, {k: v for k, v in y.items() if k != "grader_sha256"}]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                analyze(invalid, REQUEST)
        for key, invalid in (("item", ("", " x", "x\n", "x\u200b", [], None, 1)),
                             ("options_sha256", ("", "a" * 63, "a" * 65, "x" * 64, False, 1, []))):
            for value in invalid:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    analyze([x, {**y, key: value}], REQUEST)
        for request in (None, [], {}, {**REQUEST, "kind": "other"}, {**REQUEST, "after": "v1"},
                        {**REQUEST, "before": []}, {**REQUEST, "additional": True}):
            with self.subTest(request=request), self.assertRaises(ValueError):
                analyze([x, y], request)
