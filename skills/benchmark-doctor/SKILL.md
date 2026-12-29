---
name: benchmark-doctor
description: Diagnose why an LLM benchmark score or leaderboard ranking changed—grader updates, missing or timed-out grades, benchmark version drift, unequal repeat counts (pass@k / pass^k), and step or cost caps. Works directly on CSV, JSONL, Inspect AI, lm-eval, and SWE-bench logs.
metadata:
  version: "6.0.0"
  compatibility: Any Agent Skills host (Claude Code, Codex, Cursor, Gemini CLI, Copilot, OpenCode). Requires Python 3.10+. Repeat comparisons require jsonschema>=4.18; judge/version/budget/cost diagnostics run on the Python standard library alone.
---

# Benchmark Doctor

Diagnose leaderboard shifts, grading regressions, missing-score illusions, and unequal repeat counts using deterministic Python checks. **Respond in the user's language** unless they ask otherwise. Lead with the headline verdict, exact denominator, and the smallest list of records worth checking next.

Resolve all bundled scripts and references from this `SKILL.md` directory, and write output bundles into the user's workspace (never inside the installed skill folder).

## Pick the right check

| User question | Zero-config command (from this skill directory) |
|---|---|
| Leaderboard flipped after switching LLM judges or rubrics | `python3 scripts/quick_doctor.py judge <data.csv\|jsonl> -o <out_dir>` |
| Comparing scores across two benchmark versions / releases | `python3 scripts/quick_doctor.py version <manifest.csv\|json> -o <out_dir>` |
| Step/turn cap or timely-submission rule flipped the winner | `python3 scripts/quick_doctor.py budget <runs.csv\|jsonl> --cap 30 -o <out_dir>` |
| Unequal trials per task (`pass@1`, `pass@k`, `pass^k`, prefix) or missing/error grades | `python3 scripts/quick_doctor.py repeats <logs...> -o <out_dir>` |
| Single-run cost cap, paired grader flags, or marginal totals | `python3 scripts/matched_records.py cost\|flags\|bounds ...` |
| Convert Inspect AI, lm-eval, or SWE-bench reports to CSV | `python3 scripts/quick_doctor.py convert <logs...> -o normalized.csv` |

`quick_doctor.py` accepts plain CSV, JSONL, JSON, **Inspect AI** eval logs, **lm-evaluation-harness** sample logs, and **SWE-bench** evaluation reports. You can label separate files with `modelA=pathA.json modelB=pathB.json`. If response text is provided without `output_sha256`, it hashes the UTF-8 response bytes automatically and verifies the generated bundle by byte-exact replay.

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
