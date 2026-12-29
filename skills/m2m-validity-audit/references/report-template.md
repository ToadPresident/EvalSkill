# Complete M2M report template

This is our delivery design, not M2M's prescribed report format. Use it for a complete analysis, adapting the number of claims and depth to the evidence. Default to English; honor explicit Chinese/bilingual requests. Replace authoring fields with analysis.

For a focused repeat comparison (handled by the `benchmark-doctor` skill), the generated table, supported interpretation and reproducibility files suffice. Give the comparison rule, original and matched depths, denominators, difference and uncertainty in the report body. State which extra records would resolve any remaining ambiguity.

Set the length by the question and the available evidence. Start with an answer that a researcher can read without knowing M2M. Keep the five-dimensional argument for each material claim in the detailed audit, with its warrant and the observation that could change the judgment.

# [Benchmark] validity analysis

## Executive interpretation

[Lead with the answer to the benchmark author's or user's actual question. Name the two systems or conditions, the tasks or responses compared and the unit. For an observed difference, show its direction, magnitude, denominator and the source that reproduces it. For a prediction, name the target condition and label it as a forecast. If two changes occurred together, identify both and state what a separating comparison would hold fixed. If no calculation ran, attribute any published number to its source. Cite a concrete observation that would affect the conclusion when one is identifiable.]

**Evidence scope:** [Version, source cutoff and material limits, including any missing comparison.]

**Method:** [State how the observed evidence answers this question. Define any interval by the quantity and population it covers. Introduce the M2M dimensions when the detailed argument uses them.]

## Measurement and shared evidence

| Item | Verified account, conditions, and evidence ID |
|---|---|
| Published purpose | [Author-stated purpose; do not equate it with every case-study use.] |
| Tasks, inputs, and output | [Domains, population, sampled work, deliverables.] |
| Conditions and score | [Prompts/tools/resources, score construction and aggregation.] |
| Units and cohorts | [Denominators, subsets, dependencies, filtering.] |
| Available data and identity | [System configuration; task/parent-item hierarchy; single, repeated or aggregated responses; observed/synthetic origin; source revision.] |
| Material results | [Cohort-specific values, configurations and supported uncertainty description.] |

Use a separate results table if necessary. State material common limitations once and explain their claim-specific consequences later. Keep observed results, retrospective estimates, and proposed experiments distinct.

## Analyses performed and available evidence

Include operations that bear on a material claim. A document-only case can use a short paragraph instead of an empty table. Distinguish author-reported results from actual computation in this run. Preserve material failures and unavailable inputs without substituting demonstrations.

| A ID / claim or use | Question, inputs and applicability | Actual status and result | Inference informed and remaining limit |
|---|---|---|---|
| A1 / C1 | [Evidence IDs, versions, units, assumptions.] | [Author-reported / completed / unavailable / not executed / failed / simulation; material result and file/key.] | [Which relationship strengthens, weakens or remains unresolved; why.] |

Put decisive numerical results, denominators, aggregation and uncertainty meaning in the report. Keep detailed profiles, registries and execution records as companions. Software success does not determine validity. Synthetic outputs are demonstrations only.

## Claims and intended uses

| ID | Faithful claim, owner, and source | Target and inference route |
|---|---|---|
| C1 | [Original wording or explicitly labelled paraphrase; preserve conditions.] | [Observable target/construct and relationship needed.] |

Explain any operational interpretation that changes the required evidence. Keep an analyst's narrower reformulation separate. If a claim includes a success threshold, identify the comparator and whether that threshold is established.

| Use ID / claim | Interpretation -> decision or behavior -> outcome and affected setting | Owner and source |
|---|---|---|
| U1 / C1 | [Specific use assessed in the consequence section.] | [Case author, benchmark author, user, or analyst.] |

Preserve source differences instead of merging distinct purposes. A source's several related uses can be recorded as named branches; assess the material branches explicitly. If a new use is added, give it a separate ID and judgment. [I11]

## Claim analyses

Repeat for every materially different claim. Start with one short paragraph explaining its route and the rule's factual application condition. Refer to the claim inventory instead of copying it. Refer to shared evidence instead of restating the entire study.

### C1 [Short title]

#### Content validity — [judgment]

