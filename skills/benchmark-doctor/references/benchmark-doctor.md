# Benchmark Doctor

Use this mode to explain a score, ranking or comparability issue on recorded evidence. Start with the researcher's comparison, state what was held fixed, then show one numerical contrast, its coverage and which records could change the answer. Keep the methodological detail available below that answer. Avoid global health grades. Route unequal repeats to [matched repeats](matched-repeats.md) and new-item/new-grader forecasts to the `m2m-validity-audit` skill's `transfer_report.py`.

## Prepare a local comparison

The analyst prepares the packet from the supplied data. Record the original filename or immutable source, transformations, declared score scale, comparison population and exclusions. Retain a list of planned trials or original answers when possible. Missing entire runs cannot be inferred from a table of successes. Split distinct setups, benchmark variants or harnesses. Confirm that scores, clocks, identities, item keys and missingness have compatible meanings. Do not make a user fill out the packet.

Use two UTF-8 files. Write observations.json as a list of the rows below. Compute the SHA-256 of its actual bytes, e.g. with Python's hashlib.sha256(path.read_bytes()).hexdigest(). Put this value in profile.json. The judge profile includes score_scale, frozen from the scoring rule before inspecting results. Omit score_scale for version and budget. Use one context per packet. The source string is descriptive, never fetched by the calculator.

```json
{
  "schema_version": 1, "kind": "judge", "data_origin": "observed",
  "benchmark": {"name": "Example", "version": "v1"},
  "source": "Archived evaluations, batch 18, rows selected by task and system",
  "context": "Same prompts and rubric. Hash input is the saved UTF-8 answer.",
  "observations_sha256": "<digest of observations.json>",
  "score_scale": {"min": 1, "max": 10}
}
```

Prepare a separate request.json using one example below. Accept only the question object from a model. Host paths, trust in the declared source, the scale and execution flags remain the operator's responsibility. From the installed skill directory run both commands with the same arguments.

```sh
python -I -B scripts/benchmark_doctor.py --packet INPUT --request request.json --output NEW
python -I -B scripts/benchmark_doctor.py --packet INPUT --request request.json --output NEW --verify
```

Deliver report.html or report.md with follow_up.json. The latter specifies IDs and missing records, including exclusions. Preserve the input files, question_summary.json and the metric_artifacts directory. Replay checks the tool version, original inputs, field roles, values, report and follow-up list. External source authenticity and conversion to rows require separate review. Use synthetic data only for labelled demonstrations with data_origin set to synthetic and --allow-demo on both commands.

## Graders

```json
{"kind":"judge","left":"A","right":"B","before":"J1","after":"J2","scale_min":1,"scale_max":10}
```

Each row has exactly system, item, judge, output_sha256 and score. Use distinct string IDs. An answer record exists even if the grade or digest is null. Omit a row for a nonexistent answer. Pair once per system, item and grader. Multiple attempts need an explicit common response identity rather than a guessed pairing. Hash comparable original answer bytes for each grade. If hashes come from a shared response cache, document the key linkage and its assumptions. Grade requests may include other changing fields. A shared item ID alone establishes no answer identity.

Inspect the observed four-score intersection and the subset with two same-answer links. Record increases, decreases, ties and the change of the left-minus-right gap. The target contains items with both original answers. Unknown or changed hashes leave the corresponding regrade unconstrained on the original answer. Supply any missing grade with the scale endpoints to bound the two means and their difference. For an unresolved order, compare the left minus right sum of missing grades with the exact cutoff, the known right sum minus the known left sum on this same target. Equality would tie the means. The scale may restrict feasible sums. A switch on a verified subset does not settle the whole target. When system and grader both changed, show the observed joint change and seek regrades of saved original outputs. Check paired sampling uncertainty separately for claims about future tasks.

## Releases

```json
{"kind":"version","before":"v1","after":"v2"}
```

Each row has version and item strings plus wording_sha256, reference_sha256, options_sha256, environment_sha256 and grader_sha256. Use the same representation in both releases. Preserve option order when it matters. Hash an explicit empty value for verified absence. Null means unknown, including for two nulls. Keep one row per release and item. Include additions and removals.

Give counts for the literal ID intersection and nested matches. Within each level a mismatch rules out agreement and an unknown leaves it possible. Inspect unique cross-ID matches separately before inferring a rename. A different fingerprint can reflect a typographical correction, normalization or a substantive edit. Check the diff to distinguish them. To estimate system improvement obtain both configurations on the same release.

## Caps and delivery rules

```json
{"kind":"budget","left":"A","right":"B","cap":30,"missing":"bounds"}
```

Use exactly system, item and trial strings, positive integer cap, boolean independent, submitted (boolean or null), steps (nonnegative integer or null), score (integer 0, 1 or null). Retain ungraded and timed-out slots. Every score describes the saved state at the stop, shared with the submission if submitted. A late record needs a null score until the correct checkpoint is recovered. Set independent true for runs launched with this cap and false for graded prefixes of longer runs. Never mix them. A prefix cannot tell how behavior would change at launch.

Compare successful timely submission, passing state, and passing without timely delivery. State the cap unit. Each shared task has equal weight, with equal weight for its recorded trials per system. Use bounds for incomplete evidence. If the protocol scores missing outcomes as failures, choose failure and show the ranges too. A range here describes possible completions of recorded data. Inference for a new run, a new task or a new cap requires additional evidence.

## Matched final records

Run these short checks from the installed package. They use the standard library and write a JSON summary to stdout, including the SHA-256 of the input. Keep the input and the summary together. A repeat invocation on the same input must reproduce the same summary.

```sh
python -I -B scripts/matched_records.py cost --input archived.csv --cap-usd 1
python -I -B scripts/matched_records.py flags --input grades.csv --same-answers
python -I -B scripts/matched_records.py bounds --input margins.json --same-answers
```

- **Recorded spending.** For two systems, supply a CSV with system, item, repeat, score, cost_usd and unresolved. Use exactly one final record per common item per system (repeat=1). The score must be between 0 and 1. Any unresolved slot must be scored zero under the declared grading policy. Preserve unresolved slots and their costs. The threshold is inclusive. Scores above the cost threshold contribute zero to the thresholded mean. Report the full denominator, mean recorded cost, count within the threshold and mean credit. When the price excludes earlier retries, describe only final-run costs. A new run forced to stop at the threshold is a separate experiment.
- **Grader changes.** Supply system, item, repeat and score, with repeat=1 and score either 0 or 1. Here system identifies a grader, and the flag indicates agreement with a reference preference. Only confirm `--same-answers` after establishing the same fixed answer pairs and reference rule across both graders. IDs alone are insufficient. State what a zero means. A tie can create a changed flag without a strict preference reversal. Each CSV may have one optional domain column with a single value.
- **Marginal counts.** When correspondence has been removed but both graders assessed the same answer pairs, supply JSON such as `{"tasks":4,"systems":{"A":{"repeats":1,"successes":3},"B":{"repeats":1,"successes":2}}}`. Report both endpoints of changed flags and the step between attainable counts. The tool provides example tables at both extremes. Its accuracy difference is right minus left, with labels in lexical order.

For a directional comparison specify which losses matter. Report errors and lack of a direction separately if reference outcomes are available. Distinguish a truly tied complete panel from a partial sample with no declared winner. Additional repeated measurements may change the uncertainty calculation as well as the available sample size. Repeatedly testing until a desired answer appears requires a valid sequential procedure.
