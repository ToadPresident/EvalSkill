---
name: m2m-validity-audit
description: Conduct a source-grounded Measurement to Meaning (M2M) validity audit of an AI or scientific benchmark from its name, paper, or trace data. Run deterministic trace checks (T1-T8), regularized 1PL/2PL IRT saturation diagnostics, G-theory judge variance analysis, and paired retest forecasting with verified audit_summary.json outputs.
metadata:
  version: "6.0.0"
  compatibility: Any Agent Skills host (Claude Code, Codex, Cursor, Gemini CLI, Copilot, OpenCode). Deterministic tools require Python 3.10+, numpy>=1.24, scipy>=1.10, and jsonschema>=4.18.
---

# M2M Validity Audit

Evaluate what an AI or scientific benchmark actually measures, which claims its evidence supports, and where hidden statistical or protocol traps weaken the interpretation. **Respond in the user's language** unless they explicitly ask for English or bilingual output.

Resolve all bundled references, scripts, and tools from this `SKILL.md` directory. Write reports and artifacts to the user's workspace.

> **Focused question?** If the user only wants to diagnose a judge change, missing grades, release diff, or `pass@k` gap, use the lighter `benchmark-doctor` skill. If they want to allocate a finite evaluation budget, use `eval-budget-planner`. Reserve the full five-dimensional M2M report for benchmark validity audits.

## Workflow

### 1. Start fast from a name, paper, or data packet
- A benchmark name or paper is enough to begin—never make the user fill out a form.
- Establish the controlling paper/version, task structure, scoring rule, and claim ownership (`author` vs `analyst`). Record the assessed use before consequential analysis.
- Keep reports crisp: open with a **30-second executive verdict** (supported claim, biggest validity risk, and decisive next check) before the detailed five-dimension breakdown.

### 2. Run applicable deterministic checks BEFORE assigning verdicts
Inspect available data files and run every eligible bundled tool before judging validity:

| Trap / diagnostic | Command (from this skill directory) |
|---|---|
| **T1:** Pseudoreplication (repeated tasks treated as independent) | `python3 tools/audit_primitives.py T1 --traces traces.jsonl` |
| **T2:** Missing/errored grades counted as zero | `python3 tools/audit_primitives.py T2 --traces traces.jsonl --system-id <ID>` (or `--pooled`) |
| **T3:** Judge inconsistency on fixed outputs (G-theory) | `python3 tools/g_theory.py traces.jsonl` |
| **T4:** Frontier saturation / ceiling effect (1PL/2PL IRT) | `python3 tools/irt_diagnostics.py matrix.json` |
| **T5:** Rubric weighting obscures core deliverables | `python3 tools/audit_primitives.py T5 --traces traces.jsonl --rubric rubric.json` |
| **T6:** Component credit masks whole-task failure | `python3 tools/audit_primitives.py T6 --traces traces.jsonl --intended-use intended_use.json` |
| **T7:** Paper totals disagree with raw traces | `python3 tools/audit_primitives.py T7 --traces traces.jsonl --paper-stats paper_stats.json` |
| **T8:** Shortcut execution or split overlap | `python3 tools/audit_primitives.py T8 --traces traces.jsonl` |
| **Paired retest forecast:** Score gap on new items or new grader | `python3 tools/transfer_report.py retest_packet.json --output-dir retest` |
| **CSV audit & paired bootstrap:** Binary response diagnostics | `python3 scripts/measurement_tools.py audit\|diagnose --csv data.csv --profile profile.json --output out.json` |

Capture execution receipts with `scripts/metric_artifacts.py` when publishing recomputed metrics into `audit_summary.json`, and verify the summary before delivery:

```sh
python3 scripts/validate_audit_summary.py /path/to/audit_summary.json
```

### 3. Map the inference route and assess all five M2M dimensions
Load references only at the step that needs them:
- Framework & inference route (criterion-aligned, criterion-adjacent, construct-targeted): [references/m2m-framework-map.md](references/m2m-framework-map.md)
- Judgment scale (`reasonable`, `caution`, `insufficient`) and use consistency: [references/judgment-and-use.md](references/judgment-and-use.md)
- Evidence verification and CSV profiles: [references/evidence-worksheet.md](references/evidence-worksheet.md), [references/measurement-profile.md](references/measurement-profile.md)
- Analysis eligibility and statistical assumptions: [references/analysis-routing.md](references/analysis-routing.md), [references/analysis-guidance.md](references/analysis-guidance.md)
- Retest forecasting packet format: [references/transfer-forecast.md](references/transfer-forecast.md)

For every material claim, connect **evidence -> warrant/condition -> gap or satisfaction -> judgment & decisive reason -> finding that would change it** across Content, Criterion, Construct, External, and Consequential validity. Never collapse the five dimensions into a single composite validity score.

### 4. Deliver clean, verifiable artifacts
- Use [references/report-template.md](references/report-template.md) for the complete report structure and [references/inference-review.md](references/inference-review.md) for a quick pre-delivery check.
- When citing recomputed metrics, bind them using [references/metric-report.md](references/metric-report.md) and check `audit_summary.json` against [schema/audit_summary.schema.json](schema/audit_summary.schema.json).
- For GPQA reproduction or provenance attribution, consult [references/gpqa-calibration.md](references/gpqa-calibration.md) and [references/rule-provenance.md](references/rule-provenance.md).
