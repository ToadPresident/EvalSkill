---
name: benchmark-doctor
description: Lint and X-Ray LLM benchmark logs in one command to catch fake leaderboard wins—missing/error grades scored as zero, judge-switch answer drift, benchmark release diffs, unequal pass@k vs pass^k flips, pseudoreplication, ceiling saturation, and step-cap reversals. Works directly on CSV, JSONL, SWE-bench, Promptfoo, Inspect AI (.eval/.json), and lm-eval logs.
metadata:
  version: "6.2.0"
  compatibility: Any Agent Skills host (Claude Code, Codex, Cursor, Gemini CLI, Copilot, OpenCode). Requires Python 3.10+. Repeat comparisons require jsonschema>=4.18; check/judge/version/budget/cost diagnostics run on the Python standard library alone.
---

# Benchmark Doctor (Eval Linter & X-Ray)

Diagnose leaderboard shifts, missing-grade illusions, grading drift, `pass@k` vs `pass^k` flips, and pseudoreplication using deterministic Python checks. **Respond in the user's language** unless they ask otherwise. Lead with the headline verdict, exact denominator, and the smallest list of records worth checking next.

Resolve all bundled scripts and references from this `SKILL.md` directory, and write output bundles into the user's workspace (never inside the installed skill folder).

## Default first move: run the unified X-Ray linter

Whenever the user hands you eval CSV/JSONL files, SWE-bench `results.json` / reports, Inspect AI logs, or lm-eval sample logs, start with **one command**:

```sh
python3 scripts/quick_doctor.py check <logs...> -o <out_dir> --overwrite
```

It auto-detects the format and structure, runs every applicable deterministic rule (`E001` missing-grade flip, `E002` judge-switch answer drift, `E003` delivery-cap reversal, `E004` denominator mismatch, `W001` `pass@k` vs `pass^k` flip, `W002` unequal trial depths, `W003` pseudoreplication CI shrinkage, `W004` ceiling saturation, `W006` score-field disagreement), and renders an offline **inline-SVG visual HTML report (`xray_report.html`)** plus `follow_up.json`. Pass `--fail-on critical` when using it as a CI gate.

## Focused commands (when you need a specific replay bundle)

| User question | Zero-config command (from this skill directory) |
|---|---|
| Full X-Ray auto-lint (recommended default) | `python3 scripts/quick_doctor.py check <logs...> -o <out_dir>` |
| Leaderboard flipped after switching LLM judges | `python3 scripts/quick_doctor.py judge <data.csv\|jsonl> -o <out_dir>` |
| Comparing scores across two benchmark versions | `python3 scripts/quick_doctor.py version <manifest.csv\|json> -o <out_dir>` |
| Step/turn cap or timely-submission rule flipped the winner | `python3 scripts/quick_doctor.py budget <runs.csv\|jsonl> --cap 30 -o <out_dir>` |
| Detailed common-depth `pass@1`/`pass@k`/`pass^k`/`first_all` table | `python3 scripts/quick_doctor.py repeats <logs...> -o <out_dir>` |
| Single-run cost cap, paired grader flags, or marginal totals | `python3 scripts/matched_records.py cost\|flags\|bounds ...` |
| Convert Inspect AI, lm-eval, or SWE-bench reports to CSV | `python3 scripts/quick_doctor.py convert <logs...> -o normalized.csv` |

`quick_doctor.py` accepts plain CSV, JSONL, JSON, **SWE-bench** reports & official `results.json` (`--total-tasks 300` for Lite), **Promptfoo** JSON outputs, **Inspect AI** `.eval` archives and `.json` logs, **Langfuse** CSV exports, and **lm-evaluation-harness** logs. Label separate files or URLs with `modelA=pathA.json modelB=pathB.json`. If response text is provided without `output_sha256`, it hashes UTF-8 response bytes automatically.

## Pre-Publish Reviewer Defense Mode

When a user says *"grill my eval"*, *"check this table before I publish"*, or *"prepare a reviewer defense"*:
1. Run `quick_doctor.py check <logs...> -o <out_dir> --overwrite` first so every critique is backed by exact executed numbers.
2. Challenge the draft claim on 4 concrete points: (a) missing/timeout/error denominator, (b) answer-hash identity if judges changed, (c) `pass@k` vs `pass^k` / unequal trial depth, and (d) task-clustered vs row-level confidence intervals.
3. Deliver a concise **Method Disclosure Box** (3–5 sentences) the author can paste directly into their paper appendix, blog footnote, or model card.

## Core measurement guardrails

1. **Never treat missing, timed-out, or errored grades as zero silently.** Keep them `ungraded` (`score=None`) and compute exact completion bounds alongside any failure-scored policy.
2. **Never infer identical answers from matching item IDs alone.** Judge-change checks separate ID-matched pairs from hash-matched fixed answers.
3. **Never cherry-pick `k` by its winner.** When depth is unspecified in `repeats`, inspect `-k common` across all feasible depths, report the largest full-coverage common depth, and call out any sign reversals at other depths.
4. **Distinguish unordered subsets from ordered prefixes.** `all` (`pass^k`) averages over all unordered `k`-subsets without replacement; `first_all` uses only the first `k` ordered attempts.
5. **Report exact follow-up IDs.** Always point the user to the specific missing, unhashed, or changed records in `follow_up.json` and whether completing them can still overturn the winner.

## Deliverable structure

1. **Headline verdict (2–4 sentences):** Who leads (or why the ranking is unresolved), the gap and denominator, and whether missing or changed records can flip the ordering.
2. **Key comparison table:** Copy the verified numbers directly from `report.md` / `question_summary.json`. Do not invent or round away an unresolved interval into a point winner.
3. **Actionable next records:** List the top record IDs from `follow_up.json` (or missing/excluded tasks) that would settle the question.
4. **Artifacts:** Share the paths to `report.html` (ready to open in a browser), `report.md`, `follow_up.json`, and the saved reproducible `packet/`.

## Strict / audit-grade replay & references

For frozen packets with explicit SHA-256 manifests, independent target checks, or conditional future-attempt verification, consult the detailed references on demand:
- Judge, version, budget, and matched-record contracts: [references/benchmark-doctor.md](references/benchmark-doctor.md)
- Unequal repeats, aggregate-only bounds, and target replay (`verify_question_target.py`): [references/matched-repeats.md](references/matched-repeats.md)
- Conditional future-horizon checks (`verify_future_target.py`): [references/future-attempts.md](references/future-attempts.md)
