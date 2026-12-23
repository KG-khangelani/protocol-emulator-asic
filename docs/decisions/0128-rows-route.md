# D128. Compare complete timed-row and seven-class systems

20 December 2026 · [D126](0126-test-timed-rows.md) ·
[B1 contract](../specs/timed-rows.md) ·
[Physical comparison](../../evidence/E0126-rows-route/README.md)

Use the closed A2 layout from [E0119](../../evidence/E0119-dense-route/README.md)
as the control for B1. Both expose the same public pins and use the
ordered 255-word store with the same synchronizer and data registers.
Price the entire B1 top, including the PORT correction, loader ID and
every buffer required to meet the same physical limits.

Account for three contributions to the cell-area difference. Count
registers, other mapped cells and the change from synthesis to final
layout. Use LEF dimensions on both sides of the comparison. Check
Liberty area against the synthesis report and final device counts
against the extraction. Report the fixed memory and die separately.
These contributions describe two realized systems. They cannot
isolate the marginal cost of any one row encoding or action.

Require both logic equivalence and electrical closure before selecting
a layout. Keep the independent public-pin gate replay tied to the
same netlist. The smaller controller state carries a programming
tradeoff. Explicit successors and shared scratch can change program
size, scheduling and coverage. Evaluate those effects on the actual
protocols before proposing any replacement. Keep B1 outside the
qualified production profile.
