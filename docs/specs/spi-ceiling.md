# G41. How much independent variation fits if MISO stays driven?

20 December 2026. Follow [G40](spi-window.md) on both the frozen
0x22 and the E0072 preserving jump. The G40 checker kept the last
bit on the wire throughout the high half. Make this explicit here.
An early search found a promising 121-word schedule for the extended
engine. Test its upper endpoint and attempt to prove the largest
number of consecutive integer choices in a common interval [L,W].
Keep all sixteen half widths independent. Count the store limit,
including unused addresses and error exits. The engine may use any
of its operation classes.

## Contract

- One public load, five idle clocks, Mode 0, MSB first. Hold TX0 at
  the reply and permit TX1 to be any fixed function of that reply.
  One image must accept all request and reply pairs. Correct fetch,
  continuous enable, no host assistance, no pad feedback and zero
  unused inputs. MOSI is valid across the full bit. Use the G40 pins.
  Enable both marker pins at zero on the first engine step. RX starts
  invalid. Any fault fails the run.
- At each bit the peer requires the correct driven MISO value on public
  clocks rise−3 through rise+2. In addition, require that bit on all
  **synchronized** ages from two after the start of the low phase
  through the final high sample. Keep MISO enabled across bit changes.
  Release by seven public clocks after the last falling edge.
- A successful frame has a selected low trailer of 16 ticks without
  completion, then high CS. Require a fresh received byte, DONE and
  sticky HALT by the eighth synchronized high-CS step. The interrupted
  program must never complete or halt during the eight-tick abort gap.
  As in G40, abort instead of any tick from five through the final
  fall, hold the previous SCK level with CS high for four, then idle
  for four. Support arbitrary finite retries.
- From any history, four consecutive synchronized CS highs force MISO
  release, even as SCK changes. At either SCK level, 93 consecutive
  synchronized selected samples with no clock change force release
  and HALT. Fault cannot stand in for HALT. All ages start at zero.
  A WAIT_PIN decision cannot release on its own step.
- Exclude offers that use 129 or more words, a different load for
  each clock, relaxed failure recovery, a different terminal read
  policy or an extra wire. The optimum is the number of width choices
  with these conditions. Minimum program length and the broader
  sampling-only question remain separate.

## Acceptance

Check the old mixed clock and abort probes, every independent schedule
by a data-independent controller and a proved RTL relation, stationary
worst paths and an interrupted maximum-width byte with a different
retry. Retain the first wider candidate even if it fails arbitrary
clock histories. Demonstrate release and status on the E0096 repaired
gates, including the failing control. Test the necessary instruction
rules on both engines, give a finite counting argument with sensitivity
controls, and challenge the result with an independent reviewer.
Keep all production files and earlier evidence unchanged.

Also ask whether any v1 subset can attain [7,87] and how many
instruction classes the preserving engine needs for it. Classify by
the nine v1 instruction families, counting the E0072 timeout case as
one more mode of WAIT_PIN. Charge every instruction, pin, protected
edge and byte of preloaded state. Use the same continuous-drive
contract for the exclusion and the program. Record what changes
if two clock observations are missed or a loop is removed.
