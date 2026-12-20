# E0116. What the seventh operation preserves on SPI and UART

20 December 2026 · [G44 contract](../../docs/specs/seven-serial.md) ·
[D118](../../docs/decisions/0118-separate-uart-wire-and-capture.md) ·
[Machine record](result.json) · [Reproduce](../../experiments/seven_serial/README.md)

**The seven-operation controller reproduced every archived SPI host
trace. It reproduced the two UART frames on the wire with a new
transmitter. It cannot reproduce every UART observation simultaneously.**
At the first eighth-bit launch the old transmitter can drive a new bit
and commit dummy RX on the same tick. The smaller engine requires a
second tick. On receive, the first sample and the first dummy enable
also compete for a tick.

## Scope and coverage

The isolated [E0072 engine](../E0072-isa-pareto-ablation/README.md)
retains `SET`, `WAIT`, `WAIT_PIN`, `LOOP`, `DRIVE`, `SAMPLE` and `HALT`.
The [generator](../../experiments/isa_pareto/run_pareto.py) reproduced
its recorded engine hash. Each test used the public banked loader,
read every instruction byte back and checked both payloads. The
runtime observer used public selectors inside each 20 ns cycle.
The [production lock](../../tools/production-profile.json) was checked
before and after the run.

| Common public suite | Cases per implementation |
|---|---:|
| Original SPI transactions | 1,052 |
| Additional SPI controls | 6 |
| UART transmit including the older image | 264 |
| UART receive including faults and sample probes | 392 |
| Removed encodings and a legal control | 7 |
| **Total** | **1,721** |

Icarus and Verilator on RTL and Icarus on the
[E0096 repaired seven-triple netlist](../E0096-repaired-routes/README.md)
produced identical records for all **1,126,029 edges**, including
322,214 loader and handoff edges. The gate run covers the full common
suite. The [compressed capture](pins.bin.gz) contains one shared copy
of the seven recorded bytes per edge. During a loader write the external
host owns UIO, so the recorder checks output enable and masks the
disabled data value. [Receipts](receipt.json) bind the stimulus,
versions, hardware and observation hashes.

Separate Verilator tests updated the payload registers, flushed the
synchronizer and checked all **65,536 independent byte pairs** for each
of three programs. These use periods 2 for TX and 4 for each RX layout,
with one input alignment on receive. The 434-clock results use specific
hardware vectors plus a [static calculation](../../experiments/seven_serial/timing.py)
of all bit positions. No 434-clock exhaustive hardware sweep is claimed.

## SPI keeps the same programs

The eight [G3 sources](../../programs/od128-sram-v1/README.md) already
use the retained instructions. With 25 ticks per half-period they give
1 MHz at the target clock. The original public test has an asymmetric
case mix.

| Mode | Words per order | Accepted held inputs | Rejected edge-only inputs |
|---|---:|---:|---:|
| 0 | 8 | 6 | 0 |
| 1 | 10 | 518 | 2 |
| 2 | 8 | 6 | 0 |
| 3 | 10 | 518 | 2 |

The [original wire oracle](../../tools/spi_four_mode_oracle.py)
and both hashes of each [archived transaction](../E0030-timed-gpio-comparison/comparison/compact10/public-icarus/records/cases.jsonl.gz)
agree, including the RUN versus WAIT sequence. Modes 1 and 3 sweep
all received bytes in each order with paired TX values. Modes 0 and
2 use early, late and mixed responses in each order. All support the
declared [input hold](../../docs/specs/p-spi-host-4mode.md). The target
supplies 0x69 at the wire sample in the edge-only control and the
complement between edges. Capture at sample +24 consumes raw sample
+22, returning 0x96. Four additional edge-only probes confirmed the
same failure on modes 0 and 2.

Two more controls moved the first SCK transition of each mode-0 cell
by one tick, compensating the delay before the next launch. Each still
returned 0x69. The oracle rejected the early and late variants at
edges 27 and 28 respectively. A correct RX register alone misses both.

## UART transmit has a one-tick lower bound

The [E0072 example](../../test/test_pareto_min7_public.py) with payloads
0xa5 and 0x3c still passes its own midpoint decoder. Against the
[G2 waveform](../../test/test.py) its 16 words start at edge 2, spend
435 ticks in the first start cell, differ at edges 2, 5,645, 7,381 and
8,249, and halt at 8,684. The expected first start is 3 and HALT is
8,683. A loop header costs one edge in each start cell.

The [replacement](../../experiments/seven_serial/firmware.py) includes
that cost in its waits and places the two frames explicitly. Each of
the 263 new TX cases matched the wire and HALT. These include the
original 256 complementary pairs at period 2, the four required pairs
at period 434, and three further 434-clock tests. The first dummy
valid probe failed on **all 263**. With period 434 it reads zero at
edge 3,475 and one at 3,476. Changing the dummy input between frames
also exposed the second raw write at 7,816. In the original 16-word
example validity only rose at 3,908.

