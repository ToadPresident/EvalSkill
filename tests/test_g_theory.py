import json
from pathlib import Path
import subprocess
import sys
import unittest

from evalskill.core.tools.g_theory import analyze_g_theory


def additive_fixture():
    rows = []
    for system, offset in [("A", 0), ("B", 20)]:
        for t in [-1, 1]:
            for a in [-1, 1]:
                for j in [-1, 1]:
                    rows.append(dict(system_id=system, task_id=t, attempt_id=a, judge_id=j,
                                     score=offset + 4*t + 2*a + 3*j + t*j + 0.5*a*j))
    return rows


class TestGTheory(unittest.TestCase):
    def test_orthogonal_nested_ems_and_absolute_phi(self):
        result = analyze_g_theory(additive_fixture())
        # For one system MS(task, attempt:task, judge, task×judge, error)
        # = (128, 16, 72, 8, 1). The large fixed system offset cancels.
        self.assertEqual(result["variance_components"],
                         {"task": 26.25, "attempt": 7.5, "judge": 16, "residual": 4.5})
        self.assertAlmostEqual(result["judge_variance_share"], 16/54.25)
        self.assertAlmostEqual(result["reliability_phi"], 26.25/40)
        self.assertEqual(result["phi_object"], "task_within_system")
        self.assertIsNone(result["flip_count"])
        self.assertEqual(result["rank_flip_prob"], 0.0)

    def test_single_attempt_t3_and_threshold(self):
        rows = [dict(task_id=t, judge_id=j, output_id=t, score=score)
                for t, scores in [("t1", (.3, .9, .6)), ("t2", (1., .9, .6)),
                                  ("t3", (.2, .3, .1)), ("t4", (.9, .8, .7))]
                for j, score in enumerate(scores)]
        result = analyze_g_theory(rows, pass_threshold=.5)
        self.assertEqual((result["flip_count"], result["flip_rate"]), (1, .25))
        self.assertEqual(result["phi_object"], "fixed_output_within_system")
        self.assertIsNone(result["variance_components"]["attempt"])
        self.assertIsNone(result["variance_components"]["task"])
        self.assertIn("task_plus_attempt", result["variance_components"])
        self.assertGreater(result["judge_variance_share"], 0)
        self.assertIsNone(result["rank_flip_prob"])

    def test_rank_bootstrap_resamples_matched_judge_columns(self):
        rows = [dict(system_id=s, task_id=t, judge_id=j, score=score)
                for s, scores in [("A", (1, 0)), ("B", (0, .5))]
                for t in (1, 2, 3, 4) for j, score in enumerate(scores)]
        # Per-judge A-B = (1, -0.5). Only drawing judge 1 twice reverses rank.
        result = analyze_g_theory(rows, n_bootstrap=4096, seed=12)
        self.assertAlmostEqual(result["rank_flip_prob"], .25, delta=.025)
        self.assertEqual(result["observed_mean_difference"], .25)
        self.assertEqual(result, analyze_g_theory(reversed(rows), n_bootstrap=4096, seed=12))

    def test_incomplete_design_abstains_but_preserves_observed_decisions(self):
        rows = [dict(task_id="one", judge_id=0, passed=False),
                dict(task_id="one", judge_id=1, passed=True),
                dict(task_id="two", judge_id=1, passed=True)]
        result = analyze_g_theory(rows)
        self.assertFalse(result["variance_eligible"])
        self.assertIsNone(result["judge_variance_share"])
        self.assertEqual(result["n_fixed_outputs"], 2)
        self.assertEqual(result["n_outputs_with_repeated_decisions"], 1)
        self.assertEqual(result["flip_count"], 1)
        self.assertEqual(result["flip_rate"], 1)
        self.assertIsNone(analyze_g_theory([])["flip_count"])

    def test_zero_total_variance_and_observed_tie(self):
        rows = [dict(task_id=t, system_id=s, judge_id=j, score=.1, passed=True)
                for t in range(7) for s in ("A", "B") for j in range(3)]
        result = analyze_g_theory(rows)
        self.assertTrue(result["variance_eligible"])
        for key in ("rank_flip_prob", "judge_variance_share", "reliability_phi"):
            self.assertIsNone(result[key])
        self.assertEqual(result["flip_count"], 0)
        self.assertEqual(result["flip_rate"], 0.)

    def test_duplicate_invalid_and_conflicting_fixed_output_ids(self):
        row = dict(task_id="x", judge_id="j", attempt_id=0, output_id="out", score=1)
        for rows in [[row, row], [row, dict(row, judge_id="k", output_id="different")],
                     [row, dict(row, attempt_id=2)], [dict(row, score=float("nan"))],
                     [dict(row, passed="false")], [dict(row, score=None)]]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                analyze_g_theory(rows)
        for kwargs in [dict(n_bootstrap=0), dict(systems=["no", "no"]), dict(seed=None)]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                analyze_g_theory([row], **kwargs)

    def test_cli_jsonl(self):
        rows = additive_fixture()
        script = Path(__file__).resolve().parents[1] / "skills" / "m2m-validity-audit" / "tools" / "g_theory.py"
        process = subprocess.run([sys.executable, str(script), "-", "--pass-threshold", "0"],
                                 input="\n".join(map(json.dumps, rows)), text=True,
                                 check=True, capture_output=True)
        self.assertEqual(json.loads(process.stdout), analyze_g_theory(rows, pass_threshold=0))


if __name__ == "__main__":
    unittest.main()
