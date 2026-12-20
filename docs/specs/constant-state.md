# G36. What does unreachable state cost in a routed controller?

20 December 2026. The first G25 comparison left 138 unproved points.
Inspection revealed that SAT-based RTL simplification had eliminated
25 register bits retained by the mapped netlist. A separate reset and
step check supports the hypothesis that they always read zero. The
G28 cells include nine similar bits. Keep the decoder-only runs as
the first experiment. Test a second implementation separately.

Use the [G25](four-operations.md) and [G28](split-five-cost.md)
contracts, the exact original register widths at all observable ports
and the same loader, SRAM, I/O, enables, reset and clock. Make only
constant-state changes in disposable engines. Preserve bit zero of
the shift period on the split-phase controller. It distinguishes the
delayed sample. No changes to production or to its physical profile.

1. Compare each implementation directly with its decoder-only
   counterpart. Require induction on arbitrary instruction words,
   including illegal values and disabled edges, both payloads and
   arbitrary input histories. Exercise covers and inject an actual
   functional difference into each proof as a control.
2. Repeat the matched layout experiment with every attempt recorded.
   Use identical electrical limits. Charge buffers, clock and
   sequential cells, logic and routing. Record fixed area separately.
3. Compare each passing gate netlist against the actual staged RTL,
   including a negative control. Replay the same public examples as
   G25 and G28 with the submitted cell models. Report differences
   even if either netlist becomes larger or slower.

Only paired layouts under this experiment answer the price question.
Do not generalize one route to a technology-independent cost or to
a changed production submission.
