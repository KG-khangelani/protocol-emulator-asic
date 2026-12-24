# E0103. The minimum stationary release deadline is 22 samples

20 December 2026 · [G31 contract](../../docs/specs/spi-deadline.md) ·
[Measured record](result.json) · [Reproduction](../../experiments/spi_deadline/README.md)

**At K = 29, 21 stationary samples are impossible and 22 suffice.**
The 128-word program also releases after four high CS samples and halts
by 36 stationary selected samples, for arbitrary synchronized inputs.
The two synchronizer clocks give public bounds of 24, 6 and 38 clocks
respectively. The minimum claim concerns the stationary release deadline
alone.

[E0100](../E0100-spi-aperture/README.md) established the five-class
minimum and excluded a deadline of 20. Its 115-word K = 29 program had
a stationary release bound of 33. This experiment uses the same frozen
v1 design and requires the same successful MISO, RX, DONE and HALT
behavior. Every low and high half can independently last 15 or 16 ticks.
MOSI is unconstrained for the first 29 ticks of **each** bit. The
stationary counter counts consecutive selected samples of the same
SCK level, starting with one on the first sample. CS high resets it.

## Finite exclusion of 21

The [checker](../../experiments/spi_deadline/exclude.py) builds full
waveforms, computes which input bits differ before incompatible outputs
are due, then checks the possible WAIT_PIN branches. This argument allows
all nine v1 classes. It requires a fixed, correctly fetched program,
all 256 replies in TX0, any fixed TX1 function of the reply, zero unused
inputs, no pad feedback and no host service.

**Choose two adjacent reply bits.** Number bits 0–7 from the MSB. A
fresh MISO transfer can start with either end of TX0 or TX1. Each end
of TX1 can reproduce at most one of the six independent interior bit
functions across all replies. At least four interior bits therefore
remain unavailable on a fresh start. Some two are adjacent. The checker
examines all 49 ordered endpoint classes and each possible position
j = 1 through 5 of such a pair j, j+1.

While bit j is required, a timeout jump would erase the active shift.
The first subsequent transfer on pin 3 would have to emit j if it
started early, or j+1 if it started at the required change. Neither is
available. Work on other pins cannot prepare that transfer. A constant
write cannot produce the reply function, preserving j cannot switch to
j+1, and releasing an open-drain output violates the enable waveform.
Control is independent of the reply for the chosen inputs. The same
instruction must therefore work for every reply.

### Put the clock origin at the first low tick of bit j

Step t observes raw tick t and updates outputs at public tick t+2.
A WAIT_PIN step cannot change them. MISO must change four public ticks
after the next falling edge, hence two steps after that edge in this
numbering. The preceding bit lasts 15+15 ticks. Start with zero MOSI
and use reply `AA` to make every adjacent change visible.

| Trace | Low + high ticks | Following low | First step driving j+1 |
|---|---|---:|---:|
| A | 15 + 15 | 16 | 32 |
| B | 15 + 16 | 15 | 33 |
| C | 16 + 16 | 15 | 34 |
| D | 16 + 15 | 16 | 33 |

### The late clock test forces an earlier one

1. A must observe MOSI at 29. Flipping its requested bit can change
   only that tick. B has the same history through 29. A and B differ
   only on SCK at 30, so both must test SCK then. A CS rise at 29
   requires release by 32, which forces a CS test at 31 on both.
2. Compare B with SCK stuck high from 14. Its 21st high is at 34.
   Before release the only differing SCK samples are 14, 31, 32 and
   33. CS occupies 31 and the reply change occupies 33. Without a test
   at 14, B must test SCK at 32 while A must transmit at 32.
3. This last combination is impossible. At 30 one path matches and one
   misses. Fault, further waiting and a jump respectively lose the
   frame, the CS test and the transfer. A skip is possible only outside
   a loop. Both p+1 and p+2 after the test at address p must test CS.
   If p+1 matches high, a deselection reaches a second CS test at 32
   and misses release. If it matches low, a selected path reaches that
   test at 32 and misses its transmit or SCK duty.

All 16 choices at this fresh test fail under the supposition that B
needs SCK at 32. **B must therefore test SCK at 14.** B and C differ
on SCK only at 15 and 31 before their outputs must differ at 33. Step
31 is already CS on B. Step 15 must test SCK. D shares the history
through 14, so both tests also occur on D. A CS rise at 14 now forces
a CS test at 16 on B and D to release by 17.

### A hidden low stall forces D to test SCK at 17

The preceding bit can change its MOSI value only at −1. Delaying its
fall by one tick and shortening D's low half to 15 gives trace P.
Only SCK at 0 differs, and the required drive of j moves from step 2
to 3. Hence D tests SCK at 0. A CS rise at −2 requires release by 1.
With −1 and 0 occupied, D must test CS at −2.

Now hold SCK low from −2. The 21st low is at 18. Before then SCK differs
from D only at −2, −1, 16 and 17. The first three belong to CS, MOSI
and CS respectively. Only **17** remains.

### Two executions reach the same state one tick apart

