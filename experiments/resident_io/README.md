# Resident firmware for od128-sram-v1

These programs run on the existing 128-word store and interface `0x22`.
The assembler and the model need Python 3.11 or later with the standard
library. Run these commands from the repository root. Each output path
must be new.

```sh
python -B -m experiments.resident_io.build examples --out build/resident-programs
python -B -m experiments.resident_io.build event experiments/event_program/detector.json --out build/my-detector
python -B -m experiments.resident_io.build spi --min-half 12 --slack 1 --tx0 0x96 --out build/my-spi
python -B -m experiments.resident_io.build serial --bits 9 --ones 0 2 4 6 8 --period 434 --out build/my-parity
python -B -m experiments.resident_io.build serial --table my-table.json --period 16 --out build/my-rule
```

Each image comes with `program.asm`, `program.bin`, `program.lst`,
`program.json`, `load-plan.json`, `cost.json` and `parameters.json`.
The last file records the source parameters and, for a serial decision,
the program-size certificate. The binary is little endian. Follow
[the loading contract](../../docs/specs/g3-program-toolchain.md) with the
peer isolated. Check all readback bytes before accepting a program.
Keep both idle flush clocks. Repeated backward-branch warnings are
expected for programs that wait indefinitely.

## Choose the contract before loading

| Image | Runtime inputs on UIO | Runtime outputs on UIO | When to consume a result |
|---|---|---|---|
| `detector` | 0 ready, 1 ACK | 4 expose, 5 latch, 6 alarm | Sample the pulses. Allow two inactive ready samples after service. |
| `feed` | 0 window, 2 primary, 3 backup | 4 primary, 5 backup, 6 missing | The extra window defines when absence matters. |
| `spi` and `spi_N` | 0 SCK, 1 MOSI, 2 CS low | 3 MISO, 4 done, 5 stall | Require DONE and HALT before consuming RX-valid and RX. |
| `parity`, `parity_434` | 1 serial line, idle high | 4 even, 5 odd, 6 bad stop | One pulse per accepted nine-bit field including its parity bit. |
| `majority`, `population_931` | 1 serial line, idle high | 4 yes, 5 no, 6 bad stop | Accept ≥5 of 8 or a count in {0,1,5,7,8,9} of 9 respectively. |

- Events accept an [event-program-v1](../event_program/detector.json) object.
  The root must contain only an `await` with an empty `miss`. Timeout retries
  the root. Each completed response waits for two consecutive inactive
  samples. A one-sample idle gap halts released. Busy events can be lost.
  A held or absent request can wait forever. No event queue is provided.
- SPI uses a selected, MSB-first, Mode-0 byte, with the request data stable
  from the start of each low half through the end of its high half. Keep SCK
  low through selection. The first interval runs from selection to the first
  rising edge. Hold the final low half for 16 ticks, then deselect. The
  nominal image accepts 15 or 16 ticks per interval. The three retuned images
  accept 12–13, 24–25 and 49–50 respectively. The same TX0 value is used
  after an abort. Leave CS high for eight clocks before a fresh selection.
  A successful frame or a watchdog expiry halts. The public TX0 write
  and two idle flushes restart the resident image. TX0 changes the reply
  without changing a program byte.
- The SPI generator accepts minimum intervals ≥7, slack 0–3 and a maximum
  interval ≤93. Bounds in [E0091](../../evidence/E0091-resident-io/README.md)
  are for the stated profiles. Custom schedules, especially greater slack,
  need separate timing checks. The image also times out if the first select
  never comes.
- Serial fields use one low start bit, 1–9 data bits LSB first, then one
  high stop bit. Use an even period from 8 to 65,536 core clocks. Pin 1 must
  still be high three samples after the stop center or a valid marker may be
  followed by a quiet HALT. An invalid stop produces the error marker and
  waits for a return to idle. There is no RX history. A truth table is a
  JSON array of 2, 4, …, 512 binary integers. Entry `i` is the desired result
  for integer `i`. For example `[0,1,0,1,0,0,0,0]` accepts 1 and 3 in a
  three-bit field. The compiler rejects a layout exceeding 128 words.

The measurement convention, proof assumptions, and out-of-envelope
counterexamples are in [E0091](../../evidence/E0091-resident-io/README.md).
The workloads are digital fixtures. The event inputs represent preprocessed
flags, with no live telescope or market connection.

## Reproduce

```sh
python -B test/test_resident_io.py
python -B -m experiments.resident_io.run --out build/resident-model --compare
```

The model tier regenerates every image, the survey and the public vectors,
including a case-to-edge index. Each vector is six bytes. Byte 0 carries
`rst_n` in bit 1 and `ena` in bit 0. Bytes 1–5 carry `ui_in`, `uio_in`,
`uo_out`, `uio_out` and `uio_oe`. Digests cover concatenated bytes before
conversion to newline-delimited hex.

Use the [locked workbench](../../tools/workbench) for the next tier.
The first command fetches three cell files and verifies their locked hashes.
Skip it if the exact files are already present. Run the simulator command
in the container from the mounted repository root.

```sh
python -B evidence/E0049-review-council/panel-c/fetch_pdk_models.py --out build/local-gl/pdk/ihp-sg13cmos5l/libs.ref
python -B -m experiments.resident_io.run --out build/resident-digital --pdk-root build/local-gl/pdk --compare
```

For the extra E0075 gate comparison, add `--routed build` and put
`minimal_complete_7op.v` and `council_non_abort_waitpin.v` there.
They are local copies of the respective `final/nl/tt_um_khangelani_protocol_emulator.nl.v`
files and must match the archived digests. Without that option the seven-
opcode and extended comparisons use regenerated E0072 RTL. Both digital
tiers include production RTL on two simulators, the retained production
netlist, the original five-opcode RTL, the independent HDL sweeps and
the formal checks. Only completed tiers are credited. Use a new directory
for each invocation. The log and failing witness are retained on failure.
