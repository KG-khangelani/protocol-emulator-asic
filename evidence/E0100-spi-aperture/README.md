# E0100. The third uncertain MOSI tick costs one operation class

20 December 2026 · [G27 contract](../../docs/specs/spi-aperture.md) ·
[Measured record](result.json) · [Reproduction](../../experiments/spi_aperture/README.md)

**Four v1 operation classes suffice through K = 2. Five are necessary
and sufficient from K = 3 through K = 29.** At K = 29 the shortest
bit has just one reliable input tick. Keeping a separate deadline of
20 stationary samples for MISO release reduces the maximum K to 28.
[E0103](../E0103-spi-deadline/README.md) subsequently closes the release
deadline at K = 29.

K counts raw ticks from the start of **each** low half. MOSI can take
any values on ticks 0 through K−1 and must then carry the requested bit
until the next low half. Each of the 16 half-periods independently lasts
15 or 16 ticks. The responder must produce the exact
[G24](../../docs/specs/four-operations.md) MISO waveform, status and
received byte. One fixed program serves every request and reply. TX0
holds the reply and TX1 may be any fixed function of it. Neither changes
during execution. Inputs above pin 2 are zero, with no output feedback
or host intervention. Require DONE and HALT before trusting RX. A frame
interrupted near its last sample can already have written the register.

## Which subsets work

The counts cover all 512 subsets of the nine v1 classes. Every row
requires release after four consecutive high CS samples regardless of
SCK, and HALT by 93 stationary selected samples. These counts allow the
33-sample stationary release bound of the last construction.

| K | Fewest classes | Working subsets | Minimal additions to SET, WAIT_PIN and HALT |
|---|---:|---:|---|
| 0–2 | 4 | 40 | SHIFT_STEP alone, or DRIVE and SAMPLE together |
| 3–29 | 5 | 16 | DRIVE and SAMPLE together |
| 30 or more | — | 0 | No observation can recover every request |

At K = 30 choose all halves 15 ticks long. Requests `00` and `FF`
can both present zeros throughout the entire frame. The same inputs
cannot require different final RX bytes from a deterministic execution.
For K = 3–29 there is one five-class subset, four of size six, six of
size seven, four of size eight and one of size nine. Each includes the
five required classes. A binary that tolerates a given K also serves
every smaller K. The optimization counts classes. Code size and
physical area remain separate questions.

## Finite deduction for K = 3

Every larger K still permits the held-data inputs used in
[E0099](../E0099-subset-frontier/result.json). Its necessary conditions
therefore apply. SET, WAIT_PIN and HALT are required, with either
SHIFT_STEP or the complete DRIVE and SAMPLE pair. To rule out the
remaining designs without that pair, the
[search](../../experiments/spi_aperture/search.py) uses just two requests,
`AB` and `AD`, and replies `AA` and `55`. Use 16 ticks per half and
force the first three raw MOSI ticks of each bit low. All numbers for
bytes in this argument are hexadecimal.

**No burst can issue on these successful executions.** Here tick 0 is
the first enabled public tick. Selection starts at 5, MISO is driven on
9–264, DONE rises at 280 and HALT occurs at 281. Even the fastest valid
burst fixes output enables and costs the next 15 issue slots. The
[G26 schedule check](../../experiments/subset_frontier/census.py) and
the 252 shared interruption prefixes rechecked for each request give
the following conflicts.

| Burst issue tick | Required event it would prevent |
|---|---|
| 0–8 | MISO enable at 9 |
| 9–249 | Timely release if CS rises on the next tick |
| 250–264 | Release at 265 |
| 265 | DONE at 280, even if the engine leaves WAIT on that tick |
| 266–281 | HALT at 281 |

The last waiting step cannot change the output value when returning to
RUN. This covers tick 265 without borrowing a request-specific property
of the earlier DONE proof.

**Consider the last RX write.** Earlier partial transfers may be
discarded. Without a burst or both split operations, a successful write
requires a group of eight SHIFT_STEP instructions with fixed pins and
order. There can be arbitrary gaps between them. For a fixed request,
the two replies have identical control and RX histories. Their MISO
values must become distinct at tick 9 and change in opposite directions
at 41, 73, 105, 137, 169, 201 and 233. Each such tick from the first
through the eighth STEP must itself be a STEP transmitting on pin 3.
SET and auxiliary constants cannot supply that change.

The search admits any eight increasing sample times through HALT,
every RX pin and both bit orders. It even allows either transmitted bit
outside the driven interval. For each pin and order it retains distinct
sample counts, outgoing bit prefixes and whether a mandatory change has
been crossed. A group transmitting on another pin could survive only
by avoiding every change. None does.

| Requested RX byte | Possible outgoing slot contents for reply AA | Surviving RX pins |
|---|---|---|
| AB | 33, 67, 98, CC | SCK only |
| AD | 31, 63, 9C, CE | SCK only |

The search deliberately admits schedules no actual program may realize.
For example, sampling SCK at ticks 23, 24, 41, 55, 73, 87, 105 and 119
in LSB-first order gives `AB` with slot `33`. The record retains a
rechecked example for every entry. **Neither row admits TX0 = AA and
the rows do not intersect.** A single TX1 value for that reply cannot
serve both requests, even if the program chooses different schedules.

An independent count in `transitions()` recovers both sets. Either
orientation of each requested byte has four runs of ones separated by
three isolated zeros. CS has at most two runs of ones, and unused inputs
have none. SCK and MOSI each have at most one run of ones per 32-tick
response cell and are zero at every mandatory change. Each gap between
the four sampled runs must cross a change and consume a zero sample.
All three zeros are thereby fixed. Toggling the outgoing bit at those
zeros, with either starting level and order, gives the table. Reducing
the prefix to two ticks admits `AA`. Removing mandatory changes also
admits a group on another transmit pin.

