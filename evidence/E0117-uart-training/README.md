# E0117. Two protocols force seven operations

20 December 2026 · [G45](../../docs/specs/uart-training.md) ·
[D119](../../docs/decisions/0119-price-two-workloads.md) ·
[Machine record](result.json) · [Run it](../../experiments/uart_training/README.md)

**One 128-word engine able to run both specified programs has a
unique smallest subset of the nine v1 families.** It needs SET,
WAIT, WAIT_PIN, LOOP, DRIVE, SAMPLE and HALT. The programs are loaded
separately. They share neither memory contents nor execution time.
The result prices instruction classes. Silicon area depends on how
they are implemented.

## Why the combination matters

Transmit N training frames of 0x55, then ordinary TX0 and TX1 bytes
chosen independently after compilation. Use one high idle cell and
no gaps. All cells have 434 active steps. All synchronized inputs
are zero. The only observable output allowed is push-pull UIO0.
Require correct fetch, no pausing, a precise HALT and no host or
external feedback. Ignore RX. In particular this problem does not
require the simultaneous dummy commit tested in [E0116](../E0116-seven-serial/README.md).

The second program faces [E0103](../E0103-spi-deadline/README.md)'s
SPI workload. The first 29 samples of each MOSI bit can be arbitrary,
each half has 15 or 16 clocks, and the deadline is 22 stationary
samples. Its 128-word construction uses exactly SET, HALT, WAIT_PIN,
DRIVE and SAMPLE. The [late-input exclusion](../E0100-spi-aperture/README.md)
already requires all five for the looser deadline.

| Workload | Feasible masks of 512 | Inclusion-minimal sets |
|---|---:|---|
| Sixteen training frames | 26 | SET, WAIT, LOOP, HALT plus either SHIFT_STEP, SHIFT_BURST or both DRIVE and SAMPLE |
| Last-tick SPI | 16 | SET, WAIT_PIN, DRIVE, SAMPLE, HALT |
| Both | 4 | SET, WAIT, WAIT_PIN, LOOP, DRIVE, SAMPLE, HALT |

The joint masks are 415, 447, 479 and 511 in the
[recorded order](result.json). The two optional operations are
SHIFT_STEP and SHIFT_BURST. Extra permitted operations need never
be issued, so the positive examples prove the upward closures.
On UART, a bit other than the two endpoints must affect the output.
For example TX0 = 0 and 2 with TX1 = 0 agree at all four endpoints.
Without step or burst a DRIVE alone cannot expose an interior bit.
A matching SAMPLE must complete before the next DRIVE can advance.
Sticky HALT requires its own word. The remaining exclusions follow
from the time and address argument below.

## Six frames are the first that force WAIT and LOOP

Suppose one of these two families is unavailable. For each fixed
cell charge one SET and one distinct timing address. Add two live
launches and HALT. With N training frames that is

```text
fixed cells = 1 idle + 10N training + 4 framing cells
addresses   ≥ 2(10N + 5) + 2 + 1 = 20N + 13
```

| Training frames | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 16 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Required addresses under the omission | 13 | 33 | 53 | 73 | 93 | 113 | 133 | 333 |
| Executable without either family | 13 | 33 | 53 | 73 | 93 | 113 | exceeds 128 | exceeds 128 |
| With both, split phases | | | | | | | 22 | 22 |

The 133 and 333 entries are contradictions under a 128-word
hypothesis. No oversized ROM was run as v1 firmware. The
[finite count](../../experiments/uart_training/limit.py) also
keeps a weaker 20N + 9 check. Even pricing only the timing before
live data and only one launch gives 129 at six.

### Control and observation lemmas

