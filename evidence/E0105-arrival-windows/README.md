# E0105. One engine records 3,392 arrival windows over 50 million ticks

20 December 2026 · [G33 contract](../../docs/specs/arrival.md) ·
[Measured record](result.json) · [Reproduce](../../experiments/arrival/README.md#reproduce-the-checks)

**A single 128-word program locates STOP within 14,741 ticks or
fewer over the whole horizon.** It needs six driven pins read back
as inputs and a pulse spanning at least nine consecutive samples.
At an ideal 50 MHz, the horizon is one second and the widest interval
is 294.82 µs. The host reads the result after HALT without timing an edge.

| Program | Words | Load edges | Feedback pins | Windows | Ticks covered | Required high samples |
|---|---:|---:|---:|---:|---:|---:|
| One wait | 4 | 44 | 0 | 1 | 65,536 | 1 |
| Straight ladder | 128 | 1,066 | 0 | 63 | 4,128,768 | 1 |
| Counted ladder | 128 | 1,066 | 6 | 3,392 | 50,000,000 | 9 |

## How the counted result survives

Pulse START on UIO0 with STOP low on UIO1. Tick 0 is the following
raw sample. Both inputs pass through two synchronizer stages. A STOP
sample observed at tick t produces HALT at t+3. The
[program](../../experiments/arrival/firmware.py) pairs each STOP wait
with its own HALT. A timeout jumps directly to the next wait.
For each of 64 counts, 53 waits observe
`14,733 + 33 × 14,741 + 19 × 14,740 = 781,246` ticks.

Between blocks the engine reads the count on UIO2–7, finds the
lowest zero bit and increments with a masked SET. The 63 carries
use 3, 4, 6, 6, 8 or 8 clocks according to the bit set, with
32, 16, 8, 4, 2 and 1 occurrences respectively. STOP goes unobserved
during these 256 ticks. An onset in a gap belongs to the next window
if it persists until that window opens. The shortened first wait
absorbs this uncertainty.

`64 × 781,246 + 256 = 50,000,000`

Check HALT and read the full PC with `ui_in=0x66`. Window j within
a block gives PC `23 + 2j`, with j starting at zero. The low five PC
bits alone alias windows 0 and 16. The [decoder](../../experiments/arrival/decode.py)
also checks the GPIO mask and count. PC 127 with count 63 represents
ticks 49,985,260–49,999,999. PC 7 with count 63 signals overflow.

## Checks and counterexamples

The [binary checker](../../experiments/arrival/certificate.py) derives
the partition from the actual instructions and compares carry timing
with a separate arithmetic rule. It rejected all 9,216 rehashed
single-bit mutations across the three programs and a 28-word test
image. A [separate pin-model test](../../test/test_arrival.py) checks
all 3,648 onsets with the same 128-word structure shortened to one
sample per ordinary wait.

The [local induction](../../experiments/arrival/rules.sv) checks the
engine and input synchronizer for the four issued instruction forms
under continuous enable and registered digital feedback. It passed
at depth 5. Five bounded covers reached steps 3, 4, 4, 4 and 5.
Rejecting a match on the final allowed sample failed at step 4.
The induction covers local transitions. The interval calculation
establishes full-horizon coverage under those rules.

The [public bench](../../experiments/arrival/arrival.sv) matched 15
short trials over 434,496 clocks each on Icarus RTL, Verilator RTL and
the submitted functional gates. In the 28-word image, disconnecting
count feedback gave a plausible but false interval of 15–22 for onset
36. Correct feedback returned 33–41.

Five long Verilator RTL trials used 166,634,294 clocks. At tick
12,499,994 an eight-sample pulse vanished in a carry and produced
overflow. Nine samples returned 12,499,994–12,514,734. An absent STOP
halted at tick 50,000,008. The final in-range tick and the end of
the straight ladder both decoded correctly.

These are single captures with known START, a continuously enabled
clock and digital pad readback. Physical feedback delay and clock
accuracy remain unmeasured. [E0107](../E0107-interleaved-arrival/README.md)
reduces the required pulse duration by changing the program.
