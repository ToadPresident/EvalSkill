# Runnable Examples

Every example below is a labelled synthetic fixture designed to reproduce a real failure mode in AI benchmark evaluation. Each runs in under 2 seconds with `evalskill` (or with the standalone skill scripts under `skills/`).

## 1. Judge-Drift Illusion (`01_judge_drift_illusion/`)

Switching from `Judge-v1` to `Judge-v2` appears to flip the leaderboard (`Alpha-70B` drops behind `Beta-70B`). Running Benchmark Doctor isolates hash-matched fixed answers from regenerated outputs and missing grades:

```sh
evalskill doctor judge examples/01_judge_drift_illusion/grades.csv \
  --scale 1,10 --benchmark "Arena-Eval-Demo" --synthetic \
  -o /tmp/evalskill_ex1 --overwrite
```

## 2. Unequal Repeats & `pass@k` vs `pass^k` Flip (`02_unequal_repeats_pass_k/`)

`Agent-Reliable` was run 3 times per task (with 1 ungraded attempt); `Agent-Volatile` was run 5 times per task. Compare both at common depths (`k = 1..3`) across `pass@1`, `pass@k` (`any`), `pass^k` (`all`), and ordered prefix (`first_all`):

```sh
evalskill repeats examples/02_unequal_repeats_pass_k/runs.csv \
  --benchmark "Coding-Agent-Demo" --synthetic \
  -o /tmp/evalskill_ex2 --overwrite
```

## 3. Budget-Cap Delivery Reversal (`03_budget_cap_reversal/`)

At a 30-step cap, `Agent-Careful` wins on timely submissions while `Agent-Marathon` wins on passing workspace state at the stop. Check whether the reversal holds across all missing-field completions:

```sh
evalskill doctor budget examples/03_budget_cap_reversal/capped_runs.csv \
  --cap 30 --benchmark "SWE-Cap-Demo" --synthetic \
  -o /tmp/evalskill_ex3 --overwrite
```

## 4. Finite Eval Budget Planning (`04_eval_budget_planning/`)

First check whether you even need a pilot when setup cost is zero:

```sh
evalskill plan budget-only --design nested --target-tasks 100 --target-depth 4 --budget 48 --setup 0 --unit 1
```

Then plan with a non-zero setup cost (`--setup 2`) from a balanced 6-task × 3-run pilot:

```sh
evalskill plan allocate examples/04_eval_budget_planning/pilot.csv \
  --budget 48 --setup 2 --unit 1 --target-tasks 100 --target-depth 4 \
  --benchmark "Eval-Plan-Demo" --synthetic \
  -o /tmp/evalskill_ex4 --overwrite
```

## 5. Framework Adapters: SWE-bench & Inspect AI (`05_framework_adapters/`)

Compare two SWE-bench evaluation reports directly while preserving `error_ids` as ungraded instead of silently scoring infrastructure errors as zero:

```sh
evalskill repeats \
  examples/05_framework_adapters/swebench_alpha.json \
  examples/05_framework_adapters/swebench_beta.json \
  --metrics single --synthetic \
  -o /tmp/evalskill_ex5 --overwrite
```

Convert an Inspect AI eval log into a normalized CSV:

```sh
evalskill convert examples/05_framework_adapters/inspect_model_x.json -o /tmp/inspect_normalized.csv
```
