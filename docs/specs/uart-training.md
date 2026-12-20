# G45. When do an internal delay and a counted loop both become necessary?

20 December 2026. Test an autonomous UART training prefix on frozen
0x22. The [K = 29 SPI target](spi-deadline.md) already requires five
specific instruction families. Can two programs on the **same**
instruction subset force a larger minimum? Count the nine v1 families,
including WAIT and WAIT_PIN separately. No change to the decoder,
SRAM, protected inputs or loader. A separate experiment may price a
reduced machine. Do not infer its area from the names of operations.

## Digital workload

One fixed image for N consecutive 8N1 frames of `0x55`, followed
without gaps by two frames containing arbitrary TX0 then arbitrary
TX1. All 65,536 pairs must work on that image. One load from reset,
synchronous operation, no reloading, assistance, interruption, extra
outputs, pin feedback or timed input. All sampled input pins are zero.
The reply registers are fixed for the run. RX and its valid bit are
unused. Require correct fetch, continuous enable and no fault.

The transmitter owns only uio0, driven push-pull. Check all eight
output values and all eight enables. Use one high idle cell beginning
on the first active step. Each character has one low start cell,
eight LSB-first data cells and one high stop cell. Each cell lasts
exactly 434 engine steps. The 0x55 frames alternate on every cell,
including the start and stop. HALT exactly at the next cell boundary
after the final stop. Preserve driven idle thereafter. The test
uses a clock count, with no requirement for measured baud accuracy
on a real board.

## Tests

1. Test N = 16. Find the inclusion-minimal subsets and count every
   mask across the nine families. Pair the UART result with the
   full timing, interruption and arbitrary input obligations at
   K = 29 from G31. Intersect on operation sets. Allow separate
   binaries and public loads, with at most 128 words per image.
2. Find the fewest training frames that require **both** WAIT and
   LOOP, even with every other operation available. First hypothesis
   is six. Attempt to eliminate either instruction using timed input
   tests, overlapping loop bodies, jumps, serial data or staggered
   delayed samples. Retain a shorter witness without either
   instruction. Charge the entire payload suffix and sticky HALT.
3. Check the bounds against the actual sequencer using local formal
   properties and independent counting. Include positive witnesses
   and deliberately incorrect rules. Check complete waveforms,
   exact cell lengths, the two live payloads, direction, enable and
   terminal state against independent expectations. Include off-by-one
   timing and payload counterexamples. Use public loading on Icarus,
   Verilator and the qualified functional gates.
4. Report what follows for the combined workload and where it stops.
   An application that specializes program bytes to the particular
   serial data, gets an external timer or reads a training pulse
   back on an input solves a different problem. Preserve the earlier
   G2 and E0072 evidence and keep G43 and G44 separately reproducible.
