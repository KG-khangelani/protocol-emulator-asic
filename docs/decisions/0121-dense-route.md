# D121. Keep the dense store as a separate physical experiment

20 December 2026 · [Ordered loading](0120-ordered-initialization.md) ·
[Interface](../specs/dense-store.md) ·
[Measured routes](../../evidence/E0119-dense-route/README.md)

Compare each dense system with the earlier layout using its own
instruction engine. Use the full production engine as the A1 control
and the closed E0096 seven-class controller as the A2 control. Charge
for the complete placed implementation, including any electrical
repair. Keep the single SRAM and the 8×4 outline fixed.

Track cell area, fixed SRAM area and routed wire length separately.
Replacing the validity bitmap removes 118 net state bits, after
counting the wider bank, the initialized count and the sticky error.
Physical savings also include decoder, placement and buffering
changes. Pricing a smaller die needs its own floorplan and layout.

Retain both original routes as electrical failures even though they
pass the formal logic comparisons. A1 exceeded slew and fanout
limits. A2 overloaded a memory output. Require the same three corners,
load limits and clock constraint after adding buffers. Keep the SRAM
read-data to write-enable path in timing analysis. Equality of the
settled write decision for arbitrary current memory outputs says
nothing about transient behavior as the controls change.

Leave the qualified production files and interface ID `0x22` intact.
Moving to either new ID would require a loader migration, review of
the sparse-write tradeoff and fresh production qualification.
