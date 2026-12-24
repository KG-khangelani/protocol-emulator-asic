# G56. Can the combined B1 I²C transfer fit 128 rows?

20 December 2026. Freeze [G55](rows-i2c.md) as the comparison. Target
one B1 image of at most 128 32-bit rows for the entire write, repeated
START and read, including timeout cleanup. Use ordinary
[timed rows](timed-rows.md), the exact public loader and unchanged
[G2 digital acceptance](p-i2c-controller-100k.md).

Keep TX0 equal to the seven-bit address shifted left and TX1 equal
to the write byte. Both payloads are live. Use no per-address or
per-data assembly, host intervention or added I/O. A target can
respond with any byte. Cover all three possible negative ACKs,
every clock-release deadline, a valid result followed by timeout
and partial receive followed by timeout. Exercise a warm replacement
without reset. Isolate the target through loading and byte readback.

The primary performance target is G55's 501 nominal core clocks for
each regular cycle and each adjacent sampling pair in one segment.
Report actual low and high widths, any other wire timing changes
and whole-transaction times. Preserve slower or failed attempts as
controls. Keep the 5 ns grid, 20 ns core and two input registers.

1. Test a comparison sequence which both chooses the next action
   and initializes scratch for its successor. Explicitly check that
   the second pass through this sequence cannot hit a comparison
   prematurely. Account for every scratch value on entry to capture.
2. Independently check the scheduled actions from raw words, including
   legal synchronized alternatives, arbitrary data, ACK decisions,
   wait expiry, SDA sampling and which raw byte is public. State the
   correct-fetch, transport and target assumptions.
3. Run the unmodified combined cases from the G55 campaign through
   the G2 oracle, both RTL simulators and the selected B1 functional
   gates when available. Include release-boundary controls and
   deliberate failures of the compressed mechanisms. Compare the
   public observations with the row model and retain a host replay.

This is a construction on the 255-row B1 hardware. The 128-row
budget is a capacity test. A physically smaller store, electrical
operation or a global row minimum would require separate evidence.
