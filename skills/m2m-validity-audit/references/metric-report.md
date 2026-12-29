# Put executed values in the researcher's report

Capture the measurement stdout and validate the summary using the procedure in the main skill. Compose the narrative as a UTF-8 Markdown template. Use `{{metric:recomputed_pass_count}}` for the stored numeric value and `{{percent:recomputed_mean}}` for a fraction displayed as a percentage with two decimal places (round-half-up). Keep all recomputed numbers in slots. Ordinary wording, quoted author-reported numbers and bibliographic years remain plain text. Their accuracy requires independent source review.

Render the deliverable, then verify its bytes before sharing:

```sh
python scripts/render_metric_report.py run/audit_summary.json run/template.md run/report.md
python scripts/render_metric_report.py run/audit_summary.json run/template.md run/report.md --verify
```

Both commands check the strict audit summary and execution receipts before expanding any slot. For signed native experiment logs, provide `--tool-log CASE/tools.jsonl` to select the logged executions. Preserve a signed model-written report as acquired and give any later rendered edition its own filename. A template may select the decision-relevant metrics; the command prints the count used. Keep the exact template, summary and receipts alongside the published report. A matching rendering proves agreement with these inputs. Judging a claim's meaning, choosing the correct numbers and authenticating the input artifacts are separate tasks.
