# G51. Price the centered A2 classifier exactly

20 December 2026. The [G48 bound](../../experiments/byte_reply/BOUNDS.md)
rules out one centered layout on the 255-word
[A2 machine](dense-store.md). Determine the exact program cost in
that grammar, both per table and across all binary functions of eight
bits. Keep the production, A2 and [A3](timed-choice.md) sources fixed.

## Contract

Use the [byte reply](byte-reply.md) pin map and the two existing
[G32](serial-spi.md) SPI handlers, with the start, stop, CS, READY,
framing failure, retry and return rules unchanged. Compare even
periods from 8 through 512, including 16 and 434. Treat the data
pin as arbitrary except for one synchronized value at the center
of each data cell. Bits arrive least significant first. Each of
the 256 commands selects TX0 or TX1 from an arbitrary truth table.
Start detection, the start midpoint and the stop midpoint remain
separate checks. Keep CS high and SCK low during classification.

## Grammar

- Use the PC as the only decision state. Charge each instruction
  address once. No live loop, partial shift, hidden storage, feedback
  or host transaction participates in a decision. Reserve the two
  existing service arms, the entry and the framing code separately.
- At a sensitive center issue a zero-timeout serial WAIT_PIN. Match
  advances one address and mismatch jumps. Either polarity is legal.
  Both paths start a delay in fresh RUN control on the next tick.
  A delay can jump on the known idle chip select. A bit that cannot
  affect the outcome on that path may be skipped.
- Share equal continuations at the same phase. Do not reuse a PC in
  a different layer, in the other phase or in a service routine. Count
  every landing and include the time before the first sampled bit.
  Contrast the fixed counts with the aligned A2 and timed A3 layouts.

## Acceptance

Give a lower bound, an attaining compiler and a worst table. Check
the price independently of the compiler's orientation choices. Build
a complete image reaching the last legal address. For an overflow,
retain a capacity rejection by the A2 assembler and assemble the same
decision subgraph with small terminal markers. Do not enlarge the
store, truncate a branch or claim execution of an oversized program.
Decode actual words for all 256 commands at both principal periods.
Test both decisions, center and off-center changes, and the retriable
service on the complete witness. Keep the distinction between the
counting proof, the emitted binaries and any tested public traces.

Leave a general ISA impossibility open unless the argument covers
other layouts, including live loops, reused service code and
different retry mechanisms.
