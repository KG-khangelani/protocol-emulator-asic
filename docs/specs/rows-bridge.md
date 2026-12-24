# G53. Combined serial and SPI timing on B1

20 December 2026. Keep the [B1 machine](timed-rows.md) and
[previous timed-choice workload](timed-choice.md). The separate
[standalone target](rows-standalone.md) retains its own stricter
data-aperture contract.

## Required service

Receive a low start, eight or nine LSB-first bits and a high stop
on pin 7. Recheck the start and stop at their centers. Every data
sample away from the specified center is arbitrary. P is an even
integer from 8 to 512 clocks with exact cell alignment. Cover P = 16
and 434 explicitly. Guard CS high one synchronized tick after the
stop center. At the raw stop center plus four mark READY on pin 4.

TX0 is the true reply and TX1 the false reply. The 256- or 512-entry
binary table is a compile-time input. Both bytes remain live
independent payloads. After READY and the end of stop, use the same
[requester](serial-spi.md), including all 15/16 schedules, parked
interruptions and fresh requests. Require data at high age 2.
Every other MOSI sample may vary. Update MISO at raw low age 4,
including after the initial selection. Release at the final raw fall
plus four. Signal DONE at that fall plus 19, with RX valid and equal
to the latest complete request. Allow repeated service following the
specified gap. Read RX only on completion. A held serial break must
produce just one error. Never queue a second pending command.

Require four consecutive synchronized high CS samples to release
MISO, and release by sample 20 on a stationary selected clock under
arbitrary pin histories. Test the stronger three-sample CS limit.
Test all fixed half-widths from 7 through 68. If widths outside the
original interval work, challenge independent width variation
without moving the data sample relative to each rise. A narrower low
half must still allow the four-clock output delay and three clocks
of setup to the rising edge.

## Competing schedules

1. A separate guard before transmit and receive uses six rows per
   bit and arm. Count that cost on the pressure table and exercise
   the real assembler.
2. A shorter schedule watches for deselection until a fixed low
   age, captures MOSI on bit tick 29 while checking the clock, then
   waits for the falling edge. Vary rising clocks and stalls to find
   what is lost in return for the late sample.
3. Share one row at age 1 of both halves of a bit. Use SCK as the
   discriminator between SEND and TAKE. Check the 15/16 service,
   all control paths, deadlines and independent 7…16 variation.
   Distinguish the program-specific bounds from an ISA bound.
4. For a separate nonserial image require the same two majorities,
   three vetoes and nine uneven observations over four input pins as
   G49. Use the raw pin observer and actual synchronizer.

Use a two-stage input model, assembled raw words, actual RTL and
solver witnesses. Use a full-chip disturbance sweep at all 128 data
positions for each byte. Compare decisions and READY with the A3
results. Reserve gate replay for G54. Keep the production ID and
every qualified file unchanged.
