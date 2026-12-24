# D124. Price the timed decision in a closed layout

20 December 2026 · [G50](../specs/timed-choice.md) ·
[E0122](../../evidence/E0122-choice-route/README.md)

Keep A3 as the exact-sample comparison for the ordered-store family.
Use `0xa3` explicitly. Keep the production profile and the A1 and A2
loaders unchanged.

[The program study](../../evidence/E0121-timed-choice/README.md)
makes an arbitrary nine-bit decision fit in at most 237 words, including
the two responses and retry behavior. The implementation borrows an
inactive loop register. The paired layouts show what this saves and
what it costs. The count stays at 219 flip-flops. Standard-cell area
rises 5.10% relative to repaired A2 and wire length rises 20.53%.
The increase including the unchanged SRAM is 2.49%. The same die
outline applies to both.

Use the complete cost of the closed implementations. A3's first route
had positive setup and hold margins and failed slew, capacitance and
fanout limits. Include the 35 additional buffers in its final price
and all five in A2's. The A3 layout finishes below the full A1 cell
area but omits `SHIFT_STEP` and `SHIFT_BURST`. No universal instruction
minimum follows from this comparison.

Keep the SRAM paths timed. The A3 slow setup endpoint reflects a
real distinction between an available instruction and an out-of-range
prefetch. Both the original and the repaired launch bits can change
that outcome on the functional gate model. A larger measured slack
at the same target does not imply an operating-frequency guarantee.
Any production change still requires separate qualification.
