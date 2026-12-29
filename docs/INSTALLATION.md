# Installation & Migration Guide

EvalSkill can be installed either as **Agent Skills** (following the [Agent Skills specification](https://agentskills.io/specification)) or as a **standalone Python CLI** (`evalskill`) with no Node.js required.

---

## 1. Install as Coding-Agent Skills (Skills CLI)

From the project where you evaluate benchmarks:

```sh
# Install the flagship Benchmark Doctor skill
npx skills add ToadPresident/EvalSkill --skill benchmark-doctor

# Or install the other skills individually
npx skills add ToadPresident/EvalSkill --skill eval-budget-planner
npx skills add ToadPresident/EvalSkill --skill m2m-validity-audit

# Or install all three at once
npx skills add ToadPresident/EvalSkill
```

Specify `--agent <target>` for non-interactive setups, `--global` for user-wide installation, or `--copy` to avoid symlinks:

| Host | Skills CLI target | Manual project folder |
|---|---|---|
| Claude Code | `claude-code` | `.claude/skills/` |
| Codex | `codex` | `.agents/skills/` |
| Cursor | `cursor` | `.agents/skills/` or `.cursor/skills/` |
| Gemini CLI | `gemini-cli` | `.agents/skills/` or `.gemini/skills/` |
| GitHub Copilot | `github-copilot` | `.agents/skills/` or `.github/skills/` |
| OpenCode | `opencode` | `.agents/skills/` or `.opencode/skills/` |

### Skill Python dependencies

- **`benchmark-doctor`**: Judge, version, budget, cost, flag, and adapter checks use the **Python 3.10+ standard library**. Repeat comparisons (`quick_doctor.py repeats` / `answer_question.py`) require `jsonschema>=4.18`.
- **`eval-budget-planner`**: `python3 -m pip install -r requirements.txt` (`numpy>=1.24`, `jsonschema>=4.18`).
- **`m2m-validity-audit`**: `python3 -m pip install -r requirements.txt` (`numpy>=1.24`, `scipy>=1.10`, `jsonschema>=4.18`).

---

## 2. Install as a Python CLI (no Node.js needed)

```sh
# Run immediately with uvx
uvx --from git+https://github.com/ToadPresident/EvalSkill evalskill demo --overwrite

# Install the core CLI (Benchmark Doctor + repeats + adapters)
pip install "git+https://github.com/ToadPresident/EvalSkill"

# Install with numpy + scipy (Budget Planner + IRT + G-theory)
pip install "evalskill[stats] @ git+https://github.com/ToadPresident/EvalSkill"
```

---

## 3. Manual Skill Installation (no Node.js, no pip)

Download or clone this repository and copy any of the three self-contained folders into your host's skill folder:

- `skills/benchmark-doctor/`
- `skills/eval-budget-planner/`
- `skills/m2m-validity-audit/`

Keep each copied skill folder intact (`SKILL.md`, `scripts/`, `references/`, `schema/`, and `tools/` where present).

---

## 4. Invoking the Skills

Start a new session in your coding agent and ask directly (in English or Chinese):

- **Benchmark Doctor** (`/benchmark-doctor` or `$benchmark-doctor`):
  > *"Use benchmark-doctor to diagnose why our leaderboard flipped in `grades.csv` and tell me which tasks need regrading."*
- **Eval Budget Planner** (`/eval-budget-planner` or `$eval-budget-planner`):
  > *"Use eval-budget-planner to decide whether to run more tasks or more repeats per task with a budget of 48 runs and a setup cost of 2 per task."*
- **M2M Validity Audit** (`/m2m-validity-audit` or `$m2m-validity-audit`):
  > *"Use m2m-validity-audit to analyze CORE-Bench: summarize what it measures, the biggest validity gaps, and run any applicable trace diagnostics."*

---

## 5. Migrating from v5.x (`scientific-benchmark-validity`)

In **v6.0.0**, the monolithic `scientific-benchmark-validity` skill was split into three focused skills to cut context overhead, improve agent auto-triggering, and add zero-config CSV/JSONL/Inspect/lm-eval/SWE-bench support:

| v5.x capability | v6.0 skill | CLI equivalent |
|---|---|---|
| Benchmark Doctor, unequal repeats, matched records, future-target checks | `benchmark-doctor` | `evalskill doctor ...`, `evalskill repeats ...` |
| Finite-panel G/D-study planning, cost dominance, judge rotation | `eval-budget-planner` | `evalskill plan ...` |
| Five-dimension M2M report, T1–T8 trace traps, IRT, G-theory, paired retest | `m2m-validity-audit` | `evalskill audit ...` |

Need the exact legacy single-skill package? Pin `v5.1.0`:

```sh
npx skills add https://github.com/ToadPresident/EvalSkill/tree/v5.1.0/skills/scientific-benchmark-validity --copy --yes
```
