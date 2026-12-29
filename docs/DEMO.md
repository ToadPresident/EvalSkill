# 3-Minute Demo Guide

Show the value of EvalSkill in three concrete steps—zero hand-written manifests, deterministic verified output, and an HTML report ready to open in a browser.

## 1. Run the judge-drift illusion demo (30 seconds)

```sh
evalskill demo -o /tmp/evalskill-demo --overwrite
```

Open `/tmp/evalskill-demo/report.html` (or read the terminal summary):
- **Surface leaderboard:** `Alpha-70B` drops from `8.08` to `6.89` while `Beta-70B` rises from `6.50` to `7.50`.
- **Benchmark Doctor diagnosis:** On the 7 items with identical answer hashes, `Alpha-70B` still leads `+1.43`. Two items had silently regenerated outputs and three `Alpha-70B` items timed out (`ungraded`). `follow_up.json` lists the exact 7 system-item records to check next.

## 2. Show the `pass@k` vs `pass^k` flip on unequal trials (45 seconds)

```sh
evalskill repeats examples/02_unequal_repeats_pass_k/runs.csv --synthetic -o /tmp/evalskill-repeats --overwrite
```

Point out how the exact same data makes `Agent-Volatile` (5 runs/task) win **`At least one of 3` (`pass@3`) by +27.5 pp** while `Agent-Reliable` (3 runs/task, 1 ungraded) dominates **`All of 3` (`pass^3`) by +43.3 to +51.7 pp**.

## 3. Show the zero-data budget check (30 seconds)

```sh
evalskill plan budget-only --design nested --target-tasks 100 --target-depth 5 --budget 60 --setup 0 --unit 1
```

Result: **Skip the pilot**—with zero setup cost under a nested design, `60 tasks × 1 run` weakly dominates deeper balanced allocations for every nonnegative variance decomposition.

Then show how adding a setup cost (`--setup 2`) changes the trade-off using a real balanced pilot:

```sh
evalskill plan allocate examples/04_eval_budget_planning/pilot.csv \
  --budget 48 --setup 2 --unit 1 --target-tasks 100 --target-depth 4 \
  --synthetic -o /tmp/evalskill-plan --overwrite
```

## 4. Show Agent Skill portability (45 seconds)

In an empty workspace:

```sh
npx skills add ToadPresident/EvalSkill --skill benchmark-doctor --agent claude-code --copy --yes
```

Ask your coding agent:
> *"Use benchmark-doctor on `examples/05_framework_adapters/swebench_alpha.json` and `swebench_beta.json`. Keep `error_ids` ungraded and tell me if the ranking is resolved."*

The agent runs `scripts/quick_doctor.py repeats`, preserves the 2 infrastructure errors in `swebench_alpha.json` as `ungraded`, and reports the exact completion range `[-10.00, +10.00]` pp instead of a false `-10 pp` loss.
