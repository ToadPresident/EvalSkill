# Forecasting retest score differences

Use this route when a researcher wants the expected score gap for two fixed systems on a specified new measurement. Decide on the included items and system versions, their shared score mapping, and the method before inspecting held-out target grades. Keep the source that establishes each change. If the declared design cannot be verified from the supplied documentation or answer IDs, label it as an assumption in the interpretation.

For example, this **synthetic** packet regrades a fixed answer from each system on two items. The target judge's scores for the test item stay outside the packet. Normalize interval scores using the same declared endpoints in both conditions. A raw 1–10 scale uses `(rating − 1)/9`.

```json
{
  "panel": "Example regrade",
  "scale": "0..1",
  "mode": "same_items",
  "pairs": [{"a": "A", "b": "B"}],
  "source_rows": [
    {"item": "test", "system": "A", "score": 0.7},
    {"item": "test", "system": "B", "score": 0.5},
    {"item": "bridge", "system": "A", "score": 0.6, "answer_id": "a2"},
    {"item": "bridge", "system": "B", "score": 0.4, "answer_id": "b2"}
  ],
  "anchor_rows": [
    {"item": "bridge", "system": "A", "score": 0.55, "answer_id": "a2"},
    {"item": "bridge", "system": "B", "score": 0.45, "answer_id": "b2"}
  ],
  "test_items": ["test"],
  "protocol_changes": [
    {"dimension": "Judge", "before": "J1", "after": "J2", "source": "Example design record, §2"}
  ]
}
```

Use nonempty string IDs. Give each requested system one grade per item and condition, aggregating repeated runs under a separately documented rule if needed. A null or absent system grade leaves the affected estimate unavailable and the observed pair counts visible. Include a complete test-item list with no target test scores. Use an empty `anchor_rows` list for zero available target grades. Supply optional `budget` as the count of distinct calibration items and optional `answer_id` on both grades when available.

Run with Python 3.10+ from the installed skill directory. Choose a new output directory.

```sh
python tools/transfer_report.py packet.json --output-dir result
python tools/transfer_report.py packet.json --output-dir result --verify
```

Both outputs come from the same recomputation. The JSON identifies the packet and executable by SHA-256. The Markdown shows up to six requested pairs in their original order and rounds gaps to full-scale percentage points. The JSON retains every pair and the unrounded normalized values.

Give the researcher the verified Markdown when reporting a retest. When an analyst adds interpretation, preserve the named condition change, retained pair counts, units, and interval status from that file. Describe the fixed weight as the chosen rule. Claims that it predicts better require scores on independently withheld outcomes and a named comparator. When both tasks and scoring change, separately regrade the same stored answers under both scoring rules to examine the scoring contribution; this also requires an answer format both rules can score. When the goal is human correctness, collect an independent correctness criterion.

| Declared design | Source gap | Calibration change |
|---|---|---|
| `same_items` | Mean old A minus B grade on the **held-out items** under the old grader | Mean of the new minus old A–B gap on paired calibration answers |
| `new_items` | Mean A–B gap across the paired source batch | New calibration gap minus source-batch gap. Source, calibration and test item IDs must be disjoint. |

The default carries the source gap forward with zero calibration items. With calibration it adds half the observed change to the source gap and bounds the forecast to the score scale. The fixed weight is an explicit reference rule. Use `--method source` or `--method half` to evaluate either rule under the same design; pass the same flag to verification. Requesting half with zero calibration produces an unavailable forecast. Distinct versions of the same nominal item are different items if its answer, scoring target or presented task changed.

To evaluate, score the frozen forecasts against the paired observed gap on the held-out items and retain missing forecasts in the delivery count. Calibrating target prediction coverage requires separate target-condition observations. A matching file checksum verifies reproducibility of a number; it does not establish that the target is scientifically appropriate.
