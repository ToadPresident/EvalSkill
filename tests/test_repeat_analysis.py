"""Independent, finite enumerations and edge cases for the repeat comparison."""
import csv
from itertools import combinations, product
import json
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
import unittest

from evalskill.core.scripts.measurement_tools import inspect
from evalskill.core.scripts.repeat_analysis import compare, feasible_k


def profile(unit="none"):
    keys = ("item", "system", "trial", "score", "cluster", "status")
    return dict(schema_version=1, data_origin="synthetic", condition="test",
                benchmark={"name": "test", "version": "v1"},
                columns={key: key for key in keys}, score_scale={"kind": "binary"},
                units=dict(system="agent", item="task", score="binary trial outcome"),
                resampling={"unit": unit, "justification": "known synthetic design"})


def request(**kwargs):
    fields = dict(left="A", right="B", k=2, metric="all", missing="exclude",
                  stopping="fixed", order="none")
    fields.update(kwargs)
    return fields


def records(a, b):
    return [dict(system=system, item=str(i), cluster=str(i//2), version="v1",
                 condition="test", trial=str(t+1), score=score)
            for system, tasks in [("A", a), ("B", b)]
            for i, task in enumerate(tasks) for t, score in enumerate(task)]


class TestRepeatAnalysis(unittest.TestCase):
    def test_same_k_for_unequal_trial_counts_with_audited_csv(self):
        p = profile("item")
        rows = records([[1,1], [0,1]], [[1,0,1,1], [1,0,0,0]])
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.csv"
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(p["columns"]), extrasaction="ignore")
                writer.writeheader()
                writer.writerows(dict(row, status="graded") for row in rows)
            audit, parsed = inspect(path, p)
        self.assertTrue(audit["binary_diagnostics_eligible"])
        self.assertFalse(audit["groups"][0]["complete_balanced_graded_panel"])
        result = compare(parsed, p, request())
        self.assertEqual(result["status"], "computed")
        self.assertEqual((result["left_value"], result["right_value"]), (.5, .25))
        self.assertEqual(result["difference_left_minus_right"], .25)
        self.assertEqual(result["percentile_95_interval"], [0, .5])
        self.assertEqual(result, compare(list(reversed(parsed)), p, request()))
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))

    def test_subset_probabilities_agree_with_enumeration(self):
        for n in range(1, 9):
            for hits in range(n+1):
                row = [1]*hits + [0]*(n-hits)
                data = records([row], [[0]*n])
                for k in range(1, n+1):
                    for metric, op in [("all", all), ("any", any)]:
                        target = mean(op(combo) for combo in combinations(row, k))
                        got = compare(data, profile(), request(metric=metric, k=k))
                        self.assertEqual(got["left_value"], target)

    def test_single_uses_equal_item_weights(self):
        data = records([[1], [0,0,0,0]], [[0], [0]])
        out = compare(data, profile(), request(metric="single", k=1))
        self.assertEqual(out["left_value"], .5)
        self.assertEqual(out["difference_left_minus_right"], .5)
        self.assertIsNone(out["percentile_95_interval"])

    def test_exact_tie_and_unresolved_bounds_survive_roundoff(self):
        data = records([[1,0,0], [1,1,0], [0]], [[0], [0], [1]])
        out = compare(data, profile(), request(metric="single", k=1))
        self.assertEqual(out["difference_left_minus_right"], 0)
        data = records([[1]*50+[0]*49+[None]], [[0]*100])
        out = compare(data, profile(), request(k=50, metric="any", missing="bounds"))
        self.assertEqual(out["status"], "bounded")
        self.assertIsNone(out["difference_left_minus_right"])
        self.assertIsNone(out["left_value"])
        self.assertLess(*out["bounds"]["left"])

    def test_missing_means_three_different_targets(self):
        data = records([[1,1,1,1,None]], [[1,1,1,1]])
        out = [compare(data, profile(), request(k=4, missing=m))
               for m in ("exclude", "failure", "bounds")]
        self.assertEqual(out[0]["left_value"], 1)
        self.assertEqual(out[1]["left_value"], .2)
        self.assertEqual(out[2]["bounds"]["left"], [.2, 1])
        self.assertEqual(out[2]["status"], "bounded")
        self.assertIsNone(out[2]["left_value"])
        self.assertEqual(out[2]["right_value"], 1)
        self.assertIsNone(out[2]["difference_left_minus_right"])
        for result in out:
            self.assertEqual(result["coverage"]["left"],
                             dict(attempted_items=1, graded_items=1, attempted_trials=5,
                                  graded_trials=4, ungraded_trials=1, min_attempts=5, max_attempts=5))

    def test_bounds_match_all_possible_joint_completions(self):
        data = records([[1, None, None], [0,1,1]], [[1, None], [None, 0]])
        for metric in ("all", "any", "first_all"):
            cfg = request(metric=metric, order="trial_numeric", missing="bounds")
            out = compare(data, profile("item"), cfg)
            deltas = []
            for values in product([0,1], repeat=4):
                it = iter(values)
                filled = [dict(r, score=next(it)) if r["score"] is None else r for r in data]
                deltas.append(compare(filled, profile(), cfg)["difference_left_minus_right"])
            self.assertEqual(out["bounds"]["difference_left_minus_right"], [min(deltas), max(deltas)])
            self.assertEqual(out["status"], "bounded")
            self.assertIsNone(out["percentile_95_interval"])

    def test_ungraded_need_not_widen_known_binary_outcome(self):
        out = compare(records([[1,None]], [[0,0]]), profile(),
                      request(metric="any", missing="bounds"))
        self.assertEqual(out["status"], "computed")
        self.assertEqual(out["difference_left_minus_right"], 1)

    def test_prefix_uses_numeric_order_and_no_replacement(self):
        rows = records([[1,1,0]], [[1,1]])
        rows[2]["trial"] = "10"
        cfg = request(metric="first_all", order="trial_numeric")
        self.assertEqual(compare(rows[::-1], profile(), cfg)["left_value"], 1)
        rows[0]["score"] = None
        out = compare(rows, profile(), cfg)
        self.assertEqual(out["status"], "unavailable")
        self.assertEqual(out["coverage"]["excluded_items"][0]["reasons"], ["left:ungraded_prefix"])
        rows[2]["trial"] = "01"
        with self.assertRaisesRegex(ValueError, "tie"):
            compare(rows, profile(), cfg)
        rows[2]["trial"] = "third"
        with self.assertRaisesRegex(ValueError, "integer"):
            compare(rows, profile(), cfg)

    def test_no_order_or_adaptive_stopping(self):
        rows = records([[1,0]], [[1,1]])
        for cfg in (request(metric="first_all"), request(stopping="outcome_dependent")):
            out = compare(rows, profile(), cfg)
            self.assertEqual(out["status"], "unavailable")
            self.assertIsNotNone(out["reason"])
            self.assertIsNone(out["difference_left_minus_right"])
        cfg = request(metric="first_all", stopping="outcome_dependent", order="trial_numeric")
        out = compare(rows, profile("item"), cfg)
        self.assertEqual(out["difference_left_minus_right"], -1)
        self.assertIsNone(out["percentile_95_interval"])
        p = profile()
        p["columns"].pop("trial")
        self.assertEqual(compare(rows, p, cfg)["status"], "unavailable")

    def test_common_population_and_missing_inventory(self):
        rows = records([[1,1], [0], [1,1]], [[0,0], [1,1]])
        p = profile()
        p["item_inventory"] = dict(ids=["0","1","2","3"], version="v1", source_locator="test")
        out = compare(rows, p, request(missing="failure"))
        cov = out["coverage"]
        self.assertEqual((cov["total_items"], cov["common_items"]), (4,1))
        self.assertEqual(out["difference_left_minus_right"], 1)
        self.assertEqual(cov["excluded_items"], [
            {"item":"1", "reasons":["left:insufficient_k"]},
            {"item":"2", "reasons":["right:unmatched"]},
            {"item":"3", "reasons":["left:unmatched","right:unmatched"]}])
        cfg = request()
        del cfg["k"]
        self.assertEqual(feasible_k(rows, p, cfg),
                         {"max_common_k":2, "max_full_coverage_k":0, "total_items":4})

    def test_feasible_depth_tracks_available_prefix_and_all_tasks(self):
        rows = records([[1,None,1], [1,1,1]], [[1,1,1], [1,1]])
        for metric, missing, expected in [("first_all","exclude",(2,1)),
                                          ("all","exclude",(2,2)), ("all","bounds",(3,2)),
                                          ("single","failure",(1,1))]:
            cfg = request(metric=metric, missing=missing, order="trial_numeric")
            del cfg["k"]
            out = feasible_k(rows, profile(), cfg)
            self.assertEqual((out["max_common_k"], out["max_full_coverage_k"]), expected)

    def test_cluster_draws_preserve_item_weights(self):
        rows = records([[1,1], [1,1], [0,0]], [[0,0], [0,0], [1,1]])
        out = compare(rows, profile("cluster"), request(), draws=1000, seed=31)
        self.assertEqual(out["resampling_units"], 2)
        self.assertEqual(out["difference_left_minus_right"], 1/3)
        self.assertEqual(out["percentile_95_interval"], [-1, 1])
        tiny = compare(records([[1,1],[0,0]], [[1,1],[1,1]]), profile("cluster"), request())
        self.assertEqual(tiny["resampling_units"], 1)
        self.assertIsNone(tiny["percentile_95_interval"])

    def test_declarations_and_malformed_inputs(self):
        rows = records([[1,1]], [[0,0]])
        for kwargs in (dict(k=0), dict(k=True), dict(k=1.0), dict(metric="single"), dict(extra=True),
                       dict(left="B"), dict(missing="unspecified"), dict(order="lexical")):
            with self.assertRaises(ValueError):
                compare(rows, profile(), request(**kwargs))
        for kwargs in (dict(draws=True), dict(draws=100.5), dict(seed=False), dict(draws=100001)):
            with self.assertRaises(ValueError):
                compare(rows, profile(), request(), **kwargs)
        for field, bad in [("condition", "mixed"), ("score", .5), ("version", "v2"), ("cluster", "x")]:
            with self.assertRaises(ValueError):
                compare([dict(rows[0], **{field:bad})] + rows[1:], profile(), request())
        with self.assertRaises(ValueError):
            compare(rows + [rows[0]], profile(), request())
