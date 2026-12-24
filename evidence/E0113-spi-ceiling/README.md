# E0113. Eighty-one independent widths per half on a held SPI reply

20 December 2026 · [G41 contract](../../docs/specs/spi-ceiling.md) ·
[Machine record](result.json) · [Replay](../../experiments/spi_ceiling/README.md) ·
[Decision D115](../../docs/decisions/0115-spi-ceiling.md)

**7 through 87 clocks inclusive is achievable with five instruction
classes and 121 words on the experimental preserving branch.** The
same binary covers all 81^16 schedules and all 65,536 byte pairs.
Under the stated output and failure contract no larger common
interval fits either 128-word machine. On this interval at least
five classes are necessary on the extension. Even all nine on v1
fall short. This leaves the largest v1 interval, minimum word
count and the more permissive sampling-only question open.

## A feasible byte and a near miss

Both images use SET, LOOP, WAIT_PIN, SHIFT_STEP and HALT on the E0072
engine. The ordinary timeout jump discards the shift, while the extra
WAIT_PIN mode preserves it and leaves the loop. On production 0x22
that mode is reserved. Budget SCK, MOSI, CS, MISO and two markers.
The image uses only the first of two existing payload bytes. One
public load, five idle clocks and continuous enable suffice.

| Measurement | `hold` | `loose` |
|---|---:|---:|
| Words | 121 | 105 |
| Independently varying widths on valid traffic | 7–87 | 7–88 |
| Control states / transitions | 1,466 / 5,864 | 1,482 / 5,928 |
| Distinct cut states with parked clock | 1,995 | 2,018 |
| Release on high CS, synchronized samples | 4 | 4 |
| Release on stationary low / high | 92 / 92 | 94 / 97 |
| HALT on stationary low / high | **93 / 93** | **95 / 98** |
| Public edge comparisons per backend | 199,806 | 199,837 |

A clean sweep over clock widths would select the shorter program.
It misses the 93-sample halt limit. For example, use the synchronized
input prefix `000001` after idle, then park at zero. It takes
95 stationary samples to halt. The prefix `004` followed by a parked
one needs 98. Digits give the input bus value, so 4 has CS high.
These prefixes need not be valid SPI. The safety clauses cover them.
The longer program tests both half levels before its counted polls.
Its worst cases take 93 samples at either level. The prefixes
`000000101` followed by low and `0000` followed by high both attain
that limit. Count two more on the public interface. At fixed width
6 it misses the sampling aperture and at 88 it reports a stall.

### The recurrence

Count age from zero on the sample seen by the engine. On each low,
send the outgoing bit and take MOSI at age d. Initially d = 1.
Confirm low at d+2. Test for a rising clock at d+5, d+7, …, d+85,
then once more at d+86. The last test has the opposite polarity
and sends a missed deadline to a select guard. Between tests,
check CS. A timely rise at l in [7,87] reaches the high routine
after its first observation r in {l,l+1}. For d in {1,2} the first
test is early enough and the last test late enough.

Confirm high at r+2. Test for a falling clock at r+5, r+7, …, r+87,
with CS guards between tests. For h in [7,87] the first observed
fall lies in {l+h,l+h+1}. The next shift or final release follows
one tick later. Thus d stays in {1,2} and the public change lands
at offset 3 or 4. Even at l = 7 this gives at least three public
ticks of setup. No high phase changes the displayed bit.
[Independent arithmetic](../../test/test_spi_ceiling.py) iterates
this recurrence for all eight bits without executing the program.

### What was checked

[The controller](../../experiments/spi_window/graph.py) tracks the
program address, pending wait, loop progress, number of transmitted
and received bits, displayed bit, marker and HALT. The [RTL relation](../../experiments/spi_window/shadow.sv)
checks the index of the displayed bit and every data action for
unconstrained pins and any fixed reply. Induction uses the actual
decoded program on the E0072 engine, correct fetch and no reset after
start. It binds each graph to the corresponding RTL. The cover run
alone guides the clock. It reaches receipt, normal HALT and stall.

