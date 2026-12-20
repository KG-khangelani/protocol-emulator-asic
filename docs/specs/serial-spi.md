# G32. Can one image use serial data to choose another protocol's reply?

Prospective experiment, 20 December 2026. Combine [G17](resident-io.md)
and [G16](resident-io.md) on a single frozen v1. Require a real data
dependency across protocols, an arbitrary TX0 and TX1, and repeated
service without a host write after loading. No external decoder or
output-to-input path. This is a sequential service with one pending
decision. It has no queue for traffic arriving during another exchange.

## Observable requirements

- Pin 7 receives a low start, nine LSB-first data bits and a high stop
  at a nominal 16 clocks per bit. Check the center of the start, all
  data cells and the stop. Use even parity as one decision and a
  different predicate as a programming control. Allow a different
  even serial period on reassembly.
- On acceptance, use the decision to choose TX0 for true and TX1 for
  false. Require CS high at the sample immediately after the stop
  check. Signal READY on pin 4. Select only after READY. Keep the
  serial input idle through completion and at least eight more clocks.
- Use SCK, MOSI, active-low CS and MISO on pins 0–3. Use G16's 15/16
  requester, trailer and parked interrupts. Check all eight selected
  reply bits and completion. On legal interruption keep the decision
  for retry with no new serial input. Require MISO release by six pin
  clocks and distinguish a selected clock stall. Return to listening
  after a successful exchange or a recovered error.
- Mark DONE on pin 5. At DONE, read the received byte on the dedicated
  runtime selector. Never take RX-valid alone as evidence of success.
  Mark errors on pin 6, with MISO released. Check a missing request,
  missing edge, preselection, framing error and a serial line left low.
  Include a mismatched program, changing the timing by one clock and
  a deliberately early next frame.

## Evidence

Check all serial symbols, every request byte, both choices with
independently variable payloads, back-to-back classification, repeated
abort and retry, and autonomous rearm through at least 1,024 services.
Show an explicit bound for the proved digital timing contract. Separate
symbolic proof of the actual engine from public Icarus, Verilator and
functional gate traces. Account for loading and any host reads. Admit
only host-isolated loaders, two flush clocks, fixed enable and a correct
program on the existing interface. No live device or concurrent UART
and SPI service claim.
