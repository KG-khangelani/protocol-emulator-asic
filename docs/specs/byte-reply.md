# G48. A freely programmable command byte and a retriable SPI reply

20 December 2026. Can the experimental [255-word loader](dense-store.md)
support **any** of the 2^256 binary functions of one received byte?
The existing [resident bridge](serial-spi.md) fits nine-bit parity
and an ASCII range on v1. Its general fall-through layout can exceed
even 255 words on irregular truth tables. Treat the eight-bit command
as the index of an arbitrary table. Return TX0 for a one, TX1 for a
zero. The program changes with the table. It must work for all 256
commands, independently variable payload bytes and independent SPI
requests after one load.

## Contract to test

1. Use the A1 and A2 top levels on their own interface IDs. No new
   arithmetic, memory, interconnect, bus transactions or timed input
   source. Allow SET, WAIT, WAIT_PIN, LOOP, DRIVE, SAMPLE and HALT.
2. On pin 7, detect a falling start from idle. Recheck the low
   start midpoint. Use eight LSB-first data cells of exactly P
   digital clocks, and a high stop sampled at its midpoint. P is
   even. Include P = 16 and 434. Keep CS high, SCK low and all
   outputs undriven through the decision. Only claim agreement on
   complete, stable bit cells with the exact sampled alignment.
   Try to falsify a broader center-only claim with one changed
   tick. Test a false start, bad stop and a held break.
3. Retain G32's pin map, CS guard after the stop check, READY,
   15/16-clock half widths independent within a request, MOSI timing,
   bounded stall, park on interruption, repeatable retry, DONE,
   RX readout and rearm. Require serial idle during service and
   at least eight further clocks. The peer waits for READY and for
   the end of the serial stop before selecting. Do not require
   concurrent service or queuing.
4. Try to replace many decisions by one timed input mismatch and
   one timed jump each. Price the in-order residual truth tables at
   each depth. Share identical suffixes. Count the two SPI handlers
   and *all* guard and failure paths. Provide a constructive bound
   over the entire table space and a witness exercising both banks
   and the final legal address. Compare that with what an all-center
   sampling grammar can actually fit. Retain excluded alternatives.
5. Check emitted words against independent byte and clock expectations,
   with both a difficult irregular table and controls, all command
   bytes, all request bytes, both replies and retry. Distinguish the
   universal construction from the finite RTL and gate tests. Use the
   real engine and a time-based reference to check classifier timing
   compositionally, including failures. Keep the v1 tables and
   production evidence unchanged.
