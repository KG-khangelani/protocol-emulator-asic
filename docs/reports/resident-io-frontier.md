# What fits in 128 words, and what changes at 255?

**Resident programs for protocol emulation · 20 December 2026**

> **This report is about the earlier 0x22 chip (v1), which was the entry on 20 December 2026.** The entry is now
> interface `0x24` ([D136](../decisions/0136-switch-the-entry-to-0x24.md)). [Its specification](../specs/two-channel.md)

[Goals from G15](../goals.md) · [Evidence from E0091](../../evidence/README.md) · [Replay](#run-the-experiments) · [Limits of earlier claims](#which-earlier-conclusions-change)

**Keep the qualified 0x22 unchanged.** A 126-word program accepts
a serial command, chooses a reply, serves an external SPI requester,
survives repeated interruptions and returns to listening. The program
ran 1,024 consecutive services after one load. The next useful design
choice is which timing guarantees and state the application needs.
Instruction count alone gave a poor prediction of either program space
or circuit area.

This research extends revision `1f17356`. It leaves the
[dated v0.2 report](programmability-research-v0.2-report.md), release,
competition submission and all [20 physical inputs](../../tools/production-profile.json)
intact. The physical alternatives below live in isolated experiment
directories. None replaces the submitted design.

## A service that uses the program address as memory

The [serial-to-SPI program](../../experiments/serial_spi/README.md)
branches to one of two addresses on each bit. Two histories that imply
the same decision on every remaining suffix can share code. For parity,
only two partial answers matter. Each final answer has its own SPI
retry path, so a deselection preserves the choice without a register
write. The peer must wait for READY. A second command during service
can be lost.

```mermaid
flowchart LR
    A[Listen for a serial start] --> B[Check nine bits and stop]
    B -->|Even| C[Ready with TX0]
    B -->|Odd| D[Ready with TX1]
    C -->|Interrupted| C
    D -->|Interrupted| D
    C -->|Complete| E[Pulse DONE with received byte]
    D -->|Complete| E
    E --> A
    B -->|Bad stop| F[Signal error]
    F -->|Idle guard passes| A
```

The two reply bytes were `A5` and `3C`. The [public run](../../evidence/E0104-serial-spi/README.md)
covered all 512 symbols and all 512 combinations of reply choice and
request byte. A separate trial cut 252 requests on each path before
finishing one on each. MISO released within six public clocks. Icarus
and Verilator on production RTL, the submitted functional gates and a
repaired seven-class netlist each matched 761,269 clocks. Induction
covered the parity image with arbitrary fixed payload bytes under the
stated peer contract. A different 128-word image served 256 character
requests. Its trace used the same value for command and request.

**Consume a bridge result on DONE.** A stale received byte and its valid
flag survived a later bad serial stop. Waiting for HALT would miss the
running service. The standalone target below has a different completion
rule and needs DONE **and** HALT.

Two simpler programs expose the same principle.

- A [17-word detector](../../evidence/E0091-resident-io/README.md)
  handled 300 requests, including both acknowledged and timed-out
  exposures. It waits for two inactive samples after service. In the
  early-acknowledgement test a second request at offset 15 succeeded,
  at 14 halted quietly, and at 1–13 merged or arrived while busy.
  A held input did not retrigger. A different 20-word program made
  300 primary, backup or missing-event decisions.
- The [serial compiler](../../experiments/resident_io/serial.py)
  fits every binary decision based on the count of ones across eight
  or nine bits. All 1,536 tables fit after sharing tails. A raw word
  checker tested 655,360 decisions. An arbitrary eight-bit table at
  seed 1729 required 308 words in this compiler. The matching argument
  for the direct layout ceases to bound the packed layout.

## Exactly when SPI needs another operation

The [contract](../specs/spi-aperture.md) requires a byte in each
direction, five initial idle ticks, two status outputs driven together,
a prescribed MISO waveform, recovery after interruption, and bounded
release when the peer stops. Each of 16 half-periods independently
lasts 15 or 16 clocks. Count from zero at the beginning of the low
half of **each bit**. K is the first raw tick on which MOSI is reliable.
Earlier samples are arbitrary. All guarantees here are digital.

A fixed program must serve every request and reply. TX0 holds the
reply and TX1 may be any fixed function of it. The proof assumes
correct fetch, continuous enable, no host service, no pad feedback and
zero unused input pins. Every feasible set includes SET, WAIT_PIN and
HALT. The following counts allow a stationary release bound of 33
synchronized samples.

| First reliable tick K | Feasible subsets of 512 | Minimum classes | Minimal additional classes |
|---|---:|---:|---|
| 0–2 | 40 | 4 | SHIFT_STEP, or both DRIVE and SAMPLE |
| 3–28 | 16 | 5 | DRIVE and SAMPLE |
| 29 | 16 | 5 | DRIVE and SAMPLE, with a tighter timing constraint below |
| 30 or later | 0 | — | No reliable sample remains on the shortest bit |

The [four-class witness](../../evidence/E0097-four-opcode-controller/README.md)
uses 114 words. The [subset census](../../evidence/E0099-subset-frontier/README.md)
excludes every smaller set and retains a 122-word split alternative.
[E0100](../../evidence/E0100-spi-aperture/README.md) adds arbitrary early
data and the initial idle interval to the stream proof. The abrupt change
at K = 3 comes from needing to separate when the next reply is driven
from when the input is sampled. At K = 30, distinct requests can
generate the same input waveform for a whole transfer.

**With one reliable tick left, 22 is the minimum stationary release
deadline.** Count consecutive selected samples of one SCK level from
one. Four high CS samples must release MISO even while SCK changes.
Malformed early clocks also count. The [finite exclusion of 21](../../evidence/E0103-spi-deadline/README.md)
allows all nine classes. It finds incompatible duties on paired input
histories. Independent RTL induction checks a 128-word five-class
program at 22. The two external synchronizer stages give **24 public
clocks to release on a stationary clock, six on deselection, 38 to
halt on a stationary clock**. The 24-clock bound was reached. Changing
the guard by one tick can reject a legal transfer.

Code space is a separate decision. At K = 28 with release by 20
stationary samples, allowing seven classes cuts the [measured program](../../evidence/E0101-spi-profiles/README.md)
from 123 words to 35. That leaves 93 words in the store. The
[selector](../../tools/spi_target.py) checks a catalogue of 13 images,
replays an interruption and a successful retry, and separates a proved
timing conflict from an unfilled catalogue request. Minimum word counts
remain open.

## A clock that changes inside the byte

Which part of the timing guarantee does the requester use? Keep the
same six-public-sample deselection bound, 95-sample stopped-clock halt
bound, legal interruptions and arbitrary request and reply. Require
MOSI to be valid from the start of each bit. The [matched experiment](../../evidence/E0112-spi-window/README.md)
makes each of the sixteen widths independent.

| What the requester needs | Core | Half widths | Words | What the result establishes |
|---|---|---|---:|---|
| MISO changes exactly four clocks after every fall | v1 | 15–16 | 114 | Maximum consecutive high choices from 15, all nine classes allowed |
| Same exact transitions | Experimental jump | 15–17 | 128 | Maximum under the one-pin observation rule |
| Correct MISO from rise−3 through rise+2 | v1 | 15–21 | 115 | Thirteen words left |
| Same sampling window | v1 or reduced four | 15–22 | 127 | Four instruction classes, 2^64 combinations of schedule and bytes |
| Same sampling window | v1 | 15–23 | 127 | LOOP buys one more choice on both halves |
| Same sampling window | Experimental jump | 7–81 | 120 | Repaired program on the original experimental hardware |
| Also hold the correct reply from low age 2 through the entire high | Experimental jump | 7–87 | 121 | Maximum number of choices under this stronger contract |

**Why the exact limit exists.** Three adjacent possible falling
edges force two consecutive SCK decisions and a CS decision on the
late paths. The early path already needs its next reply bit. Every
v1 placement of those branches either misses a decision, loses the
live shift or reaches another test when it must transmit. A jump
that keeps the shift can reach the transmit instruction in time.
A fourth possible fall would fill all three decision slots with
clock tests and miss the deselection deadline on either core.

**Why relaxing it helps.** In the four-class version, an SCK test
either runs a timed wait on CS or skips straight to a guard. Two such
choices absorb the spread in arrival time. The next shift always
lands two to ten synchronized ticks into the next bit. This leaves
at least three public clocks of setup. Each independent width from
15 to 22 can change on every half. The reduced four-class gates ran
this program as well as the earlier exact one. The wider
sampling-only intervals are achieved ranges. Their optimality remains open.

**A recovered failure.** The original 88-word experimental program
passed all 252 previous interruption tests at width 16. At width 66,
interrupting just when the last fall was due left DONE and the stale
byte `0x69` through a retry of `0x96`. The 120-word repair and the old
program both released on sample five. Only the repair accepted the
retry. The [portable lab](../../experiments/spi_window/LAB.md) lets
you interrupt and retry the four production profiles with new bytes
and clocks. The experimental encoding stays outside the loader exports.

### How far the preserving branch can go

Suppose the requester also needs a continuously driven reply that is
correct from the second synchronized tick after each fall through
the entire high. [E0113](../../evidence/E0113-spi-ceiling/README.md)
finds a maximum of **81 independent choices per half**. One 121-word
program serves all 7–87 combinations, including an interrupted 87-tick
request followed by a fresh byte. It takes 93 stationary samples to
halt in the worst case. A 105-word program appeared better on legal
traffic at 7–88. Two short prefixes followed by a stopped clock took
95 and 98 samples to halt. Both violate the same deadline.

The limit comes from detecting a clock that stops just before an
expected edge. Missing even two ticks can hide how long the clock
has been stationary. At 7–88 the program must check SCK at least
once every two ticks and CS at least once every three. With these
constraints a loop cannot keep its count through the middle of a
long low. Six bits alone require 180 distinct instruction addresses.
The 128-word store rules that out.

At 7–87 five instruction families are necessary and sufficient on
the extension. Even all nine v1 families cannot cover this interval.
The timeout jump on v1 loses the live shift. Under the arbitrary
reply contract just one interior bit requires at least 137 addresses.
The [counting argument and scope](../../evidence/E0113-spi-ceiling/README.md#what-the-same-argument-prices-at-787)
distinguish these bounds from minimum program length.

## Can seven operations still run the original programs?

The smaller controller keeps SET, WAIT, WAIT_PIN, LOOP, DRIVE, SAMPLE
and HALT. Splitting drive and sample is useful for SPI. It also rules
out some simultaneous actions available on v1.

| Test on [the repaired seven-class layout](../../evidence/E0116-seven-serial/README.md) | Preserved | Difference |
|---|---|---|
| SPI controller, both orders, all four modes | All 1,052 archived traces including four rejected inputs | No program changes |
| [I²C write, read and combined](../../evidence/E0115-seven-i2c/README.md) | All 1,160 archived outcomes and RX timing | One added word per read program and some SCL falls one clock earlier |
| UART TX, two arbitrary bytes | Signal, status and HALT with 40 words | Dummy RX valid at 3,476 instead of 3,475 |
| UART RX with first sample centered | All sixteen centers and both raw commits | First dummy output enabled one tick early |
| UART RX with first dummy output unchanged | Fifteen centers and both raw commits | First sample one tick late |

At 434 clocks per bit the older 16-word transmitter decodes the two
expected bytes and still differs on four edges. The replacement matches
the wire in all 263 TX trials. Eight variable data launches are necessary
for a dummy byte. The last launch and sample require separate steps,
so the one-tick delay cannot be removed under the stated pin contract.
On receive the original host deadline still works. Icarus, Verilator
and the repaired gates agreed on 1,126,029 public edges. The separate
exhaustive pair tests used short periods on Verilator only.

The 97-word I²C program had previously been assembled. Both simulators
and the repaired gates now agree on 294,352 public records for the
three programs and decoder probes. The surprising case is a read
that lowers SCL **before** SAMPLE. Through the two input registers the
earliest legal target change reaches the engine three clocks after the
fall. SAMPLE at +1 still sees the high-phase bit. Delaying it to +3
turns a valid `0xaa` into `0xfe` on read and `0xff` after repeated START
at the fastest response. All three images take the last permitted
stretch observation on clock 50,000 and reject the next one.

### When do all seven become necessary?

[Two separately loaded programs](../../evidence/E0117-uart-training/README.md)
give a precise answer within the nine-family alphabet. Send sixteen
UART training frames of 0x55 and two independent bytes at 434 steps
per cell. With all sampled inputs at zero, omitting either WAIT or
LOOP requires at least 20N + 13 distinct addresses for N training
frames. Five frames fit in 113 words without either instruction. Six
would need at least 133. With both, the 22-word split transmitter
sends all eighteen frames and halts on edge 78,555.

The last-tick SPI program already needs SET, WAIT_PIN, DRIVE, SAMPLE
and HALT. Of all 512 subsets, 26 can run the sixteen-frame training
task, 16 can run SPI and four can do both. The intersection contains
one smallest member, exactly the seven families retained by the
repaired controller. The [lower bound](../../evidence/E0117-uart-training/README.md#charging-distinct-addresses)
accounts for delayed samples and shared loop bodies. It depends
on capacity, output ownership and the absence of an external timer.

## How many instructions can the same memory hold?

The production chip uses half of its 256×32 SRAM. A resettable
bitmap tracks which 128 words have ever been written since reset.
[Two isolated experiments](../../evidence/E0118-dense-store/README.md)
replace that bitmap with a count. The first write to a new word must
append it in order. All previously initialized bytes can still be
patched in any order. A hole or invalid control prevents reactivation
until reset. The last physical word is a guard at PC 255,
leaving **255 usable words at PCs 0 through 254**.

The [A1 and A2 programming guide](../../experiments/dense_store/README.md)
includes a program that jumps up to a loop across 127 and 128, then
returns to word one. A 253-word A1 transmitter sends twelve training
bytes plus both live bytes with neither WAIT nor LOOP. A thirteenth
training frame would need 273 addresses under that omission. The
seven-family A2 uses a 243-word image for ten training frames.
The two new IDs, first-write contract and error behavior require
their own host support. The qualified 0x22 and its assembler stay
at 128 words.

The [two measured routes](../../evidence/E0119-dense-route/README.md)
each recover 118 flip-flops. Fewer flip-flops were useful even after
paying for the new loader. A1 saves 16.05% of cell area against the
full reference. A2 saves 18.43% against the repaired seven-class
reference. Including the same SRAM reduces the savings to 8.88% and
9.93%. Neither layout changes the die dimensions.

Both unbuffered layouts failed an electrical limit. After repair,
the lowest setup and hold margins were 4.946 and 0.122 ns on A1,
3.451 and 0.120 ns on A2. The [public comparison](../../evidence/E0119-dense-route/gates.json)
replayed 2,571,889 edges across both chips on each of Icarus,
Verilator and functional gates. This includes the last legal A2
address on the centered service below. The separate off-center
disturbance matrix was measured on RTL.

## Can every command byte select an independent response?

On A1 and A2, [a 250-word construction](../../experiments/byte_reply/BOUNDS.md)
implements any binary map on 256 commands. Each command chooses one of
two independent TX bytes. The 250 words include all retry and error
handling. The earlier table that needed 308 words for classification
alone now takes 241 with the entire service. The [programming guide](../../experiments/byte_reply/README.md)
accepts an ordinary JSON list.

The price is a stronger input assumption. Use stable, aligned bit
cells and hold CS high. A timed wait can recognize a matching bit on
the first tick and use CS to pay the remaining delay. A mismatch
waits out the whole cell and takes the other branch. Changing even
one off-center tick can change which case executes.

The [disturbance sweep](../../evidence/E0120-byte-reply/README.md)
compares every isolated one-clock flip on an irregular table. Out
of 30,720 flips away from the data centers, 7,701 changed the reply.
In 532 of those the requester saw no delay at all. The two RTL
designs agreed. Correct timing by itself cannot detect these errors.

### Use one clock per decision to read the pin

[A3](../../evidence/E0121-timed-choice/README.md) changes the previously
illegal double-flag form of WAIT_PIN. BRANCH_AT waits a programmed
interval and acts only on the last synchronized sample. It uses the
idle loop-start register for the second destination. This abandons
any loop and partial shift on entry. The 128 bits of declared engine
state are unchanged.

| Same byte function and requester | A2 | A3 |
|---|---:|---:|
| Words with both retry paths | 250 | 173 |
| Off-center flips changing the answer | 7,701 | 0 |
| Of those, changed with no delay | 532 | 0 |
| Center flips changing the answer | 491 | 1,064 |
| Maximum READY delay in clocks | 16 | 0 |

On A3 the 1,064 center changes are exactly the cases where one flipped
command bit should change the response. The [larger construction](../../experiments/timed_choice/BOUNDS.md)
fits any binary map on 512 commands. Its 147 decision rows and 90
service and framing words leave 18 free. The 237-word example ran
every command once with stable cells and again with every off-center
data sample inverted. Both series worked without reloading.

An [alternative program](../../experiments/timed_choice/README.md#use-other-pins-and-other-spacings)
needs no serial input. In 27 words it observes nine events on four
pins, checks two groups of detectors and three vetoes, then pulses
one of two outputs at clock 626 of every 630. An induction compares
the real input synchronizer and engine against arbitrary raw samples.

The [two layouts](../../evidence/E0122-choice-route/README.md) both
use 219 flip-flops. A3 needs 5.10% more cell area than A2 and
20.53% more wire. The area cost falls to 2.49% including the same
memory. The first A3 layout failed slew, capacitance and fanout
checks. Adding 35 buffers brought it within the original limits.
Both RTL simulators and [the repaired gates](../../evidence/E0122-choice-route/gates.json)
matched 1,485,002 public clocks each. The full disturbance sweep
remains a separate RTL test.

### Can A2 use only the centers too?

Yes for some tables. A [new arrangement of A2 delays](../../experiments/center_layout/PROOF.md)
uses one branch per sensitive residual. Draw each pair of child
functions as an edge. In a connected component with e edges and v
children the optimal arrangement needs max(e, v) delays. A tree needs
one extra delay beyond the e private fallthroughs. A cycle can cover
all its children with the fallthroughs alone.

| Complete byte service | Aligned A2 | Centered A2 | Centered A3 |
|---|---:|---:|---:|
| Exact A2 fit | 234 | 255 | 165 |
| Original G48 table | 250 | 276 | 173 |
| Worst centered A2 table | 250 | 281 | 173 |

The [255-word example](../../evidence/E0123-center-layout/README.md)
runs on both simulators. Change only the answer to command `0x0b`
and it needs 256. The maximum of 281 assumes a fixed phase for every
decision address, fresh PC control and separate reply routines. It
does not rule out a different general A2 strategy.

## What has to survive between edges?

[B1](../../evidence/E0124-timed-rows/README.md) treats a program as
a table. A wait rereads the current row, so the row itself can keep
its input selectors and targets. The engine retains only an address,
countdown, two state bits, pin values and enables, and one byte of
scratch. The full top passed an induction check that the instruction
stays put as long as the wait lasts. Disabled clocks stop the count
and still advance the two input samples.

| Isolated engine | State bits | Generic cells | Consequence |
|---|---:|---:|---|
| A3 | 112 | 1,752 | Separate counted loop and bit position |
| B1 first try | 50 | 558 | Could not drive two low status pins at once |
| B1 with PORT | 50 | 601 | Can change every direction and output together |

The correction spends the otherwise unused branch target on an
enable mask. B1 names each transferred bit explicitly, and the
counter and receive operations share scratch. A shorter circuit
may therefore demand a longer program. The generic synthesis counts
exclude the rest of the design.

### How fast can a stopped clock release the bus?

For the last-tick SPI workload, a [67-word B1 program](../../evidence/E0125-rows-standalone/README.md)
reduces the stationary release deadline from 22 to **18 synchronized
samples** and halts by 19. A 16-clock legal half and a stall first
differ on sample 17. The legal case still requires drive. Two
identical engine states cannot produce different output vectors on
that edge even if they choose different next addresses. The release
can happen on 18. A halt holds the pins, so the earliest released
halt is 19. This bound holds for any program on this machine
under the exact G24 waveform.

In the working program, two clocks of continued selection and the
old level on ages 15 and 16 signal a stall. A clock change or
deselection transfers to a guard. The design still samples on the
last usable tick of a shortest bit. Move capture one clock earlier
and the request `0x69` can become `0x96` with a valid DONE.

The same circuit sends the sixteen-frame training prefix and both
live UART bytes in 48 words. This program unrolls the data bits
and repeats a short pattern for the prefix. An independent induction
checks all 78,554 clocks before HALT for arbitrary live bytes.

### How much of the protocol can the pins remember?

The [B1 decision service](../../evidence/E0128-rows-bridge/README.md)
initially cost 265 rows for the largest nine-bit case. There are only
255. At the first guard of either half, the clock already tells us
whether to send or receive. Returning to the same guard on the rising
edge saves one row per bit on each reply path. The result fits any
binary decision on 512 commands in **249 rows**.

An induction on the hardest image admits each half width independently
from 7 through 16, giving 10^16 schedules per byte. It needs MOSI on
high age two. For a 15-clock low, that is bit tick 17. A different
249-row schedule takes data at tick 29. It gives up the wider range
and needs a looser stationary release limit of 36 synchronized samples
instead of 20. Both survived 504 interrupted requests.

The separate byte image matches all 32,768 A3 disturbance outcomes.
A 25-row image on the same engine runs the nine-sample detector.
The two replies in the command service still come from host-initialized
bytes. A conditional retry with arbitrary incoming and outgoing bytes
raises a different question about how much state can affect the pins.

### Can the received byte become the reply?

[B2](../../evidence/E0131-staged-rows/README.md) tests a small change.
One previously reserved TAKE bit requests a copy from scratch to TX0.
The data store copies the value from before the edge while TAKE updates
one scratch bit. The same operation can commit the updated byte to RX.
In a direct public test, TX0 received `0x54` while RX received `0x55`.
Deliberately forwarding `0x55` instead failed at clock 40 on both
simulators.

The engine still has 50 bits of state and now synthesizes to 614
generic cells. The physical price must include the new TX0 data path
outside the engine.

[B1 provably cannot](../../evidence/E0130-payload-bound/README.md) hold both
bytes of a two-way exchange past the SPI turnaround. At most 64,768 of the
65,536 required histories can still be told apart. The same task fits
[B2 in 102 rows](../../evidence/E0132-payload-exchange/README.md). It passed
for every byte pair at two UART rates, with cuts at every permitted tick,
64 consecutive retries and recovery from each specified error.

### A complete I²C transfer on the small engine

B1 runs the [write, read and repeated-start transfers](../../evidence/E0127-rows-i2c/README.md)
within 221 rows. A second program shares one comparison chain between two
phases of the clock and fits the [combined transfer into 128 rows](../../evidence/E0129-compact-i2c/README.md),
the size of the submitted program memory. Both simulators and the routed
gates agreed on every bus case.

## What the layouts cost

Fix the 8×4 outline, 49,488.5 µm² SRAM, synchronized inputs, 20 ns
target and electrical limits. The dense variants change the loader
contract. Each row below passed the measured
checks in its own flow. Experimental layouts disabled Magic DRC and
KLayout XOR. The submitted reference comes from the original G4 archive.

| Controller | Flip-flops | Standard cells µm² | With SRAM µm² | Wire µm | What distinguishes it |
|---|---:|---:|---:|---:|---|
| [B1, timed rows](../../evidence/E0126-rows-route/README.md) | 157 | 30,745.0 | 80,233.5 | 100,712 | 255 rows, I²C, nine-bit decisions and last-tick SPI |
| [A2, dense seven](../../evidence/E0119-dense-route/README.md) | 219 | 47,154.4 | 96,642.9 | 196,662 | 255 words and aligned byte decisions |
| [Five, GPIO](../../evidence/E0092-routed-controls/README.md) | 298 | 47,281.4 | 96,769.9 | 160,318 | Recognition and fixed responses. No TX-dependent output |
| [Four, reduced](../../evidence/E0108-constant-state/README.md) | 309 | 48,101.6 | 97,590.1 | 135,118 | Early input plus a runtime reply |
| [A3, timed choice](../../evidence/E0122-choice-route/README.md) | 219 | 49,560.3 | 99,048.8 | 237,038 | Any nine-bit decision using only the centers |
| [Five, split and reduced](../../evidence/E0108-constant-state/README.md) | 312 | 51,231.4 | 100,719.9 | 146,231 | Independently timed drive and sample |
| [A1, dense nine](../../evidence/E0119-dense-route/README.md) | 235 | 51,454.6 | 100,943.1 | 226,693 | 255 words and both shift instructions |
| [Five, held reply](../../evidence/E0114-held-route/README.md) | 334 | 53,553.8 | 103,042.3 | 163,433 | 7–87 independent SPI widths with a preserving branch |
| [Seven, repaired](../../evidence/E0096-repaired-routes/README.md) | 337 | 57,805.0 | 107,293.5 | 199,073 | Compact code and the serial-to-SPI service |
| [Nine, submitted](../../evidence/E0092-routed-controls/README.md) | 353 | 61,294.1 | 110,782.6 | 226,973 | Qualified production reference |
| [Nine plus preserving branch](../../evidence/E0096-repaired-routes/README.md) | 353 | 64,933.7 | 114,422.2 | 257,865 | Wider tested range of external clocks in one program |

The held-reply layout costs **4.53% more standard-cell area** than
the split five. Its loop counter and preserving jump serve the wider
clock range. The split design can sample late in a bit. Neither one
covers both needs. Removing the four unused operations from the full
preserving engine saved 17.53% of standard cells, or 9.95% including
memory. The new layout needed no buffers beyond the nine standard
SRAM buffers. Its lowest setup and hold margins at the 20 ns target
were 5.852 and 0.138 ns. Two equivalence checks and 1,456,981 public
edges per implementation tested both successes and rejected encodings.

Two findings changed the ranking of the earlier designs.

1. The older E0075 summary looked up unavailable electrical metrics
   and printed fixed zeros for some checks. [The corrected audit](../../evidence/E0092-routed-controls/README.md)
   found a ninth load on a seven-class driver and 31 slew, three
   capacitance and three fanout violations on the extended design.
   Antenna diodes count. Three and 21 extra buffers respectively
   repaired the measured violations. The original records remain.
2. The first [four- and split five-class routes](../../evidence/E0098-four-opcode-route/README.md)
   differed by just 32.6 µm², slightly favoring five. Their inconclusive
   equivalence checks exposed 25 and nine routed bits that stay zero
   after reset. Proving this invariant and explicitly removing the
   state before rerouting shifted the difference to **3,129.8 µm² in
   favor of four**. Split still needs its delayed-sample flag. Holding
   that bit low changes the fetch address at step five.

The reduced four-class core saves 21.52% of standard cells and 11.91%
including SRAM against production. It occupies exactly the same die.
Area includes placement and repair effects. A single route per design
cannot establish an absolute silicon minimum or the marginal cost of
one instruction. Gate comparisons abstract SRAM read data at the
macro boundary. Functional replays check actual public loading and
behavior on finite stimuli without annotated delays.

## Measuring time by remembering which wait succeeded

An isolated STOP pulse can leave a lasting answer in the address of
the HALT after a successful wait. Adjacent waits name time windows.
A counter built from driven pins and their sampled values extends the
time range. Carry operations create blind intervals. At a fixed deadline,
a healthy running copy can tell the decoder that the pulse fell entirely
inside one of these intervals. That one symbol changes the design.

[One engine](../../evidence/E0105-arrival-windows/README.md) gives
3,392 windows in 50 million ticks if STOP remains high for nine samples.
[Interleaving probes](../../evidence/E0107-interleaved-arrival/README.md)
reduces the requirement to two at the cost of 449 windows. For a pulse
as short as **one sample**, the following choices recover the exact onset
or report true absence. Use a common status read after tick 50,000,008.
Tick zero is the raw sample after START.

| Engines | Fixed count pins | Separate event inputs | Words loaded | Method |
|---:|---:|---:|---:|---|
| 3 | 8 | 6 | 383 | [Phase, medium windows and finite counter](../../evidence/E0110-eight-pins/README.md) |
| 4 | 2 | 8 | 492 | [Three phases and one cyclic counter](../../evidence/E0111-four-capture/README.md) |
| 5 | 0 | 10 | 505 | [Five phase programs](../../evidence/E0106-exact-arrival/README.md) |

**Why these pairs are minimal.** With SET, WAIT_PIN with an explicit
timeout target, zero-count LOOP and HALT, each reachable nonterminal
has at most two non-self successors. The [control-flow proof](../../evidence/E0109-single-tick/README.md)
bounds reachable HALT addresses by 64 per store. With b fixed binary
outputs and a single active marker there are at most `64 × 2^b + 1`
results per engine. The [product bound](../../evidence/E0111-four-capture/README.md)
excludes two engines, three with at most seven count pins and four with
at most one. These are the nondominated pairs for copies and count pins
under one fixed read with no live PC, fault data, timed transitions or
cross-engine communication. Counting the event inputs too makes the
last two rows equal in total event and count pins.

**How the check could have failed.** The three-engine RTL sweep
branched from the complete loaded model at every possible tick and
tried widths 1–9 on all 44,090 duration-sensitive onsets. Every missed
observation rejoined its silent state byte for byte. A direct bitmap
of public answers found no collision between distinct onsets. The
910,416,276 rising edges include these branches and shared quiet
prefixes. Early reads of halted copies rely on sticky HALT. For four
and five engines, an [independent driver](../../experiments/four_capture/period.cpp)
established exact quiet-state recurrence for each full model, then
enumerated all 50 million joint readings from the measured periods.
Shortening one wait in the four-engine design by a clock made ticks
2,213 and 240,479 indistinguishable in RTL.

**Physical limitation.** All copies must sample both events together
on a continuously enabled clock. Delaying one phase by a single tick
can make onset 17 decode as 25,377,237. A second pulse can manufacture
a third, plausible time. A nominal second assumes 50 MHz. The result
is a relative interval under a specific readout contract. There is
no free-running UTC clock, physical synchronization result or queue.

## Which earlier conclusions change?

The [v1 inventory](../research/v1-capability-inventory.md) records
the evidence available for G7. Keep its historical classifications.
Use these narrower interpretations when choosing a future architecture.

| Workload | What the new evidence establishes | What remains open |
|---|---|---|
| W15 · Ethernet | [E0095](../../evidence/E0095-manchester-pipeline/README.md) prepares a raw byte on an extra feedback pin in parallel with output. Three clocks per half suffice for either Manchester polarity. A separate precomputed 576-bit packet runs at two clocks per half. | The older five-clock model applies to its particular sequence. A continuous arbitrary-frame source, the physical return path and Ethernet PHY remain unqualified. |
| W16 · Stuffing and CRC | [E0093](../../evidence/E0093-token-stream/README.md) uses the PC for 32 online CRC-5 states. Three programs totaling 218 words recover, unstuff and check a digital USB OUT token. | Four intermediate signals and three stores are required here. No general single-engine receiver, CAN, enumeration or link claim. |
| W17 · Autonomous recurrence | [E0091](../../evidence/E0091-resident-io/README.md) and [E0104](../../evidence/E0104-serial-spi/README.md) rearm before HALT and reuse a bounded decision. | No queue, DMA, arbitrary history, simultaneous inputs or automatic departure from sticky HALT. |
| W18 · Time | [Timing experiments](../../experiments/four_capture/README.md) recover a relative window or single tick over a known epoch. | The UTC limitation stands. Multiple copies, alignment and the acquisition deadline are real costs. |
| W20 · Abort without a new branch | [E0091](../../evidence/E0091-resident-io/README.md) serves a dynamic TX0 byte in 34 words. Successful waits fall through. The timeout branch that clears shift state is taken only on failure. | The [T3 branch result](../../evidence/E0073-full-isa-sim-and-formal/README.md) still holds. A preserving branch supports a wider set of clock schedules within one image. |

Three controls are especially useful when evaluating a proposed new
instruction.

- **Clock flexibility.** A 280-step symbolic engine check covers the
  Cartesian product of two arbitrary bytes and all 65,536 independent
  half-period choices, or 4,294,967,296 complete 15/16-clock exchanges.
  Abort and stall tests are separate. In the matched fixed-width sweep
  over 7–68 ticks, the 34-word program delivered only at 15–16. The
  88-word preserving-branch program delivered at 7–66 and on a mixed
  schedule. The [wider interruption tests](#a-clock-that-changes-inside-the-byte)
  exposed a stale reply in that image. Use the corrected comparison.
- **Feedback.** Every raw byte worked at three clocks per half. One
  extra clock of readback delay corrupted 255 of 256 Thomas bytes.
  The 60 MHz block timing study leaves at most 14.225394 ns for the
  unmeasured return path in its tightest setup model. The 50 MHz
  production constraint remains. In the fixed-frame experiment 580
  transmissions matched the functional gate bench. All 256 uniform
  fills fit a rotated-slot compilation. A 46-byte ramp needed 544
  words under that search. The full frame and its FCS were known in
  advance. See the [frame construction and wire checks](../../evidence/E0095-manchester-pipeline/README.md#g22-precompute-a-complete-test-packet).
- **Specialization.** One [fixed digital IN responder](../../evidence/E0094-token-reply/README.md)
  can recognize an address and endpoint, answer NAK on the same pins
  and rearm. Each of 2,048 combinations needs its own image. The
  [119–125 word revision](../../evidence/E0102-checked-reply/README.md)
  suppressed two previously demonstrated false replies. Its single-tick
  fault sweep suppressed 88 escapes and introduced 56 new ones.
  Some malformed alternating input pairs still trigger a reply without
  ever presenting the intended complete symbol. A correct residue
  also failed to guarantee the correct length in the OUT monitor.
  Neither program is a USB device.

## Run the experiments

Use Python 3.11+ at the repository root. Build outputs use fresh
directories under `build/`. The six-case ZIP also works away from
the repository. It checks firmware identity and public output bytes
on 1,068,186 recorded edges across six software replays. It needs
only a standard Python installation with ZIP compression support.

```sh
python -I -B build/resident-delivery/resident-demo.zip
python -I -B build/resident-delivery/resident-demo.zip --case bridge --vcd build/bridge-example.vcd
```

For a fresh checkout, verify the records, regenerate the software
campaigns and create a new portable ZIP. The first command checks
the [manifest](../../evidence/resident-research.sha256), the digital
source and production locks, compressed pin observations, the physical captures and the two
exhaustive timing receipts. The second also runs all 20 software
campaigns and an independent token cross-check.

These commands need the 0x22 files. Run them in the [0x22 copy](../../reference/0x22/README.md).

```sh
python -B tools/verify_resident_research.py
python -B tools/verify_resident_research.py --replay build/new-replays
python -B tools/resident_demo.py --campaigns build/new-replays --out build/resident-delivery
python -B tools/spi_window.py --pack build/window-kit
python -I -B build/window-kit/spi-window.zip --widths 15 23 --reply 0x96 --out build/variable-example
```

Generate a new deliverable from a different timing requirement or
choose the number of timer engines.

```sh
python -B tools/spi_target.py build --first-valid 28 --stationary 20 --minimize words --out build/select-35
python -B tools/spi_target.py build --first-valid 29 --stationary 22 --tx0 0x96 --out build/select-128
python -B tools/spi_target.py check build/select-128
python -B -m experiments.serial_spi.firmware --period 16 --yes 0xa5 --no 0x3c --out build/decision
python -B tools/time_capture.py build --engines 4 --out build/reader-four
python -B tools/time_capture.py read build/reader-four build/reader-four/examples/last-gap.json
```

The SPI exports include assembly, program bytes, a public load plan
and an abort/retry model result. The timer returns 49,974,331 for
this example even though the counter missed the pulse.
[Timing and readout instructions](../../experiments/four_capture/README.md)
cover all three choices.

For a new EDA run, use the [workbench setup](../../experiments/resident_io/README.md#reproduce)
and the individual evidence links. The separate [physical procedure](../../experiments/routed_pareto/REPRODUCE.md)
requires the matched libraries, tools and larger run directories.
The fast audit checks retained observations. It does not invoke
solvers, reroute the design or regenerate silicon evidence.

## Decision for the next experiment

Retain the qualified v1 for the competition. Use the seven-class
comparison as the reference for compact, programmable services.
Require a future hardware proposal to beat a matched firmware example
on an observable requirement. Use the 15–22 four-class target as
the baseline when the requester samples the rising edge. For an
existing instrumented board the next useful measurement is a capture
of the same interrupted transfer and its replacement, including
output enable and RX readback. Follow [D69](../decisions/0069-prioritize-submission-readiness-and-live-demo.md)
on optional analog work. Feedback delay, physical release and ASIC
pad behavior remain unmeasured here.