The SCK test at 15 may be new or already waiting. In either case the
same branch argument applies. One path must skip to p+2 and the other
advance to p+1. Both addresses test CS at 16. The p+1 instruction must
match low, or a CS rise at 14 misses release by 17. D cannot take p+1
because it needs SCK at 17. Thus D skips and B advances twice. Of 32
local cases, one issued and one pending case reach this same outcome.

| B step | D step | Common obligation |
|---:|---:|---|
| 17 | 16 | Begin at p+2 with identical persistent engine state |
| 17–30 | 16–29 | Identical presented inputs, including B's SCK test at 30 |
| 31 | 30 | SCK now differs, but the shared instruction tests CS |

The skip and the two successful tests preserve GPIO, the receive and
transmit registers, shift phase, saved wait fields and inactive loop
state. Both return to RUN with no pending wait or timed shift, issue
no RX write and prefetch p+2. Equality of the **presented** inputs
suffices until the common CS test. The earlier synchronizer stage need
not agree.

D's only reliable MOSI ticks are 29 and 30. They are occupied by SCK
and CS. Flipping D's requested bit changes just these two raw ticks,
so the engine cannot distinguish two required RX results. This
contradiction holds at every candidate j. The
[record](result.json) stores all pin contrasts and the aligned intervals.
K = 28 gives D another data tick. A deadline of 22 admits additional
clock observations at 34 and 18 in the two stall comparisons. A third
independent TX endpoint can eliminate all adjacent unavailable pairs
in 24 endpoint classes. Each change breaks a premise of this deduction.

## Construction and induction

The [program](../../experiments/spi_deadline/firmware.py) uses SET,
WAIT_PIN, DRIVE, SAMPLE and HALT. A CS poll skips a release instruction
when selection persists. On deselection that instruction executes
immediately. This places the extra SCK checks inside the available
intervals. Interior bits check the low level at low ages 3 and 13,
check high at high age 12 and sample MOSI at high age 14. The first low
and last high have separate schedules. The image uses all 128 words
and takes 1,066 public loading edges.

The [new local induction](../../experiments/spi_deadline/rules.sv)
checks skip and jump effects, persistent state and the first source of
a driven MISO value. It builds on E0100's
[paired-engine and transition facts](../../experiments/spi_aperture/strict.sv),
including unconditional GPIO preservation on a pin test. The connection
from these facts to the finite time and branch argument above is a
deduction, separate from the solver runs.

The [program harnesses](../../experiments/spi_deadline/proof.py) use
the [v1 engine](../../src/m1_engine.v) with one reset, continuous enable
and correct ROM fetch.
Bitwuzla induction passed with configured depths 7 for local rules, 12
for the stream and 28 for arbitrary-pin safety. The stream allows every
reply, independent width choices and repeated legal interruptions with
four parked and four idle clocks before retry. Only the chosen sample
of each bit has constrained MOSI. Require DONE and HALT before trusting
RX because a cut can occur after an RX write. The safety check permits
arbitrary pin histories, including early edges and unparked deselection.

An initial stream induction returned UNKNOWN with an overly early
requirement to be idle at abort age 6. The final proof establishes
release by four high CS samples and readiness before the eighth tick
at age 7. A spurious state combining an active input wait and a timed
shift also required an explicit exclusion. That exclusion is proved as
an invariant. Neither exploratory result counts as a pass.

## Coverage and falsification

Bounded BTORMC covers reached abort recovery, a cut at the trailer
and completion after interruption at steps 21, 249 and 281. Safety
covers reached steps 8 and 24. Four local cases reached 4, 4, 5 and 5.
Incorrect skip and payload-source rules each failed at step 3.
Tightening only the release threshold to 21 on the final binary
failed at step 30. That counterexample concerns this binary. The
finite argument excludes the others.

The [public tests](../../experiments/spi_deadline/workloads.py) count
from the first raw tick, including both synchronizer clocks.

- The 331-probe comparison delivered fixed widths 15 and 16 and stalled
  on the other 60 fixed widths and the uneven case. All 252 abort and
  retry cases and all 16 selected stalls passed. Worst counts were
  six to release on abort and 37 to HALT on a stall.
- All 75 traces from the exclusion fixtures ran at the pins. The early
  high stall released at 24 and halted at 25. The early low stall
  released at 23 and halted at 24. The high case attains the proven
  release bound. A single run survived 244 successive interruptions,
  then received `EF` with reply `59`.
- The 124 prefix inversions gave reliable limits of 29 ticks after a
  15-tick low and 30 after a 16-tick low. The latter is specific to the
  longer low. A 30-tick bit still permits indistinguishable requests.
- Removing the early low check on bit 1 changed release and HALT on an
  early high from 14 and 15 to 34 and 35. The initial final-deselect
  timeout of 70 halted at 94 on a missing last fall. Reducing it to 13
  gave 37 with the same release at 21. A timeout of 12 incorrectly
  reported STALL on a valid all-16 transfer.

Icarus and Verilator on RTL and Icarus on the submitted functional
netlist from run `43348171110` each matched 244,798 main and 7,574
control edges. The record
binds the physical inputs, netlist, program and vector hashes. The
engine inductions assume correct fetch. The public replays exercise
loading, SRAM and synchronization on specific inputs. No physical pad
delay, metastability margin or general SPI interoperability follows.
