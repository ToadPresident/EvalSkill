# Shared judges on fixed answers

Use a complete historical archive to compare two fixed ways of assigning judges to **a specified system pair**. Each system must have one fixed answer per task rated by every judge under the same rubric. Confirm this from the source. Repeated generations, anonymous judge positions that change across tasks, and missing scores do not support this comparison.

```sh
python -I -B scripts/judge_rotation.py --panel panel.csv --left A --right B --pilot 8 --pilot-depth 3 --depths 1,1,1,1 --fixed-answers
```

The CSV columns are `system,item,repeat,score`, where repeat is a stable judge ID. Scores must already use one common scale from 0 to 1. The complete cartesian product of observed IDs is required. Check roster completeness separately. The digest covers sorted keys and rational scores. Input row order is immaterial.

This example draws eight pilot tasks with the same first three judges, then four more tasks with one judge apiece. Task and judge orders are independent uniform random permutations without replacement. Within a task the two systems share judges. Prefix always starts at the first judge. Rotation starts the first new task after the pilot judges and continues cyclically across new tasks. Depths are fixed in advance. Average within task, then across tasks equally.

- The target is the archive's mean score gap, left minus right. Each RMSE is 100 times the square root of the randomization MSE. MSE, its change (rotation minus prefix), and the covariance use the original score scale squared. Judge weights refer to positions in a random ordering.
- For each task subtract its mean gap from each judge's gap. Gamma averages the sample covariance of these centered vectors over distinct tasks. At the same depths, MSE changes by gamma times the change in the sum of squared judge weights. A positive gamma favors spreading weight. Negative gamma can reverse that preference. Identical weight concentrations give equal risks.
- To see why, let T and R be archive dimensions and n the sample size. Let A be the sample variance of task means, E the mean within-task sample variance minus gamma, v judge weights and w individual rating weights. Expanding the variance over permutations gives A(1/n − 1/T) + gamma(Σv² − 1/R) + E(Σw² − 1/(nR)). Only the middle term varies here. The script uses rational arithmetic before display conversion.
- This is an unconditional archive diagnostic. It cannot establish a future advantage, agreement with humans, or conditional risk after observing a specific pilot. If choosing a design from a pilot, assess that entire policy on separate data.
