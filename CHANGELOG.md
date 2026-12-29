# Changelog

## 6.2.0 - 2026-12-29

Added ecosystem CI integration, browser playground, major eval-framework adapters, and full-leaderboard audit case study.

### Added
- **Composite GitHub Action (`action.yml`)**: Drop-in CI gate with sticky PR comments (`pr_comment.md` + `<!-- evalskill-xray -->`), `$GITHUB_STEP_SUMMARY` integration, and structured severity outputs.
- **Zero-upload Browser X-Ray Playground (`site/index.html` + GitHub Pages workflow)**: Client-side drag-and-drop CSV/JSONL/Promptfoo/Inspect/SWE-bench linter, interactive SVG charts, 3 live presets, and zero-data budget dominance calculator.
- **Promptfoo JSON & Inspect AI `.eval` ZIP adapters (`evalskill/adapters.py`)**: Native support for Promptfoo JSON exports, Inspect AI `.eval` archives (`header.json` + `samples/*.json`), and Langfuse CSV columns.
- **Pre-Publish Reviewer Defense Mode** inside `skills/benchmark-doctor/SKILL.md`.
- **Full 84-submission SWE-bench Lite missing-log audit (`docs/studies/swebench_lite_audit.md`)** with visual chart (`docs/assets/swebench-lite-84-audit.png`).

## 6.1.0 - 2026-12-29

Turned EvalSkill into a one-command **LLM Benchmark Linter & X-Ray** (`evalskill check`) with inline-SVG visual diagnostics and live real-benchmark adapters.

### Added
- **Unified one-command linter (`evalskill check` & `quick_doctor.py check`)**: Auto-detects eval structure and runs deterministic rules `E001`–`E004`, `W001`–`W006`, `I001`, and `P001`–`P003` with `--fail-on critical|warning` CI gate exit codes and colored terminal summary cards.
- **Offline inline-SVG X-Ray HTML reports (`evalskill/xray_visual.py`)**: Zero-JS, zero-CDN dashboards with Gap & Bounds Forest Plots, `pass@k` vs `pass^k` crossing curves, task-health stacked bars, KPI cards, and actionable record-ID chips.
- **Official `SWE-bench/experiments` `results.json` adapter & direct `https://` URL ingestion**: Run `evalskill check` directly against upstream public SWE-bench Lite/Verified submissions (`--total-tasks 300`) or CORE-Bench `runs.csv` without manual download or column overrides.
- **Real public benchmark showcases in `README.md`** (official SWE-bench Lite missing-log bounds & official CORE-Bench frontier repeat `pass@5`/`pass^5` flip + 33% pseudoreplication CI shrinkage).

## 6.0.0 - 2026-12-29

Major product redesign focused on usability, portability, and zero-friction adoption while preserving 100% of EvalSkill's deterministic verification guarantees.

### Breaking changes
- **Split monolithic skill into three focused, self-contained skills:**
  - `skills/benchmark-doctor` — judge drift, release diffs, budget-cap reversals, unequal repeats (`pass@1`/`pass@k`/`pass^k`/`first_all`), matched cost/flag/margin checks, and target replay.
  - `skills/eval-budget-planner` — zero-data cost-dominance checks, finite-panel G/D-study allocation with pilot-cost comparison, and judge-rotation risk analysis.
  - `skills/m2m-validity-audit` — full five-dimensional Measurement to Meaning (M2M) validity audit, deterministic trace checks (`T1`–`T8`), regularized 1PL/2PL IRT, G-theory, and paired retest forecasting.
- **Removed root Unix symlinks (`skill/`, `tools/`)** so Windows checkouts work out of the box without symlink privileges.
- **Removed controlled-study experiment harnesses and internal benchmark builders (`experiments/`, `valtrap_bench/`)** from the public release tree so the default branch stays a clean, installable tool and skills repository.

### Added
- **MIT License** (`LICENSE`) enabling open-source adoption, redistribution, and integration.
- **Standalone Python package & CLI (`pyproject.toml`, `evalskill`)**: run `evalskill doctor`, `evalskill repeats`, `evalskill plan`, `evalskill audit`, `evalskill convert`, and `evalskill demo` via `uvx` or `pip install` without requiring Node.js.
- **Zero-config format adapters (`evalskill/adapters.py`)**: ingest plain CSV, JSONL, JSON, **Inspect AI** eval logs, **lm-evaluation-harness** sample logs, and **SWE-bench** evaluation reports directly—auto-mapping column aliases, auto-hashing response text into UTF-8 SHA-256 digests, and preserving missing/errored outcomes as `ungraded`.
- **Standalone zero-config skill runners** (`quick_doctor.py`, `quick_plan.py`) bundled inside `benchmark-doctor` and `eval-budget-planner`, still invoking byte-exact `--verify` replay under the hood.
- **Five runnable examples (`examples/`)** and refreshed single-file HTML diagnostic reports with real rendered previews in `docs/assets/`.
- **Skill synchronization check (`scripts/sync_skills.py --check`)** and expanded CI verifying all three skills across six coding-agent targets.
- **Language-adaptive skill prompts**: all three skills now respond in the user's language by default instead of forcing English for non-English invocations.

### Earlier development milestones integrated into 6.0.0
- Conditional future-event target verification (`verify_future_target.py`) and archive judge-rotation comparison (`judge_rotation.py`).
- Historical matched-comparison target replay (`verify_question_target.py`), matched final-cost thresholds, paired grader flags, and marginal overlap bounds (`matched_records.py`).
- Finite-panel G/D-study budget planner (`plan_measurement.py`, `design_study.py`), cost-only dominance check, and leave-one-out sensitivity diagnostics.
- Benchmark Doctor (`benchmark_doctor.py`, `doctor_judge.py`, `doctor_version.py`, `doctor_budget.py`) with replayable Markdown/HTML/follow-up bundles.
- Regularized 1PL/2PL IRT (`irt_diagnostics.py`), G-theory (`g_theory.py`), deterministic trace primitives `T1`–`T8` (`audit_primitives.py`), paired retest forecasting (`transfer_report.py`), and artifact-bound metric reports (`metric_artifacts.py`, `render_metric_report.py`).

## 5.1.0 - 2026-10-15

- Added one-command installation for six coding-agent targets, manual installation, pinned-release instructions and a demonstration guide.
- Added real-report evidence-reference checks via `--report`, with explicit uninspected and unsupported-marker outcomes.
- Preserved all-ungraded systems/items as counts with undefined scores; checked conflicting condition declarations and malformed profile/registry input.
- Added optional versioned task inventories to detect tasks absent from all response rows.
- Added 15 synthetic regressions (37 total) and installation/byte-identity CI across Linux, macOS and Windows.

## 5.0.0 - 2026-10-15

- Added a measurement profile and explicit routing from claim/evidence requirements to eligible analyses.
- Added standard-library CSV auditing, binary response/repetition diagnostics, and conditional paired task/cluster bootstrap intervals.
- Added evidence-record integrity checks while keeping factual and inferential review distinct.
- Added 22 synthetic software tests.

## 4.0.0 - 2026-10-15

Preserved baseline: clause-level fact checks, explicit rating reasons, consequential-use consistency, compact complete reports, and source/implementation attribution.