## Finite deduction for the 20-sample deadline

The [local checker](../../experiments/spi_aperture/strict_bound.py)
uses a different time origin. Step t observes raw tick t, so its output
is visible at public tick t+2. A WAIT_PIN step leaves outputs unchanged.
An input-dependent change therefore needs an observation **before**
the step that drives or releases.

Number reply bits 0 through 7, MSB first. A fresh transfer can expose
only an end bit of TX0 or TX1. Across all 256 replies, the six interior
bit functions are distinct and nonconstant. Each end of TX1 can equal
at most one of them. The 49 ordered endpoint classes leave at least four
interior bits unavailable on a fresh start. Choose one such bit j.

Start the clock at bit j−1. A has halves 15+15 and B has 15+16.
The following low halves are 16 and 15, so the clocks differ only on
tick 30. Use zero MOSI. The following duties are forced.

| Step | A | B | Reason |
|---:|---|---|---|
| 29 | MOSI | MOSI | Only this tick can reveal a changed bit j−1 on A. B shares the prefix. |
| 30 | SCK | SCK | The next reply bit must start one tick earlier on A. |
| 31 | CS | CS | A rise at 29 requires release by 32. The two earlier steps are occupied. |
| 32 | Drive bit j | SCK | A high stall from 15 differs from B on 31–33 before release is due at 34. |
| 33 | — | Drive bit j | B has the longer high half. |

On B, 31 and 33 are occupied, leaving only 32 to detect the stall.
The SCK test at 30 is fresh because 29 observed MOSI. One path matches
and the other misses. Fault loses a legal frame. Waiting misses CS.
A timeout jump clears the transfer and leaves no free step to preload
bit j. A skip requires an inactive loop and sends the two paths to p+1
and p+2, both CS tests. If p+1 matches CS high, a deselection reaches
another CS test at 32 and releases too late. If it matches CS low, the
selected path reaches that same test at 32 and misses its required duty.

The checker rejects all 16 local alternatives at each of six positions.
Relaxing K to 28, the deadline to 21, or allowing an extra fresh source
leaves respectively 176, 3 and 4 local alternatives at the tested
position. Those counts only identify where this argument stops.

## Induction and reachability

The [harness generator](../../experiments/spi_aperture/proof.py) checks
the [production engine](../../src/m1_engine.v) with a reset, continuous
enable, correct fetch and no loader service. The symbolic stream supplies
the requested bit only at the specified sample and leaves MOSI free at
all other ticks. It covers arbitrary independent widths, requests,
fixed replies and repeated legal interruptions followed by a fresh
selection. A separate arbitrary-pin observer checks recovery.

| Program | Words | Sample within half, counting from 0 | Guaranteed K | Stationary release bound |
|---|---:|---|---:|---:|
| `step` | 114 | Low + 2 | 2 | 20, [E0097](../E0097-four-opcode-controller/result.json) |
| `split` | 122 | High + 2 | 17 | 20, [E0099](../E0099-subset-frontier/result.json) |
| `guarded` | 123 | High + 13 | 28 | 20 |
| `last` | 115 | High + 14 | 29 | 33 |

All four stream inductions passed at configured depth 10. The new
recovery inductions used depths 25 and 38. The
[synchronizer](../../experiments/spi_aperture/sync.sv),
[receive and wait rules](../../experiments/spi_aperture/path.sv) and
[paired executions and transitions](../../experiments/spi_aperture/strict.sv)
establish the local RTL facts used above. The finite deductions combine
those facts with the fixture and schedule checks. No solver enumerated
all programs or proved the loader and SRAM as part of these inductions.

Separate bounded covers reached all three stream targets at steps
21, 249 and 281 for each image. Recovery covers reached 8 and 22 for
`guarded` and 8 and 35 for `last`. Allowing unrelated pins in the first
paired run failed at step 2. Removing the decision or sample agreement
conditions failed at 2 or 3. Incorrect jump and endpoint rules failed
at 4 and 3. These are deliberate counterexamples.

## Public tests and failed candidates

The [five programs](../../experiments/spi_aperture/programs.py) each
ran [124 prefix inversions](../../experiments/spi_aperture/workloads.py)
across the four width pairs. In every trial the returned byte was
correct if inversion ended before the sample and complemented if it
included the sample. On the two three-tick witnesses `step` returned
`00` for both requests with either reply. The split programs returned
the requested bytes.

The 331-probe comparison ran on `guarded`, `last` and a 123-word
`unsafe` control. Each delivered the two fixed widths 15 and 16, stalled
on the other 60 fixed widths and the uneven probe, and passed 252 parked
aborts with retry and 16 stalls. Worst public abort was six ticks.
Worst stall counts were 23, 24 and 22 respectively.

That suite missed a failure. When CS rose one tick before SCK fell,
`unsafe` took **eight** public ticks to release. `guarded` took four and
`last` six. A one-tick final high also exposed a timeout of 79 that let
`stationary + wait_left` reach 98 during development. The final `last`
uses 70. The retained short-final-high probe halted at public count 93
on `last` and 102 on `unsafe`. A separate one-tick first high required
35 public ticks for `last` to release, including the two input stages.

Icarus and Verilator on [RTL](../../src/project.v) and Icarus on the
submitted functional netlist from run `43348171110` each matched
**647,880 public edges**, including the failing
controls. The record binds all twenty production inputs, program hashes,
tool versions and vector digests. These digital checks establish no pad
turnoff time, electrical tolerance, physical frequency or general SPI
compatibility for data arriving after the rising edge.
