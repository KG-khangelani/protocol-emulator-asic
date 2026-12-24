# E0097. Four v1 operation classes suffice for the held-data SPI target

20 December 2026 · [G24 contract](../../docs/specs/four-operations.md) ·
[Measured record](result.json) · [Reproduce](../../experiments/four_op/README.md)

**The minimum is four classes.** One 114-word program uses `SET`, `WAIT_PIN`,
`SHIFT_STEP` and `HALT` to exchange a byte in each direction. It leaves
14 words free. The contract assumes that the requester holds MOSI throughout
each bit. When the requester inverted the first eight ticks of every bit,
the program reported success and received `5A` for `A5`.

## What the minimum counts

The [v1 inventory](../../docs/specs/od128-isa-reference-v1.json) has nine
operation classes. Timeout skip and timeout jump both belong to `WAIT_PIN`.
One fixed binary must work for every reply and request. After reset,
public loading and readback, the requester supplies two disabled idle
clocks and five enabled idle clocks. Execution continues without host
service or pad feedback. SCK, MOSI and active-low CS use pins 0–2.
MISO uses pin 3, DONE and STALL use pins 4 and 5. The first enabled
instruction must enable both status pins together.

The [single-engine](../../experiments/four_op/necessity.sv) and
[paired-engine](../../experiments/four_op/pair.sv) checks established
four disjoint requirements by induction on the production engine.
The last column gives the first failing solver step of each control
when its alphabet restriction was removed.

| At least one required class | Consequence of removing the group | Control step |
|---|---|---:|
| HALT | The engine cannot enter HALT | 3 |
| WAIT_PIN | With common instructions and payloads, changing inputs cannot change control, next fetch address or driven outputs | 2 |
| SET, DRIVE | The first enabled step can enable at most one pin | 3 |
| SHIFT_STEP, SHIFT_BURST, SAMPLE | No receive write can occur | 9 |

The common fetch assumption follows for identical address histories
with a fixed, correctly fetched program. A legal abort and continuation
require different output enables, so input-independent control cannot
satisfy both. RX starts invalid and successful completion requires a
new byte. The [census](../../experiments/four_op/subset.py) checked all
512 subsets. These requirements exclude all 130 subsets of size zero
through three. Six quartets pass this first test. The working quartet
establishes the minimum. [E0099](../E0099-subset-frontier/README.md)
decides which subsets actually suffice.

## The timing trade

The [program](../../experiments/four_op/programs.py) unrolls all eight
bits. A timed wait for deselection doubles as a delay. If CS stays low,
timeout skips the cleanup branch while preserving the partial byte.
An abort can take a jump that clears the shift. Each Mode-0 half-period
lasts 15 or 16 ticks independently. The requester supplies 16 trailing
low clocks.

Count the first low tick of a bit as zero. `SHIFT_STEP` emits the reply
bit and consumes the MOSI value from raw tick 2. The two synchronizer
clocks place the public MISO update at tick 4. The later sample in the
[E0091 split-phase program](../E0091-resident-io/README.md) recovered
`A5` in the eight-tick inversion control.

The matched 331 probes used reply `A5` and initial request `69`. Only
widths 15 and 16 delivered among 62 fixed widths from 7 through 68.
The other 60 and the uneven schedule stalled. All 252 abort/reselect
probes and 16 selected stalls passed, with worst release of six external
clocks and worst stall HALT of 22. Missing final deselection took 88
clocks. One run survived 300 consecutive interruptions before a good
byte. Another exposed valid RX `69` after only 230 selected ticks,
before acceptance. **Require DONE and HALT before consuming RX.**

## Proof and replay boundaries

The fixed-ROM proofs assume correct fetch, reset, continuous enable
and already synchronized inputs. The 280-step bounded check used eight
assertions across all 65,536 byte pairs times 65,536 half-period schedules.
[Stream induction](../../experiments/four_op/stream.sv) checked repeated
legal interrupted prefixes and completion on a fresh uninterrupted frame.
The [arbitrary-input observer](../../experiments/resident_io/properties.sv)
required release after four high CS samples or 20 stationary selected
SCK samples, and HALT by 93 stationary samples. These counts exclude the
two synchronizer clocks. Stream covers reached solver steps 15, 243 and
275. Recovery covers reached steps 8 and 22.

Public simulation included the loader, memory and synchronizers. The
common vectors covered 218,574 SPI, 81,412 event and 56,380 UART edges.
The [pin bench](../../experiments/resident_io/pins.sv) compared status,
output values and enables with the expected values on each vector.

| Implementation | Additional vectors | Total vector edges |
|---|---|---:|
| Production RTL on Icarus | 581 split-phase control | 356,947 |
| Submitted functional gates | 581 split-phase control | 356,947 |
| Production RTL on Verilator | 581 split-phase control and 952 sweep setup | 357,899 |
| Isolated four-class RTL on Icarus | 144 edges across six rejection probes | 356,510 |

Verilator additionally swept all byte pairs at fixed width 16 and
all width schedules with one byte pair per schedule. These two sweeps
are separate from the symbolic product. The isolated decoder passed
an inductive comparison with production interpreting excluded words
as invalid. Removing its bit-21 check let a reserved zero-period burst
alias a manual step. The control failed at solver step 2.

## Other loads on the same machine

The [workload checks](../../experiments/four_op/workloads.py) exercised
300 detector events and 300 feed decisions in separate 23- and 22-word
programs. The detector handled a 65,600-tick held input. Of the tested
13-, 14- and 15-tick separations, only 15 admitted the next event.

The 65-word UART transmitter sent four pairs of 8N1 frames, LSB first,
at 434 clocks per bit. It waits for a low on input pin 1, which the
fixture holds high so that each wait times out. Normal HALT was at tick
9,115, counting from zero. With a one-tick low pulse at tick 30, both
tested versions halted early at 8,715. The original rechecked the
recovered level and missed the error. The revised image asserted pin 4
at tick 33 and kept the marker through HALT. It flags the damaged
transmission without restoring the lost time.

These are digital results. The gate replay uses the qualified production
netlist without delay annotation. Physical cost, silicon timing, a global
minimum word count and compatibility with arbitrary SPI peers remain
outside this experiment.