1. **There is one instruction timeline.** Equal inputs and a fixed
   program give the same PC, loop, shift controls, pin indices and
   delays for all payloads. The [two-engine induction](../../experiments/spi_aperture/strict.sv)
   with TWIN in [E0113](../E0113-spi-ceiling/result.json) allows
   different payloads. With correct fetch, control equality gives
   the same next word. Compare all-zero and all-one payload pairs.
   [Local induction](../../experiments/uart_training/effects.sv)
   checks the shifted outgoing bits, matched TX target, value and
   enable at each successful serial emission. Open drain releases
   a one and drives a zero. Push-pull changes the driven value.
   This difference would be observable even on another pin.
   Consequently no serial emission can occur in a fixed cell.
   A delayed SAMPLE can still occur there if a preceding DRIVE
   prepared it. It cannot change the fixed output.
2. **Every fixed cell starts with SET.** The first cell must acquire
   output ownership. Every neighboring pair in the required sequence
   differs as a function of the payloads. Adjacent constants alternate.
   A transition into a constant therefore needs a write independent
   of payload. Only SET remains. A waiting instruction cannot continue
   across that edge. The first data cell of each live byte must start
   with a variable emission. A pending burst cannot straddle a SET.
3. **Repeated issue addresses belong to one loop invocation.**
   Consider RUN issues, excluding waiting ticks and sticky states.
   Two visits to the same PC outside an active loop imply the same
   future nonfaulting control by [E0113's schedule lemma](../../experiments/spi_ceiling/schedule.sv).
   Input tests always see zero. A repeated ordinary visit would
   cycle forever or fault, contradicting finite successful HALT.
   Two different active bodies cannot visit a common PC. The earlier
   body would first cross the later header, an illegal nested loop.
   A taken timeout jump exits the body. A skip on failure in the body
   faults. A shared active and ordinary visit is also impossible.
   Follow the last active visit and the ordinary visit from the
   shared word. Both traverse the same suffix, since any invalid
   shift would fault and test outcomes are fixed. A timeout jump sends
   both to the same ordinary target, or both fall through at the body
   end to the same ordinary PC. HALT in an active body faults. Each
   case contradicts the preceding conditions. The header itself
   cannot be invoked twice.
4. **A repeated body is short in a fixed region.** A mismatch would
   have left or faulted on the first iteration. Every WAIT_PIN in a
   repeated body therefore hits immediately. If loops exist then WAIT
   is absent under the hypothesis. The body has at most 31 words.
   Between successive emissions it can spend extra time in a burst
   or a prepared SAMPLE. Neither a burst nor its tail can enter a
   fixed cell through a SET. In a run of fixed cells at most one
   prepared SAMPLE can delay that run. Another needs a new DRIVE.

### Charging distinct addresses

**SETs.** A repeating loop with no serial emission cannot contain a
SAMPLE, which needs another preparation to repeat. Its body executes
in at most 31 steps. Two opposed assignments to the owned pin within
one rotation violate the spacing of transitions. Repeating one
constant assignment only changes the pin on its first use. Such a
loop can account for at most one required fixed boundary.

A loop with an emission each rotation cannot bridge the full idle,
training or first start on its way to the first data bit. No SAMPLE
has been prepared. It cannot bridge the two payloads either. The first
stop and the second start together contain 868 steps with a mandatory
SET between them. At most one of those cells can use a prepared
SAMPLE. A whole 434-step cell without an emission or timer cannot
fit between successive emissions of a 31-word body. This separates
the first launches of the two bytes and rules out sharing their
two stop SETs. The second start has the opposite value to either stop.
All fixed SETs and both first launches thus use distinct addresses.

**Time.** In a fixed cell beginning at t take the 402 steps from
t + 32 through t + 433. If any is waiting, charge the timer's word.
A timer cannot straddle a required boundary. WAIT without LOOP has
only one issue. A waiting WAIT_PIN on constant input exits or faults
on its first timeout in a body. In the remaining case all 402 steps
are RUN issues. Since 402 exceeds capacity, two have the same PC.
Charge their active LOOP header. The segment between those visits
spans a complete rotation without an emission. It therefore cannot
contain a SAMPLE either. This is a short repeating loop as above,
unable to cross a later required change after two such visits.
The charged header cannot pay for two windows.

There is one potential double count. A timed SAMPLE could pay for
a cell between the two bytes and also the final stop. There are
three choices in the first gap, no SAMPLE, one in the stop or one
in the start. There are two in the final stop. If both are used,
also allow a shared address. This yields eight cases in the count.
To reuse the same SAMPLE the body must contain a DRIVE that prepares
it again. Charge its header for the second use. This emitting header
cannot be among the headers charged by a whole rotation inside a fixed
window. The count is unchanged. This proof combines structural
reasoning with checked local lemmas. The Python arithmetic alone
does not search all possible ROMs.

## Executable witnesses and attempts to disprove them

The six short programs spend two words on each fixed cell. SET
drives the boundary. WAIT_PIN tests a tied-low input for high, times
out after 432 and jumps to the next word. Two bursts source the live
bytes. The slot survives each completed shift and jump. For longer
runs a counted loop repeats the two training levels 5N times.
The header costs a tick so the preceding delay is shortened by one.
Live bytes then use either a burst, eight steps or eight paired
DRIVE and delayed SAMPLE instructions.

| Run | Words | HALT edge after load | Public clocks including load and terminal observations |
|---|---:|---:|---:|
| Sixteen, burst | 18 | 78,555 | 78,718 |
| Sixteen, step | 22 | 78,555 | 78,750 |
| Sixteen, split | 22 | 78,555 | 78,750 |
| Six, split | 22 | 35,155 | 35,350 |
| Five, pin timer | 113 | 30,815 | 31,762 |
| Zero through four, pin timer | 13–93 | 9,115–26,475 | 91,232 |
| Deliberate errors | | | 80,331 |
| G31 SPI replay | 128 | | 244,798 |

The [ten ROM inductions](../../experiments/uart_training/cells.sv)
check all 65,536 pairs per ROM on the engine with correct fetch.
A separate timer advances independently of the device. It checks
every bit, enable, HALT and sticky terminal tick. The
[decoder induction](../../experiments/uart_training/projection.sv)
compares E0072 to v1 with step and burst replaced by invalid encodings.
It checks prefetch, control, pin and data behavior including reset
and pause. The G31 trace is byte-identical to its earlier record.
Its positive timing and exclusion proofs are reused.

Icarus RTL, Verilator RTL and production functional gates each
matched **719,691 public edges**. The repaired E0096 seven-triple
gates ran both split programs and the SPI program for **358,898
edges**. The full public trials used A5 and 3C as the live UART
payloads. The all-pairs result comes from induction.

* The first run of the local [induction](initial-induction.log.gz)
  passed its base and ended UNKNOWN. Its [observer](initial-induction.sv.gz)
  and [setup](initial-induction.sby.gz) lacked the active TX/RX
  distinction and burst countdown bound. The final observer proves
  both as invariants. No reachable failure was waived.
* A [BTOR cover run](unscored-covers.log.gz) said PASS but named
  only two of the four required statements. The [setup](unscored-covers.sby.gz)
  was rejected. SMTBMC identified all four at steps 3, 3, 4 and 19.
  The final total is 12 proofs, two cover jobs with nine statements,
  and three expected failing controls. Ignoring raw bit 21, forbidding
  open-drain release and forbidding a loop repeat fail at steps 2,
  3 and 4 respectively.
* Zero-based run offsets 433 and 74,648 expose an early training
  transition and repeating TX0 instead of TX1. Holding pin 7 high
  in the short image moves its first falling edge to offset 3,
  including the two input stages. The pin timer needs the fixed input.

A different alphabet, a larger store, data-dependent execution,
extra output permissions, a timed input or a per-payload program
can change the bounds. No baud drift, electrical loading, pad
timing, concurrency or silicon measurement follows.
