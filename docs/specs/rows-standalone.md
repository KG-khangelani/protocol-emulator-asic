# G53. Standalone timing contracts for B1

20 December 2026. Apply [G52](timed-rows.md) to the exact
[last-tick SPI](spi-deadline.md) and [training UART](uart-training.md)
tasks. Keep the same synchronized instructions, sampled pins and
status codes as defined in each workload. All addresses and word
counts refer to the B1 ISA. A host must check for device ID `0xb1`.

## SPI

Use a single image, arbitrary stable reply byte in TX0, no feedback,
two disabled input flushes, five raw idle clocks before the request
and eight MSB-first bits. Each half independently lasts 15 or 16
clocks. Count from raw age zero. Arbitrary data until age 29 must
work, including the shortest bit. Require the exact G24 output on
every clock, the original trailer of 16 selected low ticks, DONE,
valid and correct readback and sticky HALT. Update the driven reply
four clocks after each bit boundary and release it four clocks after
the final falling edge, each at zero-based offset 4.
Count release after a fault inclusively from 1, as in G31.

Allow legal cuts after five raw clocks of a selection through the
end of the final high, with the last level parked four clocks then
four idle clocks. Require the same reply and a fresh arbitrary request
on retry. Discard any partial byte, including one prefetched into
RX at an interrupted final bit. A client considers RX valid only
together with DONE. A late cut may leave an old RX-valid flag.

With no restrictions on synchronized inputs after reset, four
consecutive high CS samples must force release, and any selected
stationary clock must cause released HALT by sample 93. Check a
stricter pair of deadlines. Test 18 stationary samples for MISO
release and 19 for HALT. Try 17 and 18 respectively and distinguish
a failure of one binary from a bound on the whole machine. Compare
raw bus and synchronized deadlines separately. In particular, check
the case in which a long legal half and a stall first differ on
sample 17. Use a second copy of the actual engine to test whether a
new input can affect either output vector on the same edge.

## UART

Use 434 clocks per cell, one idle cell, sixteen 8-N-1 frames of
`0x55`, then two independently chosen live bytes and sticky HALT.
Check every edge, including each start bit, both stop bits of the
live pair and first halted clock. Require symbolic coverage of both
payloads. Also try a compressed clock period as a control.

## Evidence

Check the real top on both simulators with the G31 fixtures, aborted
and malformed requests, a stalled tail, an early capture and a missing
guard. Test all 65,536 byte pairs and all 65,536 schedules in a
permutation sweep. Use induction for independent symbolic choices
and repeated interruptions, with nonvacuous reachability checks.
Attach later selected netlist results separately in G54. Maintain
the distinction between protocol pin monitors and the architectural
state used to strengthen the inductions. No analog timing claim.
