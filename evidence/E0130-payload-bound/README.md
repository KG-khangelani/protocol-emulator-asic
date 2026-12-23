# E0130. Two bytes still matter after MISO goes quiet

20 December 2026 · [G57](../../docs/specs/payload-exchange.md) ·
[D132](../../docs/decisions/0132-count-both-live-bytes.md) ·
[Receipt](result.json) · [Reproduce](../../experiments/payload_bound/README.md)

**No fixed B1 image can meet this exchange.** It would have to
distinguish 65,536 histories at a point where at most 64,768 can
remain distinguishable. The result holds even for exact 16-clock
cells, an idle host, no interrupted frames and at most one retry.

The UART sender supplies byte A. During eight SPI data clocks the
device sends A and receives byte B. After MISO release a ninth
clock tells it whether to retry with A or send B back on UART.
Both bytes are independent.

## Two continuations distinguish every history

Use [these raw pin traces](../../experiments/payload_bound/witness.py)
with one fixed image and fixed initial payloads. Start UART at
tick 16, select SPI at 180, and supply sixteen low and sixteen
high clocks per bit. The eighth fall is 436. MISO must stay driven
through 439 and be released on 440. At that edge the two input
stages both hold `0x80` and all histories have the same output,
`0x50` with enable `0x70`. In particular, there is no pad feedback.

```mermaid
flowchart LR
    A[UART byte A] --> B[SPI sends A and receives B]
    B --> C[Release at 440]
    C --> D{MOSI at 454}
    D -->|High| E[UART sends B from 505]
    D -->|Low| F[Select again at 492]
    F --> G[SPI sends A again]
```

Both continuations use the same inputs up to the decision. Each
continuation is fixed independently of A and B. On retry, the new
SPI input is `0x96` and the second attempt is accepted. Compare any
two different pairs. If A differs, the retry must show a different
MISO bit. Otherwise B differs, and acceptance must show a different
UART data bit. Even if the first reply was visible to an observer,
the requester supplies none of it back.

The checker visits the full Cartesian product. It extracts input
symbols from the raw inputs and response symbols from the required
output levels. It marks two 65,536-entry arrays by decoded value.
Uniqueness depends on direct comparisons. Digests identify the
byte streams. Keeping only one continuation leaves 256 signatures.
Losing one UART return bit leaves 32,768. These are **required**
waveforms, independent of any controller implementation.

## What can still influence the pins?

The [two-copy check](../../experiments/payload_bound/pair.sv) uses
the [B1 RTL](../../experiments/timed_rows/engine.v) with its actual
top, data store, synchronizers and ordered program store. Each copy
has a functional 256×32 SRAM with a read-only observation port.
Z3 completed base and induction checks on a model with 74 assertions.
It does not assume scratch, RX, PC, timers or memories start equal.

1. A release after drive that can continue is a completed ACT row.
   The [per-copy check](../../experiments/payload_bound/cut.svh)
   requires RUN with zero time left and unchanged scratch. A fault
   also releases pins, but is terminal. A PC outside the committed
   length faults on the next active fetch. Address 255 cannot serve
   as an extra continuing state.
2. TX0, TX1, the word-zero shadow, count, length and readiness hold.
   The program receives no writes. After an active edge, a valid
   instruction equals the row at the current PC. At PC zero use
   the fixed shadow. For the initial loader and SRAM contents see
   [E0124](../E0124-timed-rows/README.md). Independent memories in
   the proof may differ. The equal-word premise used here follows
   from loading one fixed program into both copies.
3. Under common future raw inputs, equal current engine state,
   synchronizer stages, fixed registers and fetched row give equal
   next engine state and pins. The two RX bytes and valid flags
   need not agree. Applying this implication at each successive PC
   preserves equality. At the release all the variable engine state
   is therefore accounted for by **PC and scratch**.

This gives 255 × 256 = **65,280**, already too few. There is a
second bound. At the very first drive after selection, both a high
and a low MISO bit must be possible. With fixed TX values a given
row can newly drive only one level. Neither of these two distinct
rows can actively release MISO. At the mandatory release, a fixed
releasing row and common synchronized input determine a single next
PC regardless of previous timer and scratch. Thus at most 253 × 256
= **64,768** keys survive. In the same counting model the first
word count that escapes this inequality is 258. This arithmetic
does not give a construction at that size.

## Test the assumptions on the public device

A deliberately restricted [143-row program](../../experiments/payload_bound/controls.py)
uses the low bit of each byte to select `0x96` or `0xa5`. It captures
all eight MOSI bits in RX and clears scratch before release. The
four release PCs are 43, 47, 88 and 92. Both Icarus and Verilator
matched all 20,018 public edges including loads and controls.
The eight combinations of two A values, two B values and the two
continuations met their required output waveforms.

Two more cases deliberately leave that small domain.

| Change from A = `0x96`, B = `0xa5` | Required | Observed | First wrong raw tick |
|---|---|---|---:|
| A becomes `0x94`, retry | Both SPI replies `0x94` | Both `0x96` | 376 |
| B becomes `0xa7`, accept | UART returns `0xa7` | RX holds `0xa7` at DONE but UART returns `0xa5` | 537 |

Both cases reach PC 47, and each future drive trace equals its
unchanged counterpart. In the first case the original SPI reply
already differs before release. The second follows the required
behavior past DONE until the return data bit. The finite controls
illustrate the problem. The counting argument excludes all images.

Five deliberately false local statements fail at solver step 2.
For each, Yosys replays the transition with the same initial and
final observations as a control program. At release, equal PC and
scratch need not imply equal host RX. Dropping PC can merge
different paths within one image. Away from the release
edge, remaining time, scratch or a changed initial TX byte can
each affect later pins. The timestamp of the cut matters.

A raw TAKE with reserved operand bit zero set faults. A first
attempt to target 255 changed only the unused high destination.
It reached the ordinary HALT at 1. Changing the selected low
destination reached 255 and then sticky fault.

## Limits

The result needs both continuations, fixed public timing and
ownership, one loaded program, no pin feedback requirement and
no additional input carrying the history. It does not exclude a
host-assisted design, a restricted payload alphabet or another
architecture. There is no timing signoff, analog measurement or
positive extension result here.