[The peer checker](../../experiments/spi_window/peer.py) propagates
all distinct receiver states through each independent choice of width.
At each legal cut it parks the previous SCK for four deselected steps,
then idles four. The three resulting waiting states all take the same
next select transition as the cold run. The proof can therefore repeat
this cut arbitrarily often. Every successful run takes eight new
samples, even if an earlier attempt already wrote RX. Consume RX only
at DONE with HALT. For the stationary bound the checker starts from
every reachable graph state and closes under each fixed level. For
CS it permits arbitrary SCK on every step.

The large schedule count comes from this argument. The public bench
executes a finite sample with loading and readback. Both images repeat
the 331 historical cases, mixed clocks and bytes, boundary sweeps, late
interruptions with a different byte on retry, and both worst stationary
histories. Icarus RTL, Verilator RTL and the [E0096 functional gates](../E0096-repaired-routes/README.md)
each check **399,643 edges** on the extended core, 378 cases per image including
the public load. The unchanged v1 engine participates in the
lower-bound proofs only. Seven induction and four cover jobs passed.
Four intentionally false checks failed at their required steps.

## Why more than 81 choices do not fit

The following is a pen-and-paper argument supported by RTL induction
and [finite arithmetic](../../experiments/spi_ceiling/limit.py).
It does not exhaustively enumerate program memories. Permit all nine
families, including timed instructions, spare payload data and countdown
loops. Use a single image, arbitrary replies in TX0, any fixed TX1
function of the reply, MOSI zero, no pad feedback, no host service and
unused inputs zero. Number bits 0 through 7 in wire order. Require a
driven correct bit from synchronized low age 2 through the final high
step and continuous MISO enable between bits. A cut cannot enter HALT
or signal DONE. The four-high-CS bound applies even as SCK changes.

### Local rules

- Only WAIT_PIN makes a control decision from an input. Each step
  tests at most one pin and cannot drive, release or halt on that
  step. A pending decision keeps testing the same pin. Serial input
  can change received data but cannot change control or output.
- Fresh RUN states at the same address outside a loop have identical
  future control on identical pins and fetches **while both paths
  remain nonfaulting**. Shift history may differ. A fault would already
  violate the contract. HALT is sticky and preserves direction.
- LOOP bodies have at most 31 words and cannot nest. A hit advances
  through the body or repeats it. On a constant mismatching pin the
  test must remain pending or time out. A skip inside a loop faults.
  A jumping timeout leaves the loop at the encoded address, including
  on the preserving variant.

[The observation proof](../../experiments/spi_aperture/strict.sv)
and [two-history sequencer](../../experiments/spi_ceiling/schedule.sv)
check these rules on both decoders. They cover different shift counts
at equal RUN addresses and a case where the next fault differs.
Removing the nonfaulting proviso produces counterexamples at step 4
on both. During development induction admitted an unreachable stale
pending flag with nonzero period. The final proof **asserts** the
pending-state invariant. It adds no pin or instruction assumption.

### First restrict the two endpoints

Let [L,W] be the common integer interval. Only a competitor with at
least 82 choices matters. Use reply `AA` so every bit change is visible.

1. **L ≥ 7.** At an interior fall f, the earliest possible next rise
   requires the new value by engine age L−5 after f. Five or fewer
   clocks give no prior decision slot to distinguish f from a later
   fall that still needs the old bit. With six, compare a fall at f
   with one two clocks later. The only distinguishing decision before
   the new value is due at f+1 is SCK at f. Repeat for f, f+1 and
   f+2 among five consecutive possible falls. On the longest high
   all three decisions are compulsory. Raising CS at f now leaves
   no select decision before release is due at f+3.
2. **W ≤ 88.** Park a selected interior phase. Through age W−1 it
   still has to serve a legal maximum-width phase. At W that phase
   could change clock, or abort with just CS high and SCK parked.
   To halt on the stationary path, distinguish both cases. A legal
   continuation must keep serving and a cut must remain able to retry.
   Two distinct tests, release and HALT take four steps from W at
   the earliest. Thus HALT age is at least W+3. Now hide one earlier
   transition. In a long preceding high, any three consecutive steps
   well inside the driven interval must include a CS test to make
   release on a fourth high CS possible. Place the legal fall just
   after such a test, using three candidate steps starting at L.
   A fall one earlier followed by stationary low goes unseen on the
   CS step. With MOSI fixed, all later decisions are identical.
   That stationary history has already spent one step. Its deadline
   requires W+4 ≤ 92.

