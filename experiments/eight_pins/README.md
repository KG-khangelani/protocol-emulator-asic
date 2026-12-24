# Eight feedback pins for an exact relative tick

[G38](../../docs/specs/eight-pins.md) recovers the first high STOP
sample in 0 through 49,999,999, or true absence. Three independently
loaded copies require eight driven pins in total. This reaches the
minimum under the [G37 readout rules](../single_tick/README.md#costs-and-lower-bounds)
and the restricted word grammar below. The construction keeps a
one-tick pulse identifiable even when a counter misses it.

| Copy | Ordinary STOP windows per count | Period or finite horizon | Driven UIO | Loaded words | Load edges |
|---|---|---:|---|---:|---:|
| Phase | 63 × 1 | 63 | None | 127 | 1,058 |
| Medium | 1 × 50 plus 58 × 63 | 14,829 | 2–3 | 128 | 1,066 |
| Slow | 1 × 14,733 plus 33 × 14,741 plus 19 × 14,740 | 50,000,000 | 2–7 | 128 | 1,066 |

There are three separate 128-word stores, 383 loaded words and 3,190
load edges summed across copies. Each copy also needs two dedicated
event inputs and a common enabled clock. There is no cross-engine
signal or host activity during capture.

## One capture and readback

1. Load the [three programs](firmware.py) with their [public plans](../../docs/specs/g3-program-toolchain.md#public-loading-and-examples).
   Use interface `0x22` and keep the reset, readback and idle flush.
   The digital fixture allows six enabled idle clocks before a single
   shared high START sample at UIO 0. Keep STOP at UIO 1 low through
   START. Return the registered outputs to their own inputs on the next
   clock with no peer driving those pads.
2. **Tick zero is the raw sample immediately after START.** Assert STOP
   at most once, starting within the horizon, for any positive whole
   number of raw samples. Keep subsequent pulses away until the last
   read. Every engine must see identical START and STOP histories.
3. **Read after rising edge 50,000,008 or later.** A successful raw
   observation at `t` produces HALT after edge `t+3`, including the two
   synchronizer stages. The final successful observation can therefore
   halt at 50,000,002. On a miss, the slow engine checks six count bits
   before its overflow HALT at 50,000,008. The earlier G37 deadline
   would be premature here.
4. With `ui_in=0` check `uo_out[7:5]`. For HALT (`101`), select
   `ui_in=0x66` to read the full PC and return `[PC, count]`. Count is
   the driven GPIO value shifted right by two. Check the respective
   output-enable bytes `0x00`, `0x0c` and `0xfc`. For either healthy
   active state (`001` or `011`), return `null` and discard the live
   PC and GPIO. Reject faults, unready states and missing reads.

The phase and medium images can run indefinitely. The no-event result
requires both to be running and the slow copy to report `[7,63]`.
Restart the engines for another measurement.

## Export and read a complete bank

From the root, build a fresh directory with the [public
adapter](../../tools/time_capture.py). The build and check commands
reassemble every program and verify the [E0110 digital
record](../../evidence/E0110-eight-pins/result.json). They leave all
production files untouched.

```sh
python -B tools/time_capture.py build --out build/clock-bank
python -B tools/time_capture.py check build/clock-bank
python -B tools/time_capture.py read build/clock-bank build/clock-bank/examples/medium-gap.json
python -B tools/time_capture.py read build/clock-bank build/clock-bank/examples/absent.json
```

Expect tick 49,999,681 on the first read and no event on the second.
The bank includes seven normalized examples from the long RTL runs,
a load plan for each program and one `parallel-load.json`. The parallel
plan repeats the phase image's disabled reset for eight extra clocks
so all three loads finish on clock 1,066. Each row contains one public
loader step per device. Keep this phase distinct from the six enabled
idle clocks and the following START.

For an acquired sample, record `elapsed` as the earliest **actual**
post-edge tick at which status was read. With `ui_in=0` use each
device's public `uo_out` as the status byte. Convert only healthy
active states `001` and `011` in bits 7–5 to `"running"` and discard
their PC and output. For HALT keep the status byte, read the full PC
with `ui_in=0x66` and include `uio_out` as `gpio`. In each case `oe`
is `uio_oe`. The following normalized observation is tick zero for
a one-sample pulse. The medium copy missed it.

```json
{
  "elapsed": 50000008,
  "phase63": {"status": 162, "pc": 2, "gpio": 0, "oe": 0},
  "medium": {"status": "running", "oe": 12},
  "slow": {"status": 183, "pc": 23, "gpio": 0, "oe": 252}
}
```

Save an observation separately and pass its path as the last argument
to `read`. The reader checks all three directions and the low bits of
each stopped PC. It cannot authenticate the acquisition time, establish
that an input was simultaneous or recover a second event.

## Decode examples

Use the [decoder](decode.py) from the repository root. These three
readings give tick 0, tick 49,999,999 and no event.

```sh
python -B -m experiments.eight_pins.decode '{"phase63":[2,0],"medium":null,"slow":[23,0]}' --elapsed 50000008
python -B -m experiments.eight_pins.decode '{"phase63":[100,0],"medium":[21,3],"slow":[127,63]}'
python -B -m experiments.eight_pins.decode '{"phase63":null,"medium":null,"slow":[7,63]}'
```

`decode_three(codes, elapsed=...)` checks the earliest status-read tick
when supplied. Omitting it assumes the deadline has passed. Runtime
status cannot prove that the caller waited. Neither transition times
nor pulse lengths enter the decoder.

## Where one word matters

Keep the [G33 slow image and G34 phase image](../arrival/README.md).
The original wrapping two-bit layout permits 58 slots. The phase copy
always detects an in-range pulse. Counting a miss for each other copy
gives at most `63 × (4 × 58 + 1) × (64 × 53 + 1) = 49,805,847`
positive readouts. That falls short even before testing collisions.

The [new medium image](firmware.py) inverts the high-bit comparison.
A low value falls through to the increment from 1 to 2. A high value
branches to the clear-count SET immediately after the START wait.
Its next word is the first ordinary window, so rollover needs no
return jump. Removing one control word frees the second word needed
for slot 59. The cost is a blind tick at zero, when the same clear
executes after START. A one-sample pulse there leaves medium running.
Two samples reach PC 11 with count zero.

The four blocks each cover `50 + 58 × 63 = 3,704` observed clocks.
Their count changes cost 3, 4, 3 and 3 clocks, giving a period of
14,829. The last two ticks and tick zero form one three-clock gap
at rollover. The first onset interval runs from −2 through 50 modulo
the period, with its first actual probe at 1. The [word checker](certificate.py)
walks all four feedback paths, including that shared SET.

## Why every duration works

The slow intervals span at most 14,741 ticks. A medium interval spans
at most 63 and repeats every 14,829. At most one translated copy of
a given medium interval intersects a slow interval. The phase modulo
63 selects at most one tick inside the overlap. The [interval walk](../arrival/exact.py)
checks 799,079 intersections over the horizon and all 63 × 63 phase
offsets. This covers every pulse that reaches both counters, including
a delayed first observation during a carry.

A one-sample pulse can miss medium at 43,834 onsets or slow at 256.
These sets are disjoint. The 13 gap positions per medium period lift
to distinct phases within each slow interval. When slow overflows, all
256 possible missed onsets have distinct phase and medium pairs. The
phase engine always detects a pulse, separating these cases from
absence.

The certificate tests all 44,090 exceptional onsets at durations one
through nine, for 396,810 decodes. No longer pulse can change which
probe sees the first high. All other onsets reach both counters
immediately at every duration. For example, a pulse starting at
24,999,996 misses slow at eight samples and reaches PC 23, count 32
at nine. Both results decode to the same onset.

## What the minimum assumes

Under SET, branching WAIT_PIN, zero-count LOOP and HALT, each
nonterminal word has at most two distinct successors other than
itself. See the [G37 RTL property](../single_tick/successors.sv).
For `H` reachable HALTs and `I` other reachable words, reachability
from one entry requires `H+I−1 ≤ 2I`. Together with `H+I ≤ 128`
this gives `H ≤ 64`.

With `b` fixed binary outputs and one running symbol, a copy supplies
at most `64 × 2^b + 1` outcomes. Maximizing the product for three
copies with at most seven pins and at most six per copy gives
`65 × 129 × 4,097 = 34,353,345` at split `0,1,6`. The required
50,000,001 outcomes therefore need at least eight pins. G37's
nine-pin minimum applied to [G35 compiler layouts](../interleaved/README.md),
which use separate STOP probes between counter instructions. The
shared-clear medium program lies outside that family.

Changing the readout can change the bound. It excludes live PCs, timed
reads, output directions or faults as payload, RX history, external
state, cross-engine signalling and additional sensors.

## Failure controls and replay

- Shorten the first medium slot from 50 to 45. The interval widths
  still fit, but pulses at 781,246 and 39,062,503 can now alias on
  slow overflow.
- With only the phase copy shifted from 17 to 18, the result can be 18.
  A one-sample pulse at 3,705 followed by another at 3,768 can look
  exactly like 3,768 alone. Conversely, an early medium read at
  3,770 combined with later reads for onset 3,768 can give 3,705.
- The first count comparison follows the wrap SET by 3,705 clocks.
  With two synchronization stages, feedback valid at `SET+1+d` and
  then stable is sufficient for `d ≤ 3,702` extra clocks. In the
  [Python pin test](../../test/test_eight_pins.py), increasing that
  delay to 3,703 at onset 18,544 changes the medium count from 1 to
  2. The otherwise valid reading silently decodes as 22,261.

From the repository root use Python 3.11+ and fresh output directories.

```sh
python -B test/test_eight_pins.py -v
python -B test/test_arrival_public.py -v
python -B -m experiments.eight_pins.certificate
python -B -m experiments.eight_pins.run --out build/eight-pins --compare
```

The [runner](run.py) writes the firmware and tests rehashed single-bit
mutations. The [public campaign](../single_tick/campaign.py) separates
short prefixes from full deadline measurements. For local RTL proofs,
short RTL and functional gate cases, and full-horizon Verilator RTL,
use the [locked workbench and checked cell models](../resident_io/README.md#reproduce).

```sh
python -B -m experiments.eight_pins.run --out build/eight-pins-digital --pdk-root build/local-gl/pdk --compare
```

## Branch every onset in full RTL

Run the [additional exhaustive check](forks.py) inside the workbench.
The retained record can also be checked offline.

```sh
python -B -m experiments.eight_pins.forks --out build/g38-forks --compare
python -B -m experiments.eight_pins.forks
```

The [Verilator driver](forks.cpp) branches the quiet trajectory before
every raw tick and applies STOP. A hit yields a halted public code. A
miss must rejoin the same serialized model state reached by staying
quiet for the same number of clocks. This lets the remainder of the
quiet trajectory stand in for a missed pulse. A second branch run
shortens the first medium window to 45 and checks for a collision.
The [measurement note](../../evidence/E0110-eight-pins/README.md)
separates simulated pin observations, model-state checks and deductions.

All times refer to digital samples. A nominal second assumes 50 MHz.
No clock-accuracy, analog pulse-width, physical pad-delay, inter-die
alignment or wall-clock claim follows.
