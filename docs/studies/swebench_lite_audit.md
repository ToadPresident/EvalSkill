# Full-Leaderboard Audit: Missing Evaluation Logs Across All 84 Official SWE-bench Lite Submissions

**Date:** 2026-12-29 · **Upstream source:** [`SWE-bench/experiments/evaluation/lite`](https://github.com/SWE-bench/experiments/tree/main/evaluation/lite) (84/84 submissions, 300 tasks each)

![SWE-bench Lite 84-Submission Missing-Log Audit](../assets/swebench-lite-84-audit.png)

## Summary Findings

When a benchmark leaderboard treats tasks without container evaluation logs (`no_logs`) as guaranteed failures (`0`), every submission gets a single clean point score. Preserving `no_logs` as **ungraded** instead yields the assumption-free completion interval `[resolved / 300, (resolved + no_logs) / 300]`:

| Metric across 84 official Lite submissions | Value |
|---|---:|
| Submissions fetched from `SWE-bench/experiments` | **84 / 84** (0 skipped) |
| Submissions with `no_logs > 0` | **16 / 84 (19.0%)** |
| Submissions with `no_generation > 0` | **68 / 84 (81.0%)** |
| Strictly ranked pairs whose intervals overlap under `no_logs` bounds | **95 / 3,468 (2.7%)** |
| **Adjacent** strictly ranked pairs left unresolved under `no_logs` bounds | **7 / 66 (10.6%)** |
| Largest single-submission `no_logs` uncertainty span | **+14.0 pp** (42 tasks) |

## Submissions with Largest Missing-Log Uncertainty

| Official Submission | Published Resolved | `no_logs` Tasks | Exact Completion Bounds | Higher-Ranked Submissions Overlapped |
|---|---:|---:|---:|---:|
| `20240820_honeycomb` | 115 / 300 (38.3%) | 42 | **[38.3%, 52.3%]** (+14.0 pp) | 26 |
| `20250310_codefuse-cgm` | 132 / 300 (44.0%) | 29 | **[44.0%, 53.7%]** (+9.7 pp) | 14 |
| `20240806_SuperCoder2.0` | 102 / 300 (34.0%) | 24 | **[34.0%, 42.0%]** (+8.0 pp) | 18 |
| `20240908_infant_gpt4o` | 90 / 300 (30.0%) | 15 | **[30.0%, 35.0%]** (+5.0 pp) | 11 |
| `20250515_codartai` | 125 / 300 (41.7%) | 14 | **[41.7%, 46.3%]** (+4.7 pp) | 6 |
| `20241117_moatless_claude-3.5-sonnet-20241022` | 115 / 300 (38.3%) | 10 | **[38.3%, 41.7%]** (+3.3 pp) | 9 |
| `20240925_hyperagent_lite1` | 76 / 300 (25.3%) | 7 | **[25.3%, 27.7%]** (+2.3 pp) | 7 |

## Important Methodological Note

In `SWE-bench/experiments`, `no_logs` records tasks that lack a container evaluation log. This can happen for several distinct reasons—including patches that failed to apply cleanly, container build/runtime errors, timeouts, or omitted runs. **EvalSkill does not assume `no_logs` tasks would have passed.** Instead, reporting exact assumption-free bounds separates rankings that hold regardless of missing logs from rankings that depend on how unlogged outcomes are scored.

## Reproduce Any Pair in 1 Command

Compare any two official submissions directly against upstream GitHub without downloading files manually:

```sh
evalskill check \
  "codefuse-cgm=https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/lite/20250310_codefuse-cgm/results/results.json" \
  "sweagent-claude3.7=https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/lite/20250226_sweagent_claude-3-7-sonnet-20250219/results/results.json" \
  --total-tasks 300 --fail-on critical
```
