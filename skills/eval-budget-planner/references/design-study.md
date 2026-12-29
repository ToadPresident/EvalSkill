# Budget choices from a pilot

Use this helper to plan how many tasks to sample and how many runs or judges to use on each. Its target is the mean difference between each pair of fixed systems on a new finite panel. The loss averages squared errors with equal pair weights. For a specific comparison, include only that pair. This objective cannot select a design to prove an absolute threshold, establish a close ranking or estimate all-k success. For repeated delivery on records already collected, use the `benchmark-doctor` skill (`quick_doctor.py repeats`).

## Start with the researcher's choice

Distinguish money still to spend from sunk pilot costs. Obtain the future task count T, depth R, cost of provisioning one item per system, cost per observation, and the additional budget per system. Use the same integer cost unit throughout. When prices are unknown, report named proxy scenarios and keep setup separate. With no setup charge and enough items, one run on each of as many tasks as possible weakly dominates deeper balanced designs under this nested model. Do not request a new pilot just to prove that allocation.

For a complete pilot, give the allocation, alternatives under the same cap, unspent units and actual pilot cost. If the pilot still has to be run, also show what the total budget could buy directly. State what the design optimizes. Describe the error as a projection until it survives checks on held-out scores. Do not recommend purchasing a pilot from its fitted risk alone.

## Before requesting a pilot

Use `budget_only(design, target_tasks, target_depth, budget, setup, unit)` from `scripts/design_study.py` when the target and prices are known. It needs no score records. For nested runs a single design maximizing both the task count and total observations minimizes projected loss for any nonnegative variance components. Crossed judges also require maximum feasible judge count. A returned option can tie other designs. A null result means the cost constraints alone do not determine a universal optimum in this menu. A pilot may help, subject to its cost. Inspect the effects of deleting a single pilot task or a shared judge. Changes flag sensitivity, never an estimated probability of error. Do not automatically replace a flagged design.

When the pilot also counts toward the final score, target the full table and charge for the pilot once. An adaptive final task count makes the weight of the pilot depend on its outcomes. Check bias and mean squared error against a fixed plan. In a nested design with guaranteed new tasks one can compare a preassigned weight on the original pilot scores with a separate mean of new tasks. Their variance may exceed that of a pooled mean. The separate-panel planner does not score this alternative. If judges can rotate between tasks, assess that design separately with the same judge subset for every system on a given task. It changes the sampling design and the practical scheduling burden.

## Packet

Create observations.json from the pilot as a UTF-8 JSON list. Each row contains only system, item, repeat (trimmed strings) and score (finite number on the declared scale). Use a full rectangle with at least two systems, two items and two observations per system-item. Never convert a missing grade to a zero without the scoring protocol. Do not place target records in the pilot.

- **nested** means runs are sampled independently within each system-item. Repeat labels are local. Shared trial IDs do not establish matched random seeds.
- **crossed** means the same judge IDs grade every cached answer, exactly once each. Verify fixed answers and consistent scoring. Use one shared subset of judges for all systems and items. The task effect can include the cached output. One rating per cell folds rating noise into the residual.

Prepare profile.json. Replace the digest with the SHA-256 of the actual observation bytes and identify the source and split. Use data_origin synthetic plus --allow-demo for labelled demonstrations only.

```json
{
  "schema_version":1, "kind":"design", "design":"nested",
  "benchmark":{"name":"Example","version":"release 1"},
  "context":"Prior batch of tasks, same systems and protocol",
  "source":"Archive ID and selection rule", "data_origin":"observed",
  "observations_sha256":"<digest>", "score_scale":{"min":0,"max":1},
  "target_tasks":62, "target_depth":3
}
```

Prepare the separate request.json with the cost assumptions only.

```json
{"kind":"design","budget":24,"setup":0,"unit":1}
```

Run the following commands from the installed skill directory with Python 3.10+ and NumPy. Keep the input files beside the delivered bundle.

```sh
python -I -B scripts/plan_measurement.py --packet PILOT --request request.json --output PLAN
python -I -B scripts/plan_measurement.py --packet PILOT --request request.json --output PLAN --verify
```

Give the researcher report.html or report.md plus question_summary.json and metric_artifacts. Verification replays the exact inputs, roles, code and output files. It cannot authenticate upstream data or establish that a human analyst blinded the target. Freeze the choice before scoring against a separate target.

## Calculation and limitations

The G study estimates variance components of system differences. The D study projects error for each affordable design. This follows the design logic in [AI Measurement Science, chapter 5](https://aims.stanford.edu/textbook/AI-Measurement-Science.pdf#page=132), [Hardy et al.](https://arxiv.org/abs/2612.12308) and [Miller](https://arxiv.org/abs/2411.00640). The particular finite-panel objective, estimators and cost menu are implementation choices here.

Normalize to a unit scale. Let p and q be pilot task count and depth. For each unordered pair, let V be the sample variance across tasks of paired row-mean differences. Average the following raw estimates over pairs, then floor negatives at zero. Retain raw components. Sub-resolution variance also maps to zero.

- Nested runs have W equal to the average sum of the two within-item variances. Use A = V − W/q, B = 0 and E = W.
- Crossed ratings use the paired gap matrix. Set E to the double-centered residual sum of squares divided by (p−1)(q−1). Use A = V − E/q and B equal to the variance across judge column means minus E/p.
- For n common tasks and k observations each, the model projects mean squared gap error against the full T by R target as A(1/n−1/T) + B(1/k−1/R) + E(1/(nk)−1/(TR)). This assumes exchangeable components and simple random sampling without replacement from that finite panel. It is a working model for planning, separate from the exact risk given all target scores.
- Minimize over balanced designs satisfying n(setup+k×unit) ≤ budget with at least two tasks. Each k uses the largest feasible n. Prefer breadth for projected MSE ties at 15 decimals. An uncorrected alternative uses raw row and column variances, ignores crossed interaction and uses the within-run variance for nested panels.

Check whether the pilot represents the new conditions. Sparse outcomes, correlated jobs, reused judges and selection on complete ratings can distort these projections. Negative estimates and small samples deserve explicit discussion. A zero projection with no pilot variation cannot establish zero error. Validate the chosen allocation against fixed depths including pilot charges. For decisions with unequal item costs, unbalanced availability, mixtures of judges and reruns, or a target beyond a finite panel, explain the mismatch and specify the needed alternative analysis.