[One or two paragraphs: evidence IDs and actual coverage; why it represents this claim's requirements; the material gap or satisfaction condition; why strengths and limits justify this label rather than its plausible neighbor. Expert involvement or difficulty alone is not the coverage argument.]

**Would change if:** [A concrete relevant finding and its effect, or a precise reference to a priority study below.]

#### Criterion validity — [judgment]

[Evidence of operational identity or of the required concurrent/predictive target relationship; warrant and its condition; gap or satisfaction condition; decisive rating reason. A same-item human comparator is not automatically evidence about a different target. Cite M04/M05 only where it explains a consequential choice.]

**Would change if:** [Specific relationship result and effect.]

#### Construct validity — [judgment and route condition]

[If no additional construct is required: a concise operational reason, scope, and change of claim that would reopen the question. This satisfies the section.]

[Otherwise: define the construct and necessary relationships; identify empirical support and alternatives; explain what the evidence distinguishes, what remains unresolved, and why that balance warrants the rating. A compact relationship table is useful only when it clarifies the argument. A conditional mediation analysis must not be reported as a mandatory hurdle for a direct-criterion route.]

**Would change if:** [A discriminating finding and effect, or the scope condition in the short branch.]

#### External validity — [judgment]

[Actual source and destination settings; tested transfer or relevant indirect evidence; assumption and its support; consequential missing condition or satisfaction condition; decisive reason for the rating. Distinguish same-format generalization, cross-format/domain transfer, and fixed-observation statements.]

**Would change if:** [Destination test and effect.]

#### Consequential validity — [judgment; use ID]

[Apply the recorded use without changing its meaning. Trace interpretation -> decision/behavior -> outcome. Identify measured effects and anticipated effects separately; name the evidence/assumptions behind anticipation. Explain the benefit/risk balance, remaining uncertainty, and why this label fits this use. If the record has multiple material branches, address each or state their different judgments.]

**Would change if:** [Evidence on the same use, people, and outcome, not a newly substituted research purpose.]

**Claim conclusion:** [Two or three sentences giving a usable statement, supported scope and decisive remaining dependency. Label a narrower reformulation as such. Do not recite the five sections.]

## Judgment comparison

| Claim | Content | Criterion | Construct | External | Consequential / use |
|---|---|---|---|---|---|
| C1 | [Label] | [Label] | [Label and condition] | [Label] | [Label / ID] |

Define the labels briefly using [judgment and use](judgment-and-use.md), and attribute these working definitions to our implementation. Keep any essential route, version or use condition in the matrix cell or a directly linked note, for example `Insufficient (competence-mediated interpretation only)`. Explain any asterisk for operational satisfaction and any access-pending status; they are not original M2M symbols or additional ratings.

When reproducing a published case, preserve its matrix separately or pair **published -> analyst** labels in each cell. For each changed judgment, state alignment of claim/use/evidence, the decisive reason, and whether the difference is a fact correction, interpretation/threshold choice, or changed scope. A changed use is not a directly comparable rating. Do not duplicate the full argument here.

## Material discrepancies and priority evidence

Include only discrepancies that affect a factual account or inference. They can be paired with the priority table or presented separately when clearer.

| Issue / source locations | Resolution or uncertainty | Effect on the argument |
|---|---|---|
| [Protocol, cohort, version, or interpretation difference.] | [Supported account and scope.] | [What changes and what does not.] |

| Study ID | Missing relationship and smallest useful study | How a result changes the claim or use |
|---|---|---|
| P1 | [Objects, comparator, observations, relevant C/U IDs.] | [Strengthen, narrow, or overturn.] |

These are proposals unless actually performed. Consolidate shared studies here; keep a meaningful local revision condition or cross-reference in each dimension.

## Evidence index and review

| ID | Source content and kind | Exact source location / link | Conditions and inferential limit |
|---|---|---|---|
| [E1] | [Protocol, measured result, author interpretation, or completed calculation.] | [Version, section/table/page/row.] | [Relevant cohort and what it cannot establish.] |

Use the same explicit `[E1]` / `[E1, E2]` markers in the argument when running the report-reference helper. Inspect the actual delivered file; a manually copied list of IDs is not a substitute.

Make the source's contribution clear where it matters (framework, design, validation, diagnosis, use). A separate contribution table is optional; avoid duplicating this index. Keep precise numerical context in the results table and cross-reference it here. Do not repeat the complete rule register or add a second generic method-trace table.

**Inspected scope:** [Primary materials, targeted searches or fixed packet, unavailable evidence that matters.]

**Verification scope:** [Separate source/excerpt integrity, clause-level fact review, relevance to claims and actual computational execution. Report what was checked; a matching hash or excerpt does not certify inference.]

**Review:** [Who reviewed, what was checked, actual material corrections or unresolved issues, and their effects. Label internal self-review accurately. A separate fact record may support auditability but does not substitute for report reasoning.]
