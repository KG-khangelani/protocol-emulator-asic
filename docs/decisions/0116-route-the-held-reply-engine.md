# D116. Use the five-class layout for the held SPI reference

20 December 2026 · [G42](../specs/held-route.md) ·
[E0114 measurements](../../evidence/E0114-held-route/README.md) ·
[Held-output contract](0115-spi-ceiling.md)

Use the reduced preserving-branch layout when pricing the 121-word
program for independently variable half widths of 7 through 87 clocks.
It retains SET, LOOP, WAIT_PIN, SHIFT_STEP and HALT. The period register
can be replaced with zero under the reduced decoder. The two loop
addresses, remaining count and active flag are retained.

With the same memory and die, this route uses 53,553.8 µm² of standard
cells, 17.53% below the full E0072 comparison. Including the shared SRAM
reduces the difference to 9.95%. The four-class reference remains
smaller. The five-class split-phase reference uses 2,322.4 µm² fewer
standard cells and serves a different input aperture. The figures
describe whole layouts, including their different buffering needs.

Keep the preserving timeout mode experimental. Production 0x22 reserves
it, and the public interface identifier alone cannot distinguish the
two decoders. Leave the production profile, programming tools and
qualified hardware unchanged. Revisit the choice if the workload
requires independent drive and sample or if the timing contract changes.
