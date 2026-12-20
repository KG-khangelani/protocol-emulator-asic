# Capture a relative arrival with two feedback pins or none

[G39 contract](../../docs/specs/four-capture.md) · [Measurements](../../evidence/E0111-four-capture/README.md) · [Firmware](firmware.py) · [Reader](decode.py)

For one isolated STOP after a shared START, recover the exact raw onset
from 0 through 49,999,999, or report that no event occurred. The following
three choices reach the minimum number of **fixed binary count outputs**
for each engine budget under the [terminal interface](../single_tick/README.md#costs-and-lower-bounds).
The comparison counts all count outputs, including any used only at readout.

| Engines | Count outputs | Event inputs | Loaded / allocated words | Sum of load clocks | Parallel load clocks | Read after edge |
|---:|---:|---:|---:|---:|---:|---:|
| [3](../eight_pins/README.md) | 8 | 6 | 383 / 384 | 3,190 | 1,066 | 50,000,008 |
| 4 | 2 | 8 | 492 / 512 | 4,102 | 1,058 | 50,000,006 |
| 5 | 0 | 10 | 505 / 640 | 4,220 | 1,058 | 50,000,006 |

Use edge **50,000,008** or later for a common comparison. START and
STOP each fan out to all copies. Each engine also has the ordinary
v1 control, clock, reset, loader and status interface. This table
does not price board routing. Counting event inputs and count outputs
together gives 14, 10 and 10 device pins. Under that metric the fifth
engine buys freedom from feedback, with the same number of event and
count pins combined as the fourth.

## Build, validate and read

Run these commands from the repository root with Python 3.11 or newer.
Each build requires a new destination.

```sh
python -B tools/time_capture.py build --engines 4 --out build/timer-four
python -B tools/time_capture.py check build/timer-four
python -B tools/time_capture.py read build/timer-four build/timer-four/examples/last-gap.json
python -B tools/time_capture.py read build/timer-four build/timer-four/examples/absent.json
python -B tools/time_capture.py build --engines 5 --out build/timer-five
python -B tools/time_capture.py read build/timer-five build/timer-five/examples/last.json
```

Expect tick 49,974,331 even with a running fourth device, then no
event, then 49,999,999. The default `--engines 3` builds the
[three-copy version](../eight_pins/README.md). The [tool](../../tools/time_capture.py)
reassembles each binary and checks the complete qualification receipt.
It writes the ordinary per-chip artifacts and one `parallel-load.json`.
Each row of that file is one clock across all devices. It pads only
the initial reset of a shorter public loading plan.

1. Use a single continuously enabled clock after the
   [public load and readback](../../docs/specs/g3-program-toolchain.md).
   Keep both events low during the six enabled idle clocks after the load.
   On four engines, feed only UIO 2 and 3 of the medium copy back
   to themselves, returning each output at the next input sample.
   The five-engine version needs no such wires.
2. Give every device a one-clock START on UIO 0. Tick zero is the
   **next raw sample**. Present at most one STOP pulse on UIO 1, high
   for one or more sampled clocks. Keep all other inputs quiet.
   The same two raw event histories must reach all copies. Keep
   clocks enabled and avoid writes, resets or another STOP through readout.
3. After the stated deadline, use `ui_in=0` to inspect `uo_out[7:5]`.
   For a healthy running state (001 or 011), keep only `"running"`
   and `uio_oe`. For HALT (101), keep the original status byte, read
   the full PC with `ui_in=0x66`, and record `uio_out` and `uio_oe`.
   Reject every other state. Read order and halt times encode no data.
4. Supply this normalized observation to `read` as a separate file.
   Set `elapsed` to the earliest actual post-edge status tick. For
   example, the four-engine final tick gives the following record.

```json
{
  "elapsed": 50000006,
  "phase63": {"status": 164, "pc": 100, "gpio": 0, "oe": 0},
  "phase62": {"status": 172, "pc": 76, "gpio": 0, "oe": 0},
  "phase61": {"status": 176, "pc": 16, "gpio": 0, "oe": 0},
  "medium": {"status": 184, "pc": 56, "gpio": 12, "oe": 12}
}
```

All phases running alongside the running medium means absence.
A missing status is an error. No copy reports how long STOP stayed
high. A fresh acquisition requires rearming all copies. A status
record cannot establish its own capture time, validate synchrony or
detect every plausible bit error.

## How four copies resolve the tick

Three direct phase programs have 63, 62 and 61 slots. The program
counter of the HALT instruction names the slot, with PC `2 + 2i`
for zero-based slot `i`. The three answers fix a residue modulo
238,266. At most 210 candidate ticks in the measurement have this
residue. The [certificate](certificate.py) checks every phase triple.

A fourth program cycles through four count values on UIO 2 and 3.
Each has 53 waits, the first 1,086 clocks wide, the other 52 each
1,130 clocks wide. Carry work adds 3, 4, 3 and 4 clocks. Its period
is therefore `4 × (1,086 + 52 × 1,130) + 14 = 239,398`.

- Advancing by a whole phase cycle shifts the fourth reading back
  by 1,132 ticks on this circle. The 209 possible positive shifts
  leave at least 1,132 ticks between candidates, including across
  wrap. Every onset interval, including a preceding carry, is at most
  1,130 ticks wide. A detected medium code selects at most one tick.
- A pulse that fits entirely inside a carry leaves the medium copy
  running. For each of the 14 missed positions, the certificate checks
  all 209 shifts. None hits another missed position. A running medium
  therefore also selects at most one tick.
- Five high samples always reach the next wait. Later samples cannot
  change a first match or the sticky HALT state. In the five-copy
  alternative, phase periods 59 and 5 replace the counter. Their
  295 possible pairs separate every translation of the first three
  phases through the horizon.
- A two-bit counter with 52 slots would have at most 209 codes
  including the running symbol. That cannot distinguish a phase with
  210 possible ticks. This slot minimum applies to this counter family.

## Reproduce

The [runner](run.py) uses six unique full v1 tops. The first three
phase images are identical in the four- and five-copy measurements.
It checks both readouts on every common trial. The [period driver](period.cpp)
separately visits every distinct quiet prefix needed for both programs,
checks exact model-state equality at cycle closure, and enumerates the
joint public readings. The [measurement note](../../evidence/E0111-four-capture/README.md)
gives the scope, negative controls and timing assumptions.

```sh
python -B test/test_four_capture.py -v
python -B test/test_capture_bank.py -v
python -B test/test_time_capture.py -v
python -B -m experiments.four_capture.run --out build/four-model --compare
python -B -m experiments.four_capture.period
```

In the [locked workbench](../resident_io/README.md#reproduce), use fresh
directories for the simulator and solver runs. The period check needs the
checked SRAM model. The full replay also needs the checked PDK cell models.

```sh
python -B -m experiments.four_capture.period --out build/four-period-replay --compare
python -B -m experiments.four_capture.run --out build/four-digital --pdk-root build/local-gl/pdk --compare
```
