# EvalSkill

**Catch leaderboard illusions, judge drift, missing-grade traps, and wasted eval budgets—in one command or straight inside your coding agent.**

[![License: MIT](https://img.shields.io/badge/License-MIT-black.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](pyproject.toml)
[![Agent Skills](https://img.shields.io/badge/Agent_Skills-3_skills-18181b.svg)](#three-focused-agent-skills)
[![CI](https://github.com/ToadPresident/EvalSkill/actions/workflows/check.yml/badge.svg)](https://github.com/ToadPresident/EvalSkill/actions/workflows/check.yml)

EvalSkill is a suite of **deterministic Python diagnostics** and **portable coding-agent skills** (Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot, OpenCode) that stop subtle evaluation bugs before they make it into your paper, launch blog, or model release decision.

---

## Why EvalSkill? (One real failure mode in 15 seconds)

Suppose you upgrade your LLM judge from `Judge-v1` to `Judge-v2`. The leaderboard flips:

| What naive averages show | What EvalSkill catches in 1 second |
|---|---|
| `Alpha-70B` drops from **8.08 → 6.89**<br>`Beta-70B` rises from **6.50 → 7.50**<br>Matched-ID gap flips from **+1.56 → −0.22** (*"Beta wins!"*) | • On **hash-matched fixed answers** (`7/12`), `Alpha-70B` **still leads +1.43** (`8.00` vs `6.57`)<br>• **2 tasks** (`task_08`, `task_11`) silently had regenerated outputs<br>• **3 tasks** (`task_09`, `task_10`, `task_12`) timed out (`ungraded`) for `Alpha-70B`<br>• Outputs exact completion bounds, exact cutoff (`> 16`), and a machine-readable `follow_up.json` |

```sh
evalskill doctor judge examples/01_judge_drift_illusion/grades.csv --scale 1,10 --synthetic -o out/judge
```

<p align="center">
  <img src="docs/assets/benchmark-doctor-judge.png" alt="EvalSkill Benchmark Doctor HTML report showing judge drift illusion vs hash-matched fixed answers" width="880">
</p>

<details>
<summary><b>See another trap: unequal repeat counts flipping <code>pass@k</code> vs <code>pass^k</code></b></summary>

When `Agent-Reliable` (3 runs/task, 1 ungraded) is compared against `Agent-Volatile` (5 runs/task), `Agent-Volatile` wins **`pass@3` (`At least one of 3`) by +27.50 pp**, while `Agent-Reliable` dominates **`pass^3` (`All of 3`) by +43.33 to +51.67 pp**—on the exact same records:

```sh
evalskill repeats examples/02_unequal_repeats_pass_k/runs.csv --synthetic -o out/repeats
```

<p align="center">
  <img src="docs/assets/repeat-comparison.png" alt="EvalSkill repeat comparison table contrasting pass@k and pass^k with unequal trial counts" width="880">
</p>

</details>

---

## Quick Start

### Option A: Use inside your Coding Agent (Skills CLI)

Install the flagship **`benchmark-doctor`** skill (works in Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot, and OpenCode):

```sh
npx skills add ToadPresident/EvalSkill --skill benchmark-doctor
```

Or install all three skills at once:

```sh
npx skills add ToadPresident/EvalSkill
```

Then ask your agent in English or Chinese:
> *"Use benchmark-doctor to check why my leaderboard flipped in `grades.csv` and list which task IDs I need to regrade."*
> *"用 benchmark-doctor 帮我检查 `swebench_a.json` 和 `swebench_b.json`，不要把 error_ids 算成 0 分，看看差距还稳不稳。"*

### Option B: Run directly as a Python CLI (no Node.js required)

Try the built-in demo immediately with `uvx` or `pip`:

```sh
# Zero-install run via uvx
uvx --from git+https://github.com/ToadPresident/EvalSkill evalskill demo --overwrite

# Or install locally
pip install "git+https://github.com/ToadPresident/EvalSkill"
evalskill demo --overwrite
```

Want numpy/scipy extras for budget planning, IRT saturation, and G-theory?

```sh
pip install "evalskill[stats] @ git+https://github.com/ToadPresident/EvalSkill"
```

---

## Three Focused Agent Skills

EvalSkill splits evaluation work into three compact, self-contained skills so your agent loads only what it needs:

| Skill | When to use it | Key capabilities |
|---|---|---|
| **[`benchmark-doctor`](skills/benchmark-doctor/SKILL.md)** | *"Why did my score or ranking change?"* | Judge-change answer-hash checks, missing/timeout completion bounds, release manifest diffs, step/turn cap reversals, unequal-depth `pass@1`/`pass@k`/`pass^k` comparisons, USD cost thresholds, paired grader flags |
| **[`eval-budget-planner`](skills/eval-budget-planner/SKILL.md)** | *"Should I add more tasks or rerun the same ones?"* | Zero-data cost-dominance check (tells you when to **skip the pilot**), finite-panel G/D-study allocation with setup & pilot costs, leave-one-out sensitivity checks, rotating vs shared judge risk |
| **[`m2m-validity-audit`](skills/m2m-validity-audit/SKILL.md)** | *"What does this benchmark actually measure?"* | Full Measurement to Meaning (M2M) five-dimension audit, 8 deterministic trace traps (`T1`–`T8`), regularized 1PL/2PL IRT ceiling checks, G-theory judge variance, paired retest forecasting, artifact-bound `audit_summary.json` |

---

## Works Directly on Your Existing Eval Logs

No hand-authored JSON manifests or manual SHA-256 hashing required for everyday work. Pass your raw files straight to `evalskill` (or `quick_doctor.py` / `quick_plan.py` inside an installed skill):

- **Plain CSV / JSONL / JSON** — auto-maps common column aliases (`model`/`system`/`agent`, `task_id`/`instance_id`/`doc_id`, `passed`/`resolved`/`score`, `output`/`response` → auto UTF-8 SHA-256)
- **SWE-bench evaluation reports** — preserves `error_ids` / `incomplete_ids` as `ungraded` instead of silently scoring infrastructure errors as zero
- **Inspect AI eval logs** — extracts model, epochs, scorer values, errors, and completion hashes
- **lm-evaluation-harness sample logs** — extracts `doc_id`, metrics (`exact_match`, `acc`, `acc_norm`), and response hashes

```sh
# Compare two SWE-bench reports directly without turning error_ids into 0s
evalskill repeats \
  examples/05_framework_adapters/swebench_alpha.json \
  examples/05_framework_adapters/swebench_beta.json \
  --metrics single --synthetic -o out/swebench

# Check whether you even need a pilot run before spending budget (zero data)
evalskill plan budget-only \
  --design nested --target-tasks 100 --target-depth 5 \
  --budget 60 --setup 0 --unit 1

# Plan tasks x runs from a balanced pilot CSV when setup costs matter
evalskill plan allocate examples/04_eval_budget_planning/pilot.csv \
  --budget 48 --setup 2 --unit 1 --target-tasks 100 --target-depth 4 \
  --synthetic -o out/plan

# Convert Inspect AI / lm-eval / SWE-bench logs to a normalized CSV
evalskill convert examples/05_framework_adapters/inspect_model_x.json -o out/inspect.csv
```

Need paper-grade audit provenance? Every zero-config command still saves its immutable `packet/` (`profile.json`, `request.json`, SHA-256 digests) and verifies the rendered Markdown, HTML, and `question_summary.json` by byte-exact replay—or you can call the underlying strict scripts directly with `--verify`.

---

## Runnable Examples

Explore 5 end-to-end examples under [`examples/`](examples/README.md):

1. [`01_judge_drift_illusion`](examples/01_judge_drift_illusion/) — Grader switch appears to flip the leaderboard; hash matching exposes regenerated answers and missing grades.
2. [`02_unequal_repeats_pass_k`](examples/02_unequal_repeats_pass_k/) — 3 runs vs 5 runs on coding tasks; `pass@3` and `pass^3` favor opposite agents.
3. [`03_budget_cap_reversal`](examples/03_budget_cap_reversal/) — Timely submission vs passing workspace state produces a robust ranking reversal at `cap=30`.
4. [`04_eval_budget_planning`](examples/04_eval_budget_planning/) — Cost-only dominance check + pilot-based G/D-study budget allocation with setup fees.
5. [`05_framework_adapters`](examples/05_framework_adapters/) — Direct ingestion of SWE-bench evaluation reports and Inspect AI logs.

---

## Verification, Docs & Research Archive

- **Software & packaging tests:** `python3 -m pytest tests/` runs 340+ unit, schema, adapter, and replay-tamper checks; `python3 scripts/check_installation.py` verifies all 3 skills across 6 coding-agent targets on Linux, macOS, and Windows.
- **Documentation:** [Installation & Migration](docs/INSTALLATION.md) · [3-Minute Demo Guide](docs/DEMO.md) · [Validation Scope & Limits](VALIDATION.md) · [Changelog](CHANGELOG.md)
- **Release archive:** Earlier single-skill distributions remain pinned at tagged releases ([v5.1.0](https://github.com/ToadPresident/EvalSkill/tree/v5.1.0), [v5.0.0](https://github.com/ToadPresident/EvalSkill/tree/v5.0.0), [v4.0.0](https://github.com/ToadPresident/EvalSkill/tree/v4.0.0)).

## Citation & License

Released under the [MIT License](LICENSE).

The validity-audit skill builds on [Measurement to Meaning: A Validity-Centered Framework for AI Evaluation](https://arxiv.org/abs/2505.10573v4) (an independent open-source implementation, not an official release by the M2M authors) and methods from [AI Measurement Science](https://aims.stanford.edu/). See [rule provenance](skills/m2m-validity-audit/references/rule-provenance.md) for complete source attributions.
