# D99. Check electrical limits on the actual routed design

20 December 2026 · [G23](../specs/route-repairs.md) · [E0092](../../evidence/E0092-routed-controls/README.md) · [E0096](../../evidence/E0096-repaired-routes/README.md)

Require measured KLayout, connectivity, LVS, parasitic coverage, setup,
hold, slew, capacitance and fanout results. An absent measurement is
unknown. The old E0075 summary read unavailable electrical keys and printed
constant zeros in three report columns. The old records remain accessible.
[The new reader](../../experiments/routed_pareto/quality.py) checks the
per-corner counts and individual violations.

Count every antenna diode as a load. The first two repairs of the
seven-operation layout moved the offending ninth load to different
drivers. Three buffers cleared the violations. The extended machine
needed 21 extra buffers. Compare their 57,805.0 and 64,933.7 µm²
standard-cell costs only after checking the original engine identity,
matched native SRAM routing stages, rerouted logic and public transactions.

Keep these as experimental comparisons. The local flow disabled Magic
DRC and KLayout XOR. A shuttle candidate would also require the official
flow and its separate acceptance gates.