The one-tick delay is minimal with these requirements.

1. Start invalid, load two independent bytes in TX0 and TX1, and use
   one fixed image. Hold the external inputs fixed with no feedback,
   loader service or spare output. All successful paths have the same
   instruction timing across payloads. Payload bits do not select
   branches or determine instruction validity.
2. Only `SAMPLE` can commit a byte on this engine. A first commit needs
   eight matched `DRIVE` and `SAMPLE` pairs without abandoning the shift.
   Every drive must use pin 0. Even open drain would pull a different
   TX pin low on the all-zero pair, violating ownership. Pin 0 itself
   must be driven throughout, excluding an open-drain release on ones.
3. Each of those eight drives presents a different variable bit of
   a single payload. None can occur during fixed idle, start or stop.
   Two distinct coordinates cannot occupy the same wire cell for all
   payloads. The eighth drive can therefore be no earlier than data
   bit seven. Its paired sample requires at least the next edge.

This also excludes priming the valid flag with an earlier transfer
under those assumptions. The replacement attains the bound. It uses
40 words including its terminal layout to retain status `0xa7`. There
is no program-size optimality claim.

## UART receive and the host

The two 40-word layouts first differ on the dummy TX output. At the
434-clock point with first start at quarter 17, bit zero's center
reaches the engine at edge 658.

| Layout | Dummy goes high | First sample | Next 15 samples | Raw commits | HALT |
|---|---:|---:|---|---|---:|
| Original | 658 | 658 | centers | 3,696 and 8,036 | 8,471 |
| `pin434` | 658 | 659 | centers | 3,696 and 8,036 | 8,471 |
| `center434` | 657 | 658 | centers | 3,696 and 8,036 | 8,471 |

An instruction that enables the dummy cannot also sample the input.
The first layout recovers the lost tick before the next sample.
The raw-word calculation subtracts the two input stages and identifies
all sixteen source cells for each of four input phases at periods 4
and 434. This uses the exact-ratio, held [8N1 input](../../docs/specs/p-uart-rx-8n1.md).
A single-raw-tick guarantee would be stronger.

The 392 RX trials include 279 well-framed batches, 102 deliberately
unstable inputs and eleven failure or interruption cases. At period 4,
flipping just one observation at the nominal center or either neighbor
identified all sixteen sampling instants on each layout. Only the first
`pin4` sample moved. Period 434 repeated the first-bit test for both
layouts. A one-tick glitch at the consumed sample can silently change
data without a framing error.

The unchanged [host reader](../../tools/uart_rx_host_service.py) only
receives observations at its scheduled polls and copies. With gap
4,338 and latency 2 the worst phase copies byte one at 8,035, one
edge before overwrite. It accepts the pair at 12,373. At period 4,
delaying a copy until the overwrite at 81 gives identical observations
for first bytes 0x5a and 0x96 followed by 0xa5. A late reader cannot
recover the first byte. The original [service rule](../../docs/specs/p-uart-rx-host-service.md)
still applies.

At both periods a false start, a missing first or second start, and
a bad first or second stop reject the batch. Bad stops leave valid
raw data. Disable froze the tentative result, reset cleared it, and a
fresh load accepted the next pair. In the new layouts the full HALT
PC is 39, whose low five bits give 7. A first bad stop now reports
0xf6 and a missing second start reports 0xf7. The normal host checks
for fault and successful status, without depending on the old body PCs.

## Two challenges that failed

- The [initial sweep](first-sweep.txt) assumed that a payload write
  zeroed the old raw result. It stopped at pair 0x00/0x02, edge one.
  The [bench](first-sweep.sv.gz) and [failure receipt](first-sweep.json)
  are retained. The [data store](../../src/m1_data_store.v) clears
  validity only. The corrected sweeps checked the preceding raw byte
  and zero validity, including 0x01 left by the preceding pair.
- A proposed decoder collision relied on ignoring bit 21. The E0072
  transform sets an internal burst signal to zero. The actual
  [phase predicates](../../src/m1_engine.v) still test the **raw bit**.
  Toggling it in the legal split loop produces legacy burst periods
  16,384 and 32,768. Both faulted, including the second after a legal
  prepared drive. The legal loop halted with 0xff. The counterfactual
  counts in `scores.decoder.if_bit21_ignored` describe only the discarded
  hypothesis. The standard period-434 burst and manual step also faulted.

These results establish digital behavior on the identified programs
and implementations. They do not establish general instruction
equivalence, pad or analog timing, baud tolerance, physical qualification,
or an instruction-set minimum.
