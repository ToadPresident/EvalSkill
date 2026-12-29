"""Hand-calculated T5 and T6 examples, with clean controls and missingness."""
import json
import unittest

from evalskill.core.tools._rubric_components import check_component_vs_whole, check_rubric_weight_distortion


def rubric():
    return {"root": {"children": [
        {"category": "setup", "weight": 70, "children": [
            {"id": "env", "weight": 1}, {"id": "deps", "weight": 3},
        ]},
        {"category": "core", "id": "result", "weight": 15},
        {"category": "other", "id": "style", "weight": 15, "pass_threshold": 0.5},
    ]}}


def intended_use():
    return {"required_components": ["estimate", "format"], "core_components": ["estimate"],
            "scope": "whole", "reported_metric": "core"}


class TestRubricWeight(unittest.TestCase):
    def test_weighted_contributions_and_leaf_counts_have_different_denominators(self):
        mixed = {"env": True, "deps": True, "result": 0, "style": 8 / 15}
        outcome = check_rubric_weight_distortion(rubric(), [{"leaf_scores": mixed}])
        setup = outcome["categories"]["setup"]
        self.assertEqual(setup["leaf_count_share"], 0.5)
        self.assertAlmostEqual(setup["max_weight_share"], 0.70)
        self.assertAlmostEqual(setup["realized_share_of_earned_score"], 0.70 / 0.78)
        self.assertAlmostEqual(outcome["mean_total_score"], 0.78)
        self.assertEqual(outcome["core_weight_share"], 0.15)
        self.assertEqual(outcome["core_pass_rate"], 0)
        self.assertEqual(outcome["categories"]["other"]["pass_rate"], 1)

    def test_nested_local_weights_and_partial_grades(self):
        rows = [{"leaf_scores": {"env": 1, "deps": 0, "result": 1, "style": 0}},
                {"leaf_scores": {"env": 0, "deps": 0}}]
        outcome = check_rubric_weight_distortion(rubric(), rows)
        setup = outcome["categories"]["setup"]
        self.assertEqual(outcome["n_complete_traces"], 1)
        self.assertAlmostEqual(setup["mean_realized_contribution"], 0.70 / 4)
        self.assertEqual(setup["n_observed_grades"], 4)
        self.assertEqual(setup["pass_rate"], 0.25)
        self.assertEqual(outcome["core_pass_rate"], 1)
        self.assertEqual(outcome["categories"]["core"]["n_missing_grades"], 1)

    def test_no_complete_case_or_earned_points(self):
        r = {"category": "core", "children": [{"id": "one", "children": []}, {"id": "two"}]}
        partial = check_rubric_weight_distortion(r, [{"leaf_scores": {"one": 0.7, "two": None}}])
        self.assertEqual(partial["core_weight_share"], 1)
        self.assertIsNone(partial["mean_total_score"])
        zero = check_rubric_weight_distortion(r, [{"leaf_scores": {"one": 0, "two": 0}}])
        self.assertEqual(zero["mean_total_score"], 0)
        self.assertIsNone(zero["categories"]["core"]["realized_share_of_earned_score"])
        json.dumps(zero, allow_nan=False)

    def test_malformed_rubrics_and_scores_rejected(self):
        malformed = [[{"id": "a", "weight": 1}, {"id": "b"}], [{"id": "a"}, {"id": "a"}],
                     [{"id": "a", "weight": 0}], [{"id": "a", "weight": -1}]]
        for children in malformed:
            with self.subTest(children=children), self.assertRaises(ValueError):
                check_rubric_weight_distortion({"category": "core", "children": children}, [])
        for scores in ({"unlisted": 0}, {"result": 1.1}, {"result": float("nan")}):
            with self.subTest(scores=scores), self.assertRaises(ValueError):
                check_rubric_weight_distortion(rubric(), [{"leaf_scores": scores}])


class TestComponents(unittest.TestCase):
    def test_tolerance_and_observed_core_whole_disagreement(self):
        rows = [{"components": {"estimate": {"actual": -102, "expected": -100, "rtol": 0.02}, "format": False}},
                {"components": {"estimate": {"actual": 0.25, "expected": 0, "atol": 0.25}, "format": True}},
                {"components": {"estimate": {"actual": 0.3, "expected": 0, "atol": 0.25}, "format": True}}]
        result = check_component_vs_whole(rows, intended_use())
        self.assertEqual(result["core_component_pass_rate"], 2 / 3)
        self.assertEqual(result["whole_pass_rate"], 1 / 3)
        self.assertEqual(result["per_component"]["format"]["pass_rate"], 2 / 3)
        self.assertEqual(result["n_paired_disagreements"], 1)
        self.assertTrue(result["conflation_flag"])
        self.assertFalse(check_component_vs_whole(rows, {**intended_use(), "scope": "core"})["conflation_flag"])

    def test_missing_components_and_decisive_observed_failures(self):
        rows = [{"components": {"estimate": True}}, {"components": {"format": False}}, {}]
        spec = intended_use()
        del spec["reported_metric"]
        result = check_component_vs_whole(rows, spec)
        self.assertEqual(result["n_whole_known"], 1)
        self.assertEqual(result["n_core_known"], 1)
        self.assertEqual(result["n_paired_known"], 0)
        self.assertEqual(result["per_component"]["format"]["n_missing"], 2)
        self.assertIsNone(result["conflation_flag"])
        self.assertIsNone(check_component_vs_whole([], spec)["whole_pass_rate"])

    def test_joint_and_pooled_core_success_differ(self):
        spec = {"required_components": ["x", "y"], "core_components": ["x", "y"],
                "scope": "core", "reported_metric": "whole"}
        result = check_component_vs_whole([{"components": {"x": True, "y": False}}], spec)
        self.assertEqual(result["core_pass_rate"], 0)
        self.assertEqual(result["core_component_pass_rate"], 0.5)
        self.assertFalse(result["conflation_flag"])
        component_claim = {**spec, "scope": "whole", "reported_metric": "core_component_mean"}
        result = check_component_vs_whole([{"components": {"x": True, "y": False}}], component_claim)
        self.assertTrue(result["conflation_flag"])

    def test_invalid_measurement_definitions_rejected(self):
        with self.assertRaises(ValueError):
            check_component_vs_whole([], {**intended_use(), "core_components": ["unknown"]})
        for numeric in ({"actual": 1, "expected": 1}, {"actual": 1, "expected": 1, "rtol": -1},
                        {"actual": True, "expected": 1, "atol": 0}):
            with self.subTest(numeric=numeric), self.assertRaises(ValueError):
                check_component_vs_whole([{"components": {"estimate": numeric}}], intended_use())
