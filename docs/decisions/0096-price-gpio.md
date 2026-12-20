# D96. Use a routed GPIO reference for control-only workloads

20 December 2026 · [G18](../specs/resident-io.md) · [E0092](../../evidence/E0092-routed-controls/README.md)

Compare a controller that has SET, WAIT, WAIT_PIN, LOOP and HALT with
the full chip at the same 8×4 outline, SRAM, loading interface, clock
constraint and electrical limits. Use the eleven-buffer route. Preserve
the original route, resizer trial and six-buffer trial as failed controls.

The measured saving is 22.86% of standard cells or 12.65% with SRAM
included. The die outline is unchanged. The [two-copy
proof](../../evidence/E0091-resident-io/README.md) shows that different
payload bytes cannot influence this design's driven pins under identical
instructions and external histories. Its small area is relevant to
recognition and fixed responses. A TX-dependent exchange needs a separate
comparison.

Require a passing extracted timing and electrical audit with the actual
violation counts before using a route as a feasible point. Keep all
experimental implementations outside the production manifest.
