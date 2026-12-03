# E0069 — Finding slow SPI releases with 20 simulations

## Experiment design

Use the 960 E0056 edge-abort schedules on the frozen 126-word firmware.
Train on the 480 schedules for command A4, rank the 480 for A5, then
reverse the commands. The ranking may use only requester inputs known
before simulation. Fit one depth-three least-squares regression tree
per training command to Icarus release delays. Score the same 20 picks
on held-out Icarus and submitted-netlist traces. Compare against
uniform sampling without replacement and picking aborts nearest to a
rising core edge. Resolve ties for the replayable shortlist by hashing
the case name, and separately average over all possible boundary ties.

The primary metric is the difference in nanoseconds between the worst
release in the full held-out set and the worst release in the 20 picks.
Prefer the tree for prioritization only if its tie-averaged gap is
strictly smaller than both baselines in both command directions on both
backends. The full hardware regression stays authoritative.

## Result

The tree fails this criterion. Its top-ranked group excludes the slowest
schedule in all four comparisons. With the fixed tie order it finds 118 ns
in each fold. Uniform selection has a 20/480 chance of finding the unique
worst case in each fold. The columns below show mean missed nanoseconds
over all possible choices among equally ranked candidates. Smaller is better.

| Held-out command | Scoring backend | Full sweep maximum | Tree | Nearest edge | Uniform |
| --- | --- | ---: | ---: | ---: | ---: |
| A5 | Icarus RTL | 140 ns | 22.24 | 14.10 | 19.68 |
| A5 | Submitted netlist | 138 ns | 20.24 | 30.52 | 18.99 |
| A4 | Icarus RTL | 138 ns | 19.58 | 22.02 | 21.45 |
| A4 | Submitted netlist | 138 ns | 20.65 | 30.52 | 22.01 |

Three distinct schedules account for the four maxima. Fresh simulation of
all three with Icarus RTL, Verilator RTL and the submitted functional netlist
matched every archived public pin transition for the corresponding backend.
For A5 the Icarus and netlist maxima occur at different schedules. Retain
both witnesses. These measurements cover the two commands and the finite
E0056 digital sweep. They establish neither a global timing bound nor
silicon pad release time.

## Reproduce

From the repository root, the first two commands run with standard Python.
The remaining commands use the project workbench and fresh output directories.
For the netlist replay, first prepare the pinned cell models as shown.

```sh
python3 -m unittest discover -s experiments/spi_target/watchdog -p test_rank_schedules.py
python3 experiments/spi_target/watchdog/rank_schedules.py --output build/spi-selection.json
python3 experiments/spi_target/watchdog/replay_peaks.py build/peaks-icarus
python3 experiments/spi_target/watchdog/replay_peaks.py build/peaks-verilator --verilator
python3 evidence/E0049-review-council/panel-c/fetch_pdk_models.py --out build/peaks-pdk
python3 experiments/spi_target/watchdog/replay_peaks.py build/peaks-netlist --pdk build/peaks-pdk
```

TeamCity regenerates the [full report](result.json), compares it byte for
byte with the committed report and publishes it alongside the firmware
package. The report contains the fitted trees, every shortlist, and the
worst cases. The separate HDL replay commands above exercise the chip
design against those known worst cases.
