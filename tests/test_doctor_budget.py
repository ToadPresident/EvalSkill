"""Offline checks of budget endpoints, including all binary one-slot completions."""
from itertools import product
import json
import unittest

from evalskill.core.scripts.doctor_budget import analyze


def request(**updates):
    return {**dict(kind="budget", left="A", right="B", cap=4, missing="bounds"), **updates}


def slot(system, trial="1", **updates):
    return {**dict(system=system, item="x", trial=trial, cap=4, submitted=True, steps=4,
                   score=1, independent=True), **updates}


class BudgetTest(unittest.TestCase):
    def test_state_and_delivery_reverse_on_same_records(self):
        rows = [slot("A"), slot("A", "2", score=0), slot("B", submitted=False),
                slot("B", "2", submitted=False)]
        out = analyze(rows, request())
        self.assertEqual(out["status"], "exact")
        self.assertTrue(out["reversal"])
        self.assertTrue(out["robust_reversal"])
        self.assertEqual(out["delivery"]["gap"]["value"], .5)
        self.assertEqual(out["state"]["gap"]["value"], -.5)
        self.assertEqual(out["undelivered"]["gap"]["value"], -1)
        self.assertEqual(out["per_item"][0]["right"]["undelivered"],
                         dict(total=2, passed=2, unknown=0))
        self.assertEqual(out["coverage"]["right"]["not_submitted"], 2)
        self.assertEqual(out["next_information"], [])
        self.assertEqual(out, analyze(rows[::-1], request()))
        self.assertEqual(out, json.loads(json.dumps(out, allow_nan=False)))

    def test_equal_items_unequal_repetitions_no_trial_pairing(self):
        rows = [slot("A"), slot("B", "different"), slot("B", score=0, item="y")]
        rows += [slot("A", str(i), score=0, item="y") for i in range(4)]
        rows += [slot("A", item="a", score=None), slot("B", item="b")]
        out = analyze(rows, request())
        self.assertEqual((out["items"], out["common_items"]), (4, 2))
        left = out["coverage"]["left"]
        self.assertEqual((left["records"], left["used_records"], left["ungraded"]), (6, 5, 1))
        self.assertEqual((left["min_trials"], left["max_trials"]), (1, 4))
        self.assertEqual(left["excluded_items"], ["a"])
        self.assertEqual(out["coverage"]["right"]["excluded_items"], ["b"])
        self.assertEqual(out["delivery"]["left"]["value"], .5)
        self.assertEqual(out["state"]["gap"]["value"], 0)
        self.assertFalse(out["reversal"])
        self.assertEqual(out["status"], "exact")

    def test_disjoint_panels_cannot_support_a_comparison(self):
        out = analyze([slot("A"), slot("B", item="y")], request())
        self.assertEqual(out["status"], "unavailable")
        self.assertEqual(out["common_items"], 0)
        self.assertTrue(out["next_information"])
        for key in ("delivery", "state", "undelivered", "reversal", "robust_reversal"):
            self.assertIsNone(out[key])

    def test_unknown_grade_does_not_change_a_known_non_submission(self):
        rows = [slot("A", score=None, submitted=False, steps=None),
                slot("B", score=0, submitted=None, steps=None)]
        out = analyze(rows, request())
        self.assertEqual(out["coverage"]["left"]["steps_missing"], 1)
        self.assertEqual(out["coverage"]["right"]["submission_unknown"], 1)
        self.assertEqual(out["unresolved_slots"], [dict(side="left", item="x", trial="1", fields=["score"])])
        self.assertEqual(out["delivery"]["gap"]["value"], 0)
        self.assertIsNone(out["state"]["gap"]["value"])
        self.assertIs(out["robust_reversal"], False)

    def test_failure_is_an_explicit_rule_and_does_not_shrink_the_bounds(self):
        rows = [slot("A", score=None), slot("A", "2"), slot("B", steps=None),
                slot("B", "2", submitted=None)]
        out = analyze(rows, request(missing="failure"))
        self.assertEqual(out["status"], "bounded")
        self.assertEqual(out["delivery"]["gap"], dict(value=.5, lower=-.5, upper=1.))
        self.assertEqual(out["state"]["gap"], dict(value=-.5, lower=-.5, upper=0.))
        self.assertEqual(out["undelivered"]["gap"], dict(value=-1., lower=-1., upper=0.))
        self.assertEqual(out["undelivered"]["right"],
                         dict(total=2, passed=0, unknown=2, value=1., lower=0., upper=1.))
        self.assertTrue(out["reversal"])
        self.assertIsNone(out["robust_reversal"])
        other = analyze(rows, request())
        self.assertIsNone(other["reversal"])
        self.assertEqual(other["delivery"]["gap"], dict(value=None, lower=-.5, upper=1.))
        self.assertEqual(other["state"]["right"]["value"], 1)
        self.assertIsNone(other["undelivered"]["right"]["value"])
        self.assertEqual(other["undelivered"]["left"]["value"], 0)

    def test_reversal_can_survive_missing_grades(self):
        rows = [slot("A"), slot("A", "2", score=0), slot("B", submitted=False),
                slot("A", "3", score=None, submitted=False)]
        out = analyze(rows, request())
        self.assertEqual(out["state"]["gap"], dict(value=None, lower=-2/3, upper=-1/3))
        self.assertIs(out["robust_reversal"], True)
        self.assertIs(analyze(rows, request(left="B", right="A"))["robust_reversal"], True)

    def test_one_observed_packet_can_have_opposite_hidden_winners(self):
        rows = [slot("A", score=None), slot("B", score=None)]
        out = analyze(rows, request())
        self.assertIs(out["robust_reversal"], False)
        self.assertEqual(out["undelivered"]["gap"], dict(value=0., lower=0., upper=0.))
        for y, z in [(0, 1), (1, 0)]:
            completed = analyze([slot("A", score=y), slot("B", score=z)], request())
            for endpoint in ("delivery", "state"):
                self.assertEqual(out[endpoint]["gap"], dict(value=None, lower=-1., upper=1.))
                self.assertEqual(completed[endpoint]["gap"]["value"], y-z)

    def test_same_undelivered_gap_forces_same_direction_despite_missing_grades(self):
        rows = [slot("A", submitted=False), slot("B", submitted=False),
                slot("A", "2", score=None), slot("B", "2", score=None)]
        out = analyze(rows, request())
        for key in ("delivery", "state"):
            self.assertEqual(out[key]["gap"], dict(lower=-.5, upper=.5, value=None))
        self.assertEqual(out["undelivered"]["left"]["value"], .5)
        self.assertEqual(out["undelivered"]["gap"]["value"], 0)
        self.assertIs(out["robust_reversal"], False)

    def test_unequal_repeats_preserve_weighted_operational_identity(self):
        rows = [slot("A", submitted=None), slot("B", submitted=False), slot("B", "2"),
                slot("A", item="y"), slot("B", item="y", steps=None),
                slot("B", "2", item="y", score=None), slot("B", "3", item="y")]
        out = analyze(rows, request(missing="failure"))
        self.assertEqual(out["undelivered"]["left"]["value"], .5)
        self.assertEqual(out["undelivered"]["right"]["value"], 5/12)
        self.assertEqual(out["undelivered"]["gap"], dict(value=1/12, lower=-5/12, upper=.25))
        for key in ("left", "right", "gap"):
            self.assertAlmostEqual(out["undelivered"][key]["value"],
                                   out["state"][key]["value"] - out["delivery"][key]["value"])

    def test_exhaustive_joint_slot_completions_for_both_systems(self):
        # Unknown step counts have two endpoint-relevant possibilities.
        possibilities = {}
        for observed in product((None, 0, 1), (None, True, False), (None, 4, 5)):
            grade, submitted, steps = observed
            if steps == 5 and grade is not None:
                continue  # A known later score is not an at-cap observation.
            complete = [(s, done, n) for s, done, n in product((0, 1), (False, True), (4, 5))
                        if all(a is None or a == b for a, b in zip(observed, (s, done, n)))]
            possibilities[observed] = {(int(s == 1 and done and n <= 4), s) for s, done, n in complete}
        for a, b in product(possibilities, repeat=2):
            rows = [slot(side, score=s, submitted=done, steps=n)
                    for side, (s, done, n) in zip(("A", "B"), (a, b))]
            out = analyze(rows, request())
            gaps = [(d-e, s-t, (s-d)-(t-e)) for (d, s), (e, t)
                    in product(possibilities[a], possibilities[b])]
            for endpoint, ys in zip(("delivery", "state", "undelivered"), zip(*gaps)):
                with self.subTest(a=a, b=b, endpoint=endpoint):
                    gap = out[endpoint]["gap"]
                    self.assertEqual((gap["lower"], gap["upper"]), (min(ys), max(ys)))
                    self.assertEqual(gap["value"], ys[0] if min(ys) == max(ys) else None)
            if out["robust_reversal"] is not None:
                self.assertEqual({d*s < 0 for d, s, u in gaps}, {out["robust_reversal"]})

    def test_late_scores_are_not_at_cap_states(self):
        for independent in (True, False):
            for score in (0, 1):
                with self.assertRaisesRegex(ValueError, "exceeds the cap"):
                    analyze([slot("A", score=score, steps=5, independent=independent),
                             slot("B", independent=independent)], request())
        out = analyze([slot("A", score=None, steps=5), slot("B")], request())
        self.assertEqual(out["coverage"]["left"]["over_cap"], 1)
        self.assertEqual(out["delivery"]["left"]["value"], 0)
        self.assertIsNone(out["state"]["left"]["value"])
        self.assertIn("checkpoint", " ".join(out["next_information"]))

    def test_prefix_requires_a_separate_execution_for_capped_behavior(self):
        original = [slot("A"), slot("B", score=0)]
        replay = [{**r, "independent": False} for r in original]
        prefix = analyze(replay, request())
        self.assertFalse(prefix["independent"])
        self.assertIn("prefix", " ".join(prefix["limits"]))
        self.assertIn("launch", " ".join(prefix["next_information"]))
        self.assertTrue(analyze(original, request())["independent"])
        self.assertEqual(prefix["state"]["gap"]["value"], 1)
        actual = analyze([slot("A", score=0), slot("B")], request())
        self.assertEqual(actual["state"]["gap"]["value"], -1)
        with self.assertRaises(ValueError):
            analyze([original[0], replay[1]], request())
        with self.assertRaises(ValueError):
            analyze(original, request(cap=3))

    def test_bad_inputs_cannot_silently_merge_or_drop_records(self):
        rows = [slot("A"), slot("B")]
        for change in [dict(cap=True), dict(cap=0), dict(left="B"), dict(right=" "),
                       dict(missing="exclude"), dict(extra=1), dict(kind="judge")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                analyze(rows, request(**change))
        for change in [dict(score=True), dict(score=2), dict(steps=-1), dict(steps=True),
                       dict(submitted=1), dict(cap=4.), dict(independent=1), dict(trial=""),
                       dict(system="C"), dict(condition="other"), dict(item="a\nb")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                analyze([{**rows[0], **change}, rows[1]], request())
        for panel in ([], rows + [rows[0]], [dict(system="A")], None):
            with self.subTest(panel=panel), self.assertRaises(ValueError):
                analyze(panel, request())
