---
name: eval-budget-planner
description: Plan how to allocate a fixed LLM evaluation budget across tasks, repeat runs, or judges. Run zero-data cost-dominance checks to skip unnecessary pilots, project finite-panel error from a balanced pilot (G/D-study) with leave-one-out sensitivity, and compare rotating vs shared judges.
metadata:
  version: "6.0.0"
  compatibility: Any Agent Skills host (Claude Code, Codex, Cursor, Gemini CLI, Copilot, OpenCode). Requires Python 3.10+, numpy>=1.24, and jsonschema>=4.18.
---

# Eval Budget Planner

Help researchers and engineers decide how many tasks to evaluate and how many repeat runs or judges to run per task under a fixed budget. **Respond in the user's language** unless they ask otherwise.

Resolve bundled scripts and references from this `SKILL.md` directory and write output bundles to the user's workspace.

## Step 1: Check whether you even need a pilot (zero data)

Before recommending a pilot run, always run the cost-only dominance check first:

```sh
python3 scripts/quick_plan.py budget-only \
  --design nested \
  --target-tasks 100 --target-depth 5 \
  --budget 60 --setup 0 --unit 1
```

If setup cost is zero and tasks are abundant under a nested design, breadth-first (`1` run on as many tasks as possible) often weakly dominates deeper designs for **every** nonnegative variance decomposition—meaning spending money on a pilot first is pure waste. Tell the user immediately when a pilot is unnecessary.

## Step 2: Plan from a balanced pilot CSV or JSONL

When setup cost (`--setup > 0`) or crossed judge variance makes the trade-off non-trivial, pass a balanced pilot file (`system, item, repeat/judge, score`—common column aliases are detected automatically):

```sh
python3 scripts/quick_plan.py allocate pilot.csv \
  --budget 48 --setup 2 --unit 1 \
  --design nested --target-tasks 100 --target-depth 4 \
  -o plan_out
```

Use `--design crossed` when the same set of judges grades cached fixed answers across all systems and tasks. The script automatically computes variance components (G-study), ranks all affordable `n × k` allocations (D-study), checks leave-one-task / leave-one-judge sensitivity, compares against fixed baselines including pilot cost, and verifies the bundle by replay.

## Step 3: Compare judge rotation on a complete historical archive

When an archive has complete fixed-answer ratings across multiple judges, compare rotating judges across tasks versus using a single shared judge prefix at equal scoring depth:

```sh
python3 scripts/judge_rotation.py \
  --panel panel.csv --left ModelA --right ModelB \
  --fixed-answers --pilot 8 --pilot-depth 2 --depths 1 2 3
```

## Guardrails and output format

1. **Clarify the objective first:** This planner minimizes mean squared error of pairwise system score differences on a finite target panel. If the user actually wants pass^k reliability or an absolute threshold test, say so explicitly.
2. **Always show the full bill (new budget + pilot cost):** Compare the pilot-guided plan against fixed allocations that spend the combined budget directly without a pilot.
3. **Highlight fragility:** If leave-one-task or leave-one-judge deletion changes the chosen `n × k`, warn the user and show the runner-up fixed options.
4. **Deliver concise output:** Lead with the recommended `n tasks × k runs/judges`, projected RMSE, sensitivity verdict, and the paths to `report.html` and `report.md`.

## Detailed references

- Finite-panel G/D-study math, assumptions, and strict packet schema (`plan_measurement.py`): [references/design-study.md](references/design-study.md)
- Exact judge-rotation risk comparisons: [references/judge-rotation.md](references/judge-rotation.md)
