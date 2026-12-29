# EvalSkill

### Stop shipping fake LLM leaderboard wins.

**The deterministic linter & X-Ray for AI benchmarks—catch missing-grade illusions, judge drift, `pass@k` vs `pass^k` flips, pseudoreplication, and wasted eval budgets in one command or straight inside your coding agent.**

[![License: MIT](https://img.shields.io/badge/License-MIT-18181b.svg)](LICENSE)
[![Live Playground](https://img.shields.io/badge/Live_Playground-Try_in_Browser-2563eb.svg)](https://toadpresident.github.io/EvalSkill/)
[![GitHub Action](https://img.shields.io/badge/GitHub_Action-CI_Gate-059669.svg)](#github-action-ci-gate--pr-comments)
[![Agent Skills](https://img.shields.io/badge/Agent_Skills-3_skills-18181b.svg)](#coding-agent-skills)
[![CI](https://github.com/ToadPresident/EvalSkill/actions/workflows/check.yml/badge.svg)](https://github.com/ToadPresident/EvalSkill/actions/workflows/check.yml)

<p align="center">
  <a href="https://toadpresident.github.io/EvalSkill/"><b>Try the zero-upload Browser Playground →</b></a> &nbsp;·&nbsp;
  <a href="docs/studies/swebench_lite_audit.md"><b>Read the 84-submission SWE-bench Lite Audit →</b></a>
</p>

<p align="center">
  <img src="docs/assets/hero-terminal-xray.png" alt="evalskill check catching a missing-grade ranking illusion on official SWE-bench Lite submissions" width="900">
</p>

---

## Try it in 10 seconds

```sh
# 1. Lint any eval log directly via uvx (zero install, no Node.js required)
uvx --from git+https://github.com/ToadPresident/EvalSkill evalskill demo --overwrite

# 2. Or add Benchmark Doctor straight into Claude Code, Codex, Cursor, Gemini CLI, Copilot, or OpenCode
npx skills add ToadPresident/EvalSkill --skill benchmark-doctor
```

Use it as a **pre-publish CI gate** before shipping a model blog post, leaderboard update, or paper table:

```sh
evalskill check your_eval_results.csv --fail-on critical
```

---

## Caught in the Wild (Real Public Benchmarks · 100% Reproducible)

### 1. Official SWE-bench Lite: 29 missing logs turn an unresolved race into a "-4.00 pp loss"

Run this exact command—EvalSkill fetches the two official public `results.json` files straight from [`SWE-bench/experiments`](https://github.com/SWE-bench/experiments) (`20250310_codefuse-cgm` vs `20250226_sweagent_claude-3-7-sonnet-20250219`) and audits all 300 tasks in 2 seconds:

```sh
evalskill check \
  "codefuse-cgm=https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/lite/20250310_codefuse-cgm/results/results.json" \
  "sweagent-claude3.7=https://raw.githubusercontent.com/SWE-bench/experiments/main/evaluation/lite/20250226_sweagent_claude-3-7-sonnet-20250219/results/results.json" \
  --total-tasks 300 --benchmark "SWE-bench Lite (Official Public Submissions)" -o out/swebench
```

- **Surface leaderboard (treating `no_logs` as 0):** `codefuse-cgm` `44.00%` vs `sweagent-claude3.7` `48.00%` → **−4.00 pp**
- **EvalSkill X-Ray (`[E001] CRITICAL`):** Preserving the **29 `no_logs` tasks** as ungraded gives exact completion bounds of **`[-4.00, +5.67] pp`** (crossing `0`) and exports all 29 exact instance IDs (`astropy__astropy-14182`, `django__django-10924`, …) into `follow_up.json`.

<p align="center">
  <img src="docs/assets/xray-swebench-lite.png" alt="EvalSkill X-Ray visual HTML report on real official SWE-bench Lite submissions showing E001 missing-grade bounds" width="880">
</p>

<details>
<summary><b>Full-Leaderboard Audit: 16/84 official SWE-bench Lite submissions have <code>no_logs &gt; 0</code> (10.6% of adjacent ranks ambiguous)</b></summary>

We scanned all **84/84** official submissions in [`SWE-bench/experiments/evaluation/lite`](https://github.com/SWE-bench/experiments/tree/main/evaluation/lite): **16/84 (19.0%)** contain missing container logs (`no_logs > 0`, up to 42 tasks / +14.0 pp), leaving **7/66 (10.6%)** adjacent strictly ranked pairs and **95/3,468** overall pairs unresolved under exact completion bounds. Read the full breakdown in [`docs/studies/swebench_lite_audit.md`](docs/studies/swebench_lite_audit.md).

<p align="center">
  <img src="docs/assets/swebench-lite-84-audit.png" alt="Full audit of 84 official SWE-bench Lite submissions showing missing-log uncertainty intervals" width="880">
</p>

</details>

### 2. Official CORE-Bench Reliability Runs: `pass@5` and `pass^5` crown opposite frontier models + 33% CI shrinkage

On the public 39-task × 5-repeat reliability logs from [`nnadgi01/corebench-analysis`](https://github.com/nnadgi01/corebench-analysis) comparing `codex|gpt-5` vs `codex|gpt-5.3-codex`:

```sh
evalskill check https://raw.githubusercontent.com/nnadgi01/corebench-analysis/main/data/runs.csv \
  --condition reliability \
  --left "codex|gpt-5|reasoning_effort=medium" \
  --right "codex|gpt-5.3-codex|reasoning_effort=medium" \
  --benchmark "CORE-Bench (Official Public Reliability Runs)" -o out/corebench
```

In one pass, `evalskill check` catches **three distinct statistical warnings**:
- **`[W001]` Winner flip:** `codex|gpt-5` wins **`pass@5` (`100.0%` vs `97.4%`, `+2.56 pp`)**, while `codex|gpt-5.3-codex` wins **`pass^5` (`89.7%` vs `76.9%`, `−12.82 pp`)** on the exact same 39 tasks.
- **`[W003]` Pseudoreplication:** Treating 195 repeated rows as independent shrinks the 95% CI by **33%** (`[-7.69, +1.54]` pp vs task-clustered `[-9.74, +4.10]` pp).
- **`[W004]` Ceiling saturation:** **3/7** frontier configs in the split exceed 95% (one hits `100.0%`).

<details>
<summary><b>View full inline-SVG X-Ray HTML report for CORE-Bench (pass@k vs pass^k crossing chart)</b></summary>

<p align="center">
  <img src="docs/assets/xray-corebench-repeats.png" alt="EvalSkill X-Ray visual report on official CORE-Bench reliability runs showing pass@k vs pass^k crossing chart and W001/W003/W004 warnings" width="880">
</p>

</details>

<details>
<summary><b>View Judge-Switch Illusion X-Ray (hash-matched fixed answers vs regenerated outputs)</b></summary>

```sh
evalskill demo -o out/demo --overwrite
```

<p align="center">
  <img src="docs/assets/xray-judge-drift.png" alt="EvalSkill X-Ray report exposing regenerated answers and missing grades during a judge upgrade" width="880">
</p>

</details>

---

## What `evalskill check` Catches (Deterministic Rules)

Every check uses exact finite-sample combinatorics, SHA-256 content hashes, or task-clustered resampling—**zero LLM guessing**.

| Rule | Severity | What it catches |
|---|---|---|
| **`E001`** | CRITICAL | **Missing-grade ranking illusion** — `ungraded`, `error_ids`, timeouts, or `no_logs` silently scored as `0` make an unresolved ranking look decisive |
| **`E002`** | CRITICAL | **Judge-switch answer drift** — regrading logs mix regenerated answers (changed SHA-256 hashes) or missing scores with fixed-answer comparisons |
| **`E003`** | CRITICAL | **Delivery vs. state reversal** — timely submission at a step cap and passing workspace state pick opposite winners across all missing-field completions |
| **`E004`** | CRITICAL | **Mismatched denominators** — systems share fewer than 80% of evaluated tasks |
| **`W001`** | WARNING | **`pass@k` vs. `pass^k` winner flip** — best-of-`k` capability and all-of-`k` reliability favor opposite systems |
| **`W002`** | WARNING | **Unequal trial depth bias** — different attempt counts per task skew raw `pass@k` unless matched at common depths |
| **`W003`** | WARNING | **Pseudoreplication CI shrinkage** — treating repeated trials as independent artificially narrows 95% confidence intervals |
| **`W004`** | WARNING | **Ceiling saturation** — frontier models cluster ≥ 95%, compressing rankings onto a tiny tail of tasks |
| **`W006`** | WARNING | **Score-field disagreement** — conflicting binary outcome columns in the same table (e.g. `successful` vs `harness_successful`) |
| **`I001`** | INFO | **Zero-data budget hint** — flags when adding distinct tasks weakly dominates rerunning the same tasks under zero setup cost |

---

## Works Directly on Your Existing Eval Logs

Pass local files or `label=https://...` URLs with no hand-written JSON manifests:

- **Plain CSV / JSONL / JSON** (including **Langfuse** CSV exports) — auto-maps common column aliases (`model`/`system`/`config_label`/`provider`, `task_id`/`capsule_id`/`instance_id`/`doc_id`/`trace_id`, `score`/`successful`/`passed`/`resolved`, `output`/`response` → auto UTF-8 SHA-256)
- **Promptfoo** — native JSON output (`results.results[]` or flat `results[]`), preserving provider errors as `ungraded` and hashing responses automatically
- **Inspect AI** — both native `.eval` ZIP archives (`header.json` + `samples/*.json`) and exported `.json` logs
- **SWE-bench** — both official `SWE-bench/experiments` `results.json` (`resolved`, `no_logs`, `no_generation`) and harness evaluation reports (`resolved_ids`, `error_ids`, `unresolved_ids`)
- **lm-evaluation-harness** — sample `.jsonl` and results `.json` files

---

## GitHub Action (CI Gate + Sticky PR Comments)

Add 6 lines to any model or prompt workflow to automatically post a sticky X-Ray summary comment on pull requests and block merges when critical evaluation illusions (`E001`–`E004`) appear:

```yaml
- uses: ToadPresident/EvalSkill@v6.2.0
  with:
    inputs: promptfoo_results.json
    fail-on: critical
    post-pr-comment: true
```

Outputs include `critical-count`, `warning-count`, `report-html`, `summary-json`, and `pr-comment-md` (also written automatically to `$GITHUB_STEP_SUMMARY`). See [`action.yml`](action.yml).

```sh
# Install CLI permanently (add [stats] for numpy/scipy budget planning, IRT & G-theory)
pip install "git+https://github.com/ToadPresident/EvalSkill"
pip install "evalskill[stats] @ git+https://github.com/ToadPresident/EvalSkill"

# Zero-data check: should you skip a pilot run and spend your whole budget on distinct tasks?
evalskill plan budget-only --design nested --target-tasks 100 --target-depth 5 --budget 60 --setup 0 --unit 1

# Non-zero setup cost: optimize tasks x runs from a balanced pilot CSV (G/D-study + leave-one-out check)
evalskill plan allocate examples/04_eval_budget_planning/pilot.csv \
  --budget 48 --setup 2 --unit 1 --target-tasks 100 --target-depth 4 --synthetic -o out/plan
```

---

## Coding-Agent Skills

Install one focused skill or all three (compatible with **Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot, and OpenCode**):

```sh
npx skills add ToadPresident/EvalSkill --skill benchmark-doctor      # Recommended default
npx skills add ToadPresident/EvalSkill --skill eval-budget-planner   # Tasks vs repeats budget planning
npx skills add ToadPresident/EvalSkill --skill m2m-validity-audit    # Deep M2M + IRT + G-theory audits
```

| Skill | Best for | Entrypoint |
|---|---|---|
| **[`benchmark-doctor`](skills/benchmark-doctor/SKILL.md)** | Daily eval sanity checks, leaderboard flips, missing logs, `pass@k` vs `pass^k`, CI gating | `quick_doctor.py check` |
| **[`eval-budget-planner`](skills/eval-budget-planner/SKILL.md)** | Deciding tasks × runs/judges under a fixed budget, pilot cost trade-offs, judge rotation | `quick_plan.py budget-only \| allocate` |
| **[`m2m-validity-audit`](skills/m2m-validity-audit/SKILL.md)** | Paper-level five-dimension M2M validity audits, trace traps `T1`–`T8`, 1PL/2PL IRT, G-theory, paired retest forecasting | `tools/audit_primitives.py`, `irt_diagnostics.py`, `g_theory.py` |

Ask your agent directly in English or Chinese:
> *"Use benchmark-doctor to run an X-Ray check on `run_a.json` and `run_b.json` and tell me if the ranking flip is real."*
> *"用 benchmark-doctor 给这份评测日志做一次 X-Ray 体检，看看有没有缺失分算 0 分或伪重复问题。"*

---

## Examples, Docs & Verification

- **5 offline runnable examples:** [`examples/README.md`](examples/README.md) (judge drift, unequal repeats, budget-cap reversal, G/D-study planning, SWE-bench/Inspect adapters)
- **Docs:** [Installation & Migration](docs/INSTALLATION.md) · [3-Minute Demo](docs/DEMO.md) · [Validation Scope](VALIDATION.md) · [Changelog](CHANGELOG.md)
- **Tests:** `python3 -m pytest tests/` (335+ unit, adapter, linter, SVG, and replay-tamper checks) and `python3 scripts/check_installation.py` across Linux, macOS, and Windows.
- **Earlier single-skill tags:** [v5.1.0](https://github.com/ToadPresident/EvalSkill/tree/v5.1.0), [v5.0.0](https://github.com/ToadPresident/EvalSkill/tree/v5.0.0), [v4.0.0](https://github.com/ToadPresident/EvalSkill/tree/v4.0.0).

## License & Attribution

[MIT License](LICENSE). The deep validity-audit skill builds on [Measurement to Meaning](https://arxiv.org/abs/2505.10573v4) (independent implementation, not an official M2M release) and [AI Measurement Science](https://aims.stanford.edu/). Public benchmark examples fetch original files directly from their upstream repositories without redistributing third-party datasets.