Only **[7,88]** remains. The hidden step also pins down HALT on the
chosen stopped low at **exactly age 91** as measured from the legal
fall. Choose the CS test at high age 39, 40 or 41, separately before
each interior low of bits 1–6. Use width 88 for that low.

### Why the loop counter is unavailable in the long low

Consider the nominal path through one such low. If two successive
steps q and q+1, 5 ≤ q ≤ 86, do not test SCK, compare a legal
rise at q+2 followed by an 88-tick high with a high beginning at q
and never falling. The latter hides two samples, hence cannot halt
before high age 88+3+2 = 93. The legal clock change and abort at
the end of this high are still distinct alternatives. This contradicts
the age-92 deadline. Thus each such pair contains SCK. Each triple
beginning at ages 2 through 84 contains CS. A third operation in
ages 6 through 85 would have SCK on both sides, leaving a triple
without CS. Only the two pin tests remain.

Apply the pair rule also on the preceding high. The step just before
the chosen fall was CS. The fall step must therefore test SCK.
Compare that fall with a fall three ticks later. After the SCK test
the new reply must be driven at age 1 or 2. A CS test must occupy
the other slot to handle a deselection beginning on the fall. This
excludes a loop header at ages 0 through 2.

Suppose a loop is still active on entry to age 40. Its header lies
before age 6. On the constant low, tests in its body must match on
issue to progress within that loop. A mismatch cannot later match.
A wait lasting three steps is impossible in the interior and a timeout
that leaves the loop cannot explain continued activity. Hence the 33
steps at ages 6 through 38 traverse every word of its at-most-31-word
body. There is no transmit in this body. The transmit at age 1 or 2
therefore precedes the loop. Its header has to be at 3, 4 or 5.

[Enumerating those placements](../../experiments/spi_ceiling/limit.py)
allows 24 prefixes, including extraneous alternatives. In each, the
first in-loop SCK test p is no later than 6 and the preceding two
steps are free of SCK. The same word is tested again at some p′
in [7,37], for every possible body length. Compare these histories.

- Start a permanent high at p−2. At p the word sees high instead
  of the usual low. From p the path must halt by offset 90.
- Start a permanent high at p′. This is also the start of a possible
  legal 88-step high. From p′ the earliest possible halt is offset 91.

In both cases the same fresh test mismatches. As the high persists,
it must expire after the same delay. A fault loses. A jump discards
the loop and reaches the same fresh address at the same offset.
The nonfaulting continuations have equal halt offsets, a contradiction.
There can be no loop active at 40 and no header through 85.

### Count 180 distinct addresses

Use the 15 disjoint triples covering 40 through 84. Each contains a
CS test flanked by SCK tests. Both the CS and the next SCK therefore
issue fresh words. They yield at least 30 fresh unlooped addresses
per low, counting through 85. A dynamic program on the last two
observations independently minimizes the number of pin changes and
also finds 30.

- Different ages cannot share a fresh address. Continuing with
  stationary low must halt exactly at age 91, hence the remaining
  time differs. This holds even if the two histories differ in bit
  number or received data.
- For equal ages on different bits i < j, finish both lows identically
  and run the same clock suffix through the end of bit 7 for the later
  history. At that fall the earlier one begins bit i+8−j, still within
  its byte. Hold low for 16 steps then deselect for eight. The later
  frame must complete and halt. The earlier one can be interrupted
  in a legal longer low and must remain available for retry. Their
  control cannot have agreed.

The six chosen bits need **6 × 30 = 180 addresses**. No wrapping or
reloading is available in a valid 128-word image. The argument only
uses necessary observations. At 94 stationary samples, or at width
87 with the original deadline, two hidden ticks would no longer give
this contradiction. The shorter failed image is an independent
control for the cost of the stationary guarantee.

## What the same argument prices at [7,87]

### LOOP is necessary

