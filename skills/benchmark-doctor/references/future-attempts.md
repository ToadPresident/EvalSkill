# Future attempts on the same tasks

First fix the event, number of **new** runs, system order, task set and assumptions independently of the report writer. When the user asks about a subset or prefix of completed runs, use [matched records](matched-repeats.md). Even at the same depth, those events differ from success on future attempts.

## Independent target

Use the same trusted binary records packet as for a matched comparison. The operator should retain the original packet, the target and the output. The target below asks for at least one success in two new attempts on each observed task under an explicitly requested model. Five past trials per system and task are available.

```json
{"scope":"future_attempts","condition":"test","left":"A","right":"B","event":"any","k":2,"model":"beta_1_1","attempts":{"left":5,"right":5}}
```

- Use `"model":"none"` when no model is granted. The result is `unidentified` with null values. Do not silently switch on a prior.
- Use `"model":"beta_1_1"` only for an explicitly specified model with independent uniform priors for each system–task rate and conditionally independent Bernoulli outcomes sharing that rate across past and future attempts. A change in tools, task, version or scoring may invalidate rate stability.
- Choose `any` for at least one success or `all` for every attempt succeeding. Set `k` to a positive integer up to 1024. It may exceed the observed depth.
- `attempts` declares historical counts per task. Each side must have its stated count on every task. Use fixed stopping, an explicit trial column and complete binary grades. Aggregated totals, ungraded attempts and unmatched tasks are unsupported. The paired union defines the task set unless the profile declares an item inventory. Declare an inventory to detect tasks missing on both sides.

## Generate and verify

Run from the installed package root with the usual audit dependencies. Keep the packet, executable and target outside the writer's control.

```sh
python -I -B scripts/verify_future_target.py --packet /work/packet --target /work/target.json > /work/answer.json
python -I -B scripts/verify_future_target.py --packet /work/packet --target /work/target.json --selection future_any_2 --claim /work/answer.json
```

The optional selection comes from the proposed row's metadata. With no model use `unidentified_any_2`. The selection alone checks only the event key. Pass the complete structured answer with `--claim` to also check the target, order, inputs, code digests, coverage and unrounded results. A failed check exits nonzero without printing a verified result. A trusted operator must still review the target and any prose. A writer who controls the target could choose a different question and verify it successfully.

## Conditional calculation

For a task with s successes among n attempts, the posterior rate has distribution Beta(1+s, 1+n−s). The probability all k future attempts succeed is C(s+k,k) / C(n+k+1,k). For at least one success, use 1 − C(n−s+k,k) / C(n+k+1,k). This integrates over one shared uncertain rate. Raising the posterior mean to a power generally gives a different answer. See [Lancaster MATH331, §3.1.1](https://www.lancaster.ac.uk/~prendivs/accessible/math331/lectures.tex/Ch3.S1.html) for the beta-binomial predictive distribution.

The output gives equal-task averages and left minus right, as exact rational strings and floating-point values. Read the exact fractions near ties and endpoints. Label the result as conditional on these assumptions. The check establishes computational consistency and alignment with the structured target. Predictive accuracy requires a separate test on later outcomes.
