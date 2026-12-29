# Comparing repeated binary outcomes

Use this route for a question about success on recorded attempts. Establish the system IDs, condition, benchmark version, scoring endpoint, repetitions, eligibility, trial order, unknown grades and independence unit from the source. Keep separate versions and conditions separate. The target here is the observed, equally weighted common task set. Forecasting future trials, causal attribution and generalizing across task populations require additional assumptions.

## Decide what to compute

- An ordinary interaction uses `single`, the equal-task mean of within-task success rates.
- At least one successful attempt uses `any`. If the user needs a usable final answer, explain how a successful attempt could be recognized.
- Every attempt successful uses `all`. For s successes in n records, its value at depth k is C(s,k)/C(n,k). The any-success value is 1 − C(n−s,k)/C(n,k). Both average uniformly over distinct subsets without replacement, before averaging tasks. These are the finite-record quantities behind [τ-bench](https://arxiv.org/abs/2406.12045) and [Inspect reducers](https://inspect.aisi.org.uk/metrics.html).
- The first k attempts all successful uses `first_all`. Establish that numeric trial IDs represent the required order and the archive contains the intended prefix. An ungraded early attempt cannot be replaced by a later one. This operation uses the first k recorded events.
- If the depth is open, request `"common"` for depths starting at 1 through the largest paired depth. Compare coverage across depths. Above 16 depths, specify an integer k in advance. An order-sensitive question can have different answers from an unordered one. If the intended rule is genuinely ambiguous, give both explicitly labelled answers or ask the user.

## Run from the installed directory

When a trusted host provides `compare`, send just the request fields below. The host selects the files and runs the checks. Otherwise, use `scripts/quick_doctor.py repeats` for plain CSV/JSONL/Inspect/SWE-bench files, or create a separate workspace packet with `observations.csv` and `profile.json` as shown below. Resolve paths outside the skill. Example profile for binary rows with a group column and an observed attempt index:

```json
{
  "schema_version": 1, "data_origin": "observed",
  "benchmark": {"name": "Study", "version": "v1"},
  "columns": {"system":"agent", "item":"task", "trial":"attempt", "condition":"group", "score":"passed", "status":"status"},
  "units": {"system":"configuration", "item":"scenario", "score":"binary endpoint"},
  "score_scale": {"kind":"binary"},
  "repeat_design": {"missing":"bounds", "order":"trial_numeric", "stopping":"fixed"},
  "resampling": {"unit":"none"}
}
```

Give `status` as graded or ungraded, with a blank outcome for ungraded records. Omit the status column mapping only for entirely graded data. Name an explicit condition instead of a column when all records share it. Record any source filters in the profile. Save a request outside the output directory and keep it fixed for verification.

```json
{"condition":"retail","left":"A","right":"B","metrics":["single","any","all","first_all"],"k":4}
```

```sh
python scripts/answer_question.py --packet /work/packet --request /work/question.json --output /work/result
python scripts/answer_question.py --packet /work/packet --request /work/question.json --output /work/result --verify
```

Use the trusted host with the packaged Python dependencies. Keep generated programs in their isolated runtime. The host accepts only the five request fields. Use a fresh result directory. For demonstrations, set data_origin to synthetic and add `--allow-demo` to both commands. A failed check is a failed delivery. Preserve the error and fix the specific problem before producing a new result.

## Conditions and denominators

- `missing` governs ungraded records. Use `bounds` for unknown outcomes, `failure` for explicit failure scoring, or `exclude` for an analysis conditional on observed grades. Compare alternatives in separate declared profiles when necessary. Absent tasks have no recorded attempt and are never silently scored zero. Declare an item inventory when available.
- `order` is `none` unless a source supports `trial_numeric`. `stopping` is `fixed` for a prespecified schedule, or `outcome_dependent` for outcome-driven runs. The latter permits observed prefix descriptions only. If stopping is unknown, seek the protocol or label a conditional analysis explicitly.
- With no resampling, give a finite descriptive comparison. For a justified independent sampling unit, use `item` or `cluster` and supply `justification` and any required cluster column. The percentile bootstrap defaults to 2,000 draws and seed 17. For precision checks, declare integer `draws` (100 to 100,000) and `seed` in `resampling`. Each metric permits at most 20 million sampled blocks. Near each endpoint the helper checks ranks within approximately two binomial rank standard deviations, 2√(B p (1−p)), of percentile p in B draws. A range touching zero with more than one distinct value triggers a caution. This is a numerical diagnostic. It cannot establish inferential coverage. Keep the original result alongside higher-precision checks and disclose all seeds. Whole clusters are sampled together and tasks retain equal weight within a draw. This conditions on recorded trials. It does not account for all future-run variation or multiplicity. A coverage change alters the population.
- An unsupported metric stays visible with its reason. A valid one still runs. A corrupt profile or mismatched version fails the packet.

## When only summaries survive

Replace the CSV with `aggregates.json`. In the profile, remove column mappings, filters and inventory. Use a constant `condition`, binary scale, `"complete_matched_tasks":true`, and no resampling. Keep the source version, origin and repeat design. This declares identical, equally weighted tasks, complete grades and a fixed number of trials within each system. Do not supply rounded percentages in place of exact totals.

```json
{"tasks":3,"systems":{"A":{"repeats":2,"successes":3,"histogram":[1,1,1]},
                     "B":{"repeats":3,"successes":6,"histogram":[0,0,3,0]}},
 "joint_order":["A","B"],"joint":[[0,2,1],[1,2,1],[2,2,1]]}
```

For this example use k=2. Histograms are optional, indexed by successes from zero through the recorded depth. Joint rows contain left successes, right successes, and task count. Omit both joint fields when matching was lost. Totals can yield sharp ranges by spreading successes evenly or concentrating them, using discrete convexity for all and concavity for any. Per-system histograms identify unordered scores. Pairing sorted and reverse-sorted scores gives the extremes of the independent-task paired standard error. Joint counts can recover it exactly. Such ranges describe information loss, separate from confidence intervals. Counts alone generally cannot determine order. The saved witnesses let reviewers reconstruct endpoints.

## Review the delivered files

Keep the independent request and input packet with `report.md`, `report.html`, `question_summary.json` and `metric_artifacts/`. The summary holds the request, method, source and code digests, exact metric bindings and report digests. The receipt contains per-item eligibility, exclusions and the executed result. Verification recomputes the full table and pointers, including direction and version. It does not establish that the human or model selected the right scientific question.

For a full validity audit, retain the required claims and all their dimensions. Copy any cited entries from the question summary into the two corresponding metric maps without renaming them. Keep the matching artifact next to the audit and run the usual audit validator. A measurement-only answer makes no five-dimensional judgment. Verify the generated tables and review any additional free prose separately.

### Check a single answer against a separately fixed question

A complete table may be reproducible while a proposed answer cites a different row. Have the operator retain the trusted packet, original table request and a separate target outside the writer's control. For the retail example above the operator could fix this target before sharing the multirow report.

```json
{"scope":"recorded_attempts","mode":"records","condition":"retail","left":"A","right":"B","metric":"all","k":4}
```

Use `"mode":"aggregates"` for totals. Choose one metric and an integer depth, even when the original request includes several metrics or `"k":"common"`. For `single` use 1. The order is left minus right. The trusted profile fixes trial order, missing grades, benchmark version and filters. Use the following commands on the same host.

```sh
python -I -B scripts/verify_question_target.py --packet /work/packet --request /work/question.json --output /work/result --target /work/target.json --selection all_4
python -I -B scripts/verify_question_target.py --packet /work/packet --request /work/question.json --output /work/result --target /work/target.json --claim /work/proposed.json
```

The first command checks the proposed row, reruns the full bundle verification and emits the selected answer as JSON. Omit `--selection` to construct the answer directly from the operator's target. The second command checks a proposed JSON answer in that exact format, including the artifact ID, result pointer, task counts, design, and full-precision bounds. Copy the structured result before rounding for display. Equal endpoints identify a point. A nonzero width describes the range compatible with the records.

A nonzero exit means no verified answer. Do not substitute another row when the requested depth is unavailable. If the writer can change the target, source or request, this check cannot establish alignment with the intended question. The check covers the selected historical comparison only. It does not validate natural language, future probabilities, or the rationale for choosing a question.
