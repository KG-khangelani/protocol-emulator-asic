# D110. Price constant-state removal separately from opcode removal

20 December 2026 · [G36](../specs/constant-state.md) · [Measurements](../../evidence/E0108-constant-state/README.md) · [Earlier pair](0101-route-both-minima.md)

For comparisons within this floorplan use the constant-reduced
four-operation and split five-operation designs, together with their
decoder-only predecessors. A decoder edit left 25 and nine unnecessary
mapped flip-flops, respectively. Prove the unused state constant under
arbitrary words and enables before removing it. Retain the low period
bit on the split design. Fixing that bit to zero changed prefetch at
step five.

After rerouting, four operations cost 48,101.6 µm² of standard cells.
The split version costs 51,231.4 µm² and permits a later receive
sample. The previous near tie reversed. The smaller design needs the
data earlier. If operation count alone selected the design, that input
requirement would disappear from the comparison.

The 3,129.8 µm² difference is a measurement of these two layouts. The
cost includes logic optimization, placement, buffering and routing
effects. It cannot be assigned to one specific instruction or register.
The SRAM, public ports, area outline and production files remain fixed.
Use the [rebuild procedure](../../experiments/trimmed/README.md)
when qualifying a different implementation.
