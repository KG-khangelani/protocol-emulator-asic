# Classify the 512 v1 subsets for held-data SPI

[G26 contract](../../docs/specs/subset-frontier.md) ·
[E0099 measurements](../../evidence/E0099-subset-frontier/README.md) ·
[Shared setup and pins](../four_op/README.md)

Use the [runner](run.py) from the repository root. Keep E0097 in place.
The second command runs the Python model. The last adds induction,
bounded checks, controls and public replay in the locked workbench.

```sh
python -B test/test_subset_frontier.py
python -B -m experiments.subset_frontier.run --out build/front-model --compare
python -B -m experiments.subset_frontier.run --out build/front-full --pdk-root build/local-gl/pdk --compare
```

Inspect `step/` and `split/` for the two binaries and load plans.
Both require `SET`, `WAIT_PIN` and `HALT`. The 114-word image adds
`SHIFT_STEP` and samples at low age 2. The [122-word image](program.py)
adds `DRIVE` and `SAMPLE` and receives at high age 2. At fixed width
16, a one-tick inversion sweep finds the first sensitive ticks at
2 and 18 respectively. Each pattern repeats every 32 clocks.

In `result.json`, [the census](census.py) assigns each mask a witness
or an exclusion in `operations.by_mask`. The two sets of supersets
overlap in eight masks, giving 40 feasible and 472 excluded.
`burst_positions` accounts for every issue tick on the required `A5`
trace using the output schedule and legal interruption alternatives.

The [engine checks](proof.py) reuse G24's HALT result and test input
dependence, the DONE transition, burst duration and receive writes.
Removing each restriction or overstating the busy interval must produce
a counterexample. The split image has a bounded byte and width product,
stream induction, arbitrary-pin recovery induction and separate covers.
Both programs undergo [public pin tests](workloads.py). G26 permits
different internal receive times and requires the correct byte at success.
