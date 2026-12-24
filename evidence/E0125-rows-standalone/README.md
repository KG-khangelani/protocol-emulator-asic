# E0125. Earliest release on B1 and an independent UART program

20 December 2026 · [G53](../../docs/specs/rows-standalone.md)
· [D127](../../docs/decisions/0127-use-dwell-for-exact-spi.md)
· [Record](result.json) · [Source](../../experiments/rows_service/standalone.py)

## A bound for the machine

**B1 can release MISO on the 18th stationary selected sample and
halt on the 19th. Both are tight.** These are synchronized samples,
counted from one. Add two input clocks for the corresponding raw
limits of 20 and 21. Assume continuous enable, no host writes,
the exact G24 output waveform, stable TX and no pad feedback.

Take a legal 16-clock first low half and a peer that instead stays
low. Let every other input agree. Through the first 16 synchronized
samples the histories are identical. At sample 17 the legal peer
has raised SCK, and the stopped peer has not. On the legal run
the exact pin waveform still requires MISO driven. The same argument
works at the end of a 16-clock high half.

The [two-copy theorem](../../experiments/rows_service/latency.sv)
uses arbitrary starting states, row, validity, both TX slots, enable,
reset and two unrestricted pin vectors. If the 50 state bits agree
on entry, the two updated pin vectors agree. Branches can already
differ. A cover demonstrates this with a single SCK difference while
driving. No particular program or row count enters that theorem.
Consequently the stalled peer must still drive on sample 17. The
same theorem checks that entering HALT preserves the preceding pin
vectors. Released HALT therefore needs at least one more edge after
release. This is a B1 bound under the stated contract.

| First half stalled | Raw first difference | Still driven | Released | Halted |
|---|---:|---:|---:|---:|
| Low | 16 | 18 | 19 | 20 |
| High, after 16 low | 32 | 34 | 35 | 36 |

The example indices start at raw tick **zero** at selection. The
counted limits start at **one** at the onset of each stationary
level. Both legal twins deliver the expected byte.

## Construction and attempts to break it

The 67-word target spends seven rows per bit. The first low sample
enters a guard. Age 2 updates MISO. A dwell keeps checking CS and
SCK through age 14. A second dwell asks if the old level persists
through ages 15 and 16. If so, release and flag STALL on the next row.
An earlier change transfers to a guarded high half. Capture MOSI at
high age 14 and repeat the two-sample test. For a 15-clock low half
the capture is at bit age 29. For a 16-clock low it is at age 30.
The independently timed trailer releases at the required tick.

- [Unrestricted safety](../../experiments/rows_service/stationary.sv)
  passed induction for arbitrary synchronized inputs, including short
  CS pulses and malformed clocks. Four high CS samples force release.
  Both stationary deadlines hold. Shortening either by one failed at
  solver step 21 or 22 respectively. Deleting the low guard on the
  second bit also violated CS release at step 41.
- [Independent peer](../../experiments/rows_service/stream.sv)
  passed induction for arbitrary bytes, arbitrary independent 15/16
  halves and repeated legal parked cuts. MOSI is constrained only on
  high age 14. The peer checks the exact pin schedule, byte on write,
  partial scratch, rearm, DONE and HALT. Covers reached late retry,
  ordinary completion and completion with a fresh request. The
  earlier-capture variant failed at step 39.
- The two RTL simulators each replayed 569,090 public clocks on the
  complete top. Of 331 matched probes, 15 and 16 were the two fixed
  widths delivered. The other 60 widths and the uneven peer stalled.
  All 252 interruptions delivered the fresh request, with up to six
  raw clocks to release. All 16 stalls halted within 21 raw clocks.
  Another 244 mixed-width interruptions in a row ended with RX `ef`.
  All 75 G31 boundary cases and all 124 data-prefix probes passed.
- The [Verilator pin sweep](../../experiments/rows_service/pairs.sv)
  exercised all 65,536 TX/RX pairs, pairing them bijectively with
  all 65,536 half-width vectors. It checked 18,284,544 waveform
  clocks, plus 327,680 loader, flush and read clocks after the
  initial 564-edge load. The permutation is one sample per pair.
  The induction covers their cross product.
- When only the final tick is dependable, sampling one edge earlier
  returned `96` instead of `69` hexadecimal with the normal DONE.
  One less trailer clock reported STALL on a legal exchange. One more
  let missing deselection run to raw clock 22. Removing the low guard
  delayed release from 5 to 33 clocks on an early-high example.

## Same hardware, separate UART image

The [48-word transmitter](../../experiments/rows_service/standalone.py)
uses one repeated low/high pair to send sixteen `55` hexadecimal
frames, followed by two independent live bytes. [Induction](../../experiments/rows_service/training.sv)
checks 434 clocks per cell, all 181 cells, the full output and the
first halted edge, 78,555. Both bytes are arbitrary constants.
The public comparison also exercises four pairs on a three-clock
variant. No receive path, frequency tolerance or physical clock
qualification is inferred from this transmitter.

## Replay

```sh
python -B -m experiments.rows_service.run
python -B -m experiments.rows_service.run --out build/check-standalone --eda --compare
```

The first command regenerates model observations and validates the
receipt. The second executes the RTL, permutation sweep and eleven
solver jobs (four inductions, three covers and four required failures).
Use a fresh folder in the locked workbench. Model-only output includes
the exact assembly sources. Gate comparison is recorded separately
under G54. Production hardware remains unchanged.