With 87 as the maximum, three consecutive missed clock tests hide
a transition long enough to require halt age 87+3+3 = 93. Each
triple from 6 through 84 in a legal 87-tick low must therefore
contain both CS and SCK. Compare the start of the triple against
a rise three clocks later and keep the following high at 87.
With 79 steps and runs of at most two equal operations there are at
least 39 changes, and hence 39 fresh issues at ages 7–84. The first
step at 6 is free. [The checker](../../experiments/spi_ceiling/limit.py)
also allows unrelated operations in this minimization.

Without LOOP, two such addresses on the same low cannot coincide.
A repeated control in identical stationary inputs would repeat forever
or fault before reaching the required HALT. Across distinct bits,
even at different ages, choose a rise **now** on both paths. Both
low widths are legal. Use the same completion and interruption suffix
as above. Four interior bits alone need **156 addresses**.

Four other disjoint groups are mandatory. Activating both marker pins
on the first step requires SET or DRIVE. The fresh RX write requires
SHIFT_STEP, SHIFT_BURST or SAMPLE. Pin decisions require WAIT_PIN.
Successful termination requires HALT. The actual five-class image
attains this lower bound. This counts the preserving timeout as a
mode of WAIT_PIN. It does not classify every five-class combination.

### The original decoder needs more addresses

1. **Choose an unavailable pair.** Across all 256 replies the eight
   coordinate columns are distinct and nonconstant. A fresh serial
   transfer on MISO can output only an endpoint of TX0 or TX1.
   TX0 exposes bits 0 and 7. Each end of TX1 can expose at most one
   of the six interior bits. Among the remaining four or more is an
   adjacent pair j,j+1. All 49 endpoint classes give such a pair.
   The [E0103 rules](../../experiments/spi_deadline/rules.sv) are
   rechecked, including pending jumps and auxiliary pin writes. The
   third extra endpoint control breaks the pigeonhole argument.
2. **Exclude a clearing jump.** Set both halves of bit j to 84.
   From low age 2 through the last high, a fresh transfer cannot
   reproduce j. Nor can work on another pin preload a MISO shift.
   Could one prime the shift at the following fall f? Compare with
   a fall three clocks later. A decision on SCK is needed at f or
   f+1 for the new value at f+2. A CS decision is also needed by
   f+2. The three possible orders leave only one drive, which must
   already supply j+1. A constant, the old bit and a fresh endpoint
   all fail for some reply. A jump clearing the shift before this
   update is therefore impossible. The same reasoning covers each
   alternative earlier rise with an 84-tick high, or earlier fall
   with a legal three-tick extension. For fixed pins the control
   path is shared across all replies.
3. **Find two unlooped issues per half.** In a constant 84-tick
   half, the triples 8–10 and 79–81 each require SCK by the hidden
   three-tick argument. A pin test can already be pending for at
   most one earlier step because of CS. Thus a fresh SCK issue occurs
   in both 7–10 and 78–81. Every fresh SCK issue in the intervening
   region must be outside a loop. Either level is legal at that step.
   Choose the mismatch and keep that level. Three tests without CS
   are impossible. The timeout cannot skip in a loop and a v1 jump
   clears the shift. A fault on either history is disallowed.
4. **Charge the addresses.** Inside each bracket, every consecutive
   triple needs both observations. Two consecutive non-test steps
   are impossible. A loop header and a repeated body with no SCK
   would also consume three such SCK-free steps. SCK cannot be in
   the loop by step 3. A two-tick pin test on constant inputs can
   only time out by skipping, costing two addresses. Every other
   single step advances by at least one. Thus each half gains at
   least 78−10 = 68 addresses. The bridge between the two unlooped
   brackets cannot move backward. Counted loops resume above their
   headers, and the only backward jump would clear the shift.
   At least **1 + 2 × 68 = 137 addresses** are required, even
   giving the bridge zero cost. Charging only one address for a
   two-tick skip would lose this exclusion.

The last conclusion is specific to the v1 timeout semantics. The
preserving encoding leaves a loop without discarding the next serial
bit. All results are digital. No physical turnoff, silicon timing,
misaligned-clock behavior or qualification of new hardware is implied.
