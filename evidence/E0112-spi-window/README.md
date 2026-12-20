# E0112. Clock variation inside one SPI byte

20 December 2026 · [G40 contract](../../docs/specs/spi-window.md) ·
[Machine record](result.json) · [Reproduce](../../experiments/spi_window/README.md) ·
[Try new bytes and clocks](../../experiments/spi_window/LAB.md)

**A single four-class production program covers every independent
15–22 tick half-period when the requester samples at the rising edge.**
Requiring a transition exactly four ticks after each fall changes the
answer. Even with all nine v1 classes the consecutive high widths starting
at 15 stop at 16. On the E0072 experimental engine the exact limit moves
to 17. A different image on that engine reaches 7–81 under sampling.

## What changes between rows

Use one program per row across all 65,536 request and reply pairs.
Every one of the sixteen half widths can vary independently inside
the indicated interval. Each MOSI bit is stable across its entire low
and high phase. Count a change from select or the preceding falling
edge. For exact timing the bit must change on schedule for every reply
that requires a change. For sampling the driven bit must be correct
from rise−3 through rise+2 inclusive. Count release from the last fall.
All three of these offsets are public clocks. Last column counts
synchronized samples of stationary selected SCK until halt.

| Image | Core | Words | Half widths | MISO update | Final release | Halt low / high |
|---|---|---:|---|---|---|---|
| `exact` | v1 | 114 | 15–16 | +4 | +4 | 87 / 85 |
| `triple` | E0072 | 128 | 15–17 | +4 | +4 | 39 / 39 |
| `compact` | v1 | 115 | 15–21 | +4 to +12 | +3 to +5 | 33 / 47 |
| `four` | v1 | 127 | 15–22 | +4 to +12 | +3 to +7 | 34 / 49 |
| `adaptive` | v1 | 127 | 15–23 | +4 to +12 | +3 to +5 | 34 / 52 |
| `wide` | E0072 | 120 | 7–81 | +3 to +4 | +3 to +4 | 90 / 92 |

All six release by the fourth consecutive synchronized high CS sample,
even as SCK changes. Add two for the public sample count. Each halts
within the common limit of 93 stationary selected samples. For legal
interruptions hold the old clock level for four high-CS samples, then
idle four more. The retry can have different bytes on MOSI and a
different schedule, with TX0 fixed. A prefix can already have written
RX. Require DONE and HALT before using the result. This target serves
one successful byte and then stops.

The `four` image covers 8^16 clock schedules. With two independent
bytes this is **2^64 complete exchanges**. The result follows from
finite state merging and data independence. The number of simulated
traces is much smaller. The `adaptive` image covers 9^16 schedules
and `wide` covers 75^16. Widening the upper endpoint by one breaks
each of these three specific programs. The maximal sampling intervals
over all programs remain open.

## A bound on exact transitions

Use a fixed program, correct fetch, continuous enable, all replies in
TX0, arbitrary fixed TX1 as a function of the reply, no feedback,
unused inputs zero and no host assistance. The following argument
uses [E0100](../E0100-spi-aperture/README.md) and
[E0103](../E0103-spi-deadline/README.md) for the v1 transition rules.
The [enumerator](../../experiments/spi_window/limit.py) checks the
necessary observations on full input histories and the local placements
below. The exclusion permits unbounded code space beyond this window.

1. **Keep the shift live.** Each end of TX1 can give at most one of
   the six interior reply coordinates across all replies. The ends of
   TX0 give only the outside bits. At least four interior bits remain,
   including an adjacent pair j, j+1. All 49 ordered TX1 endpoint classes
   have such a pair. A clearing jump while j is required loses the shift.
   A new transfer on MISO could only start with an endpoint. A constant
   write, holding the old bit, or dropping output enable cannot implement
   the required transition for all replies. With no feedback, control
   cannot depend on the reply. Work on a different pin cannot prepare
   this transfer.
2. **Force two clock tests.** Fix MOSI at zero. Consider three histories
   A, B and C with the fall after bit j at p, p+1 and p+2. Vary only
   this high phase, leaving every other half at 15. Number steps by the
   raw input tick the engine now sees, two public ticks later.
   A must update at p+2, B at p+3 and C at p+4. Reply `AA` makes every
   adjacent change visible. A and B differ only at p before A must
   transmit. B and C differ only at p+1 before B must transmit. The
   only external input decision is a single-pin WAIT_PIN, which cannot
   transmit or release on its own step. Thus all three must test SCK
   at p. B and C must test it again at p+1.
3. **Force select tests.** Raise CS starting at p, allowing the same
   SCK history to continue. The output must release by p+3, so some
   test in p through p+2 must observe CS. A must test at p+1 because
   it transmits at p+2. B and C must test at p+2. Four consecutive
   high choices would require a third SCK observation at p+2 on the
   longest path. No select slot would remain, even with a preserving
   jump. This argument needs the arbitrary-clock deselection guarantee.
4. **Place the three-way fork on v1.** Let x be the SCK address at p
   and q the SCK address at p+1 for B and C. At q an additional wait
   loses the select slot. A fault or clearing jump loses a valid
   transfer. A skip in a loop faults. Hence one path matches and the
   other skips, outside a loop. Both q+1 and q+2 must test CS.
   The first must match low. A high match in the deselected history
   would reach a second CS instruction at p+3 instead of releasing.

| B and C after x | q | A at p+1 | What prevents A transmitting at p+2 |
|---|---|---|---|
| Wait pending | x | q+1 | Selected match advances to q+2, a CS test |
| Match | x+1 | q+1 | Same conflict |
| Skip | x+2 | q−1 | Staying, advancing to q or skipping to q+1 all reach tests |

There are five layouts after counting the two polarities of a fresh
second test. None leaves a transmit address. The pending case already
fixes its polarity. A preserving jump of three addresses lets A and B
each reach x+3 just after their fall. C passes through x+2 then x+3.
All can use x+4 for the next transmit. The complete `triple` image shares
the first fall's timeout path with a CS guard from the initial low
phase, freeing one word to verify the final low. It accepts all 3^16
schedules, including a third low width. The existing
[114-word v1 image](../E0097-four-opcode-controller/README.md) attains
two. This excludes a third consecutive **high** choice from 15 on v1.
Low-only variation and nonconsecutive widths are separate questions.

## Why four classes cover 15–22 under sampling

`SET`, `WAIT_PIN`, `SHIFT_STEP` and `HALT` suffice. The program adapts its
waiting time after observing the clock. Let d be the lag from the start
of a bit to its shift in synchronized coordinates. It starts at two.
Measure subsequent times from the shift. For low L and high H, put
R = L − d and F = R + H. The first clock check at 19 or 20 catches
the high. Four select checks follow. The first optional wait starts
with a probe at P = max(19, R) + 5.

When still high, the program watches CS for six clocks and skips a
guard upon expiry. When already low it skips the wait and executes
only the guard. Thus the next probe is at P + 7 or P + 2. The next
choice adds nine or two. At the resulting time Q the low must have
arrived or be one tick away. The next shift follows a low test and
a select test. Its lag is max(0, Q − F) + 2, again in 2–10. With
the two clocks of synchronization that leaves at least three clocks
of setup. On bit eight the receive byte is already complete. Probe
five times with spacing five and release on the step following a hit.

The [independent recurrence test](../../test/test_spi_window.py)
checks all reachable delays and all 64 low/high pairs at each bit.
The larger engines can also use LOOP. In `adaptive`, replacing three
counted waits with timed CS waits and direct release makes room to
check three preceding low phases. This keeps the 127-word size and
reduces the worst stationary high halt count from 93 to 52.

## Failures retained

- The [original sweep](../E0091-resident-io/README.md) gave the
  88-word E0072 image a fixed-width range of 7–66. All 252 cuts used
  width 16. At 15 a cut one tick after the first rise releases on
  sample seven. At 66 a cut at the first timeout can take eight.
  A one-tick last high followed by a selected low took 130 public
  samples to halt. Keeping selection after the last fall took 127.
- **False success.** At 66, interrupt `0x69` at tick 1,056 in place of
  the last fall. Hold SCK high for four ticks and idle four. Retry
  `0x96` with widths 16. Both versions release on sample five. The
  old version reports DONE six ticks after interruption and halts one
  tick later. The retry sees a valid but stale `0x69`. The repair
  accepts `0x96`. It also passed a cut at 1,296 on the 81-tick boundary.
  See `model.legacy.public.last_fall` and `model.wide.public.last_fall`
  in the record. The public offset key is `cut-66-1056`.
- The repair checks CS after each DRIVE or SAMPLE and again at poll
  exhaustion. It uses 39 polls per half and 20-count terminal waits.
  One guard with 32 polls still takes seven samples on one release.
  With 40 polls the halt count reaches 94 synchronized samples.
  Alternating widths 6 and 7 misses the MISO window. Fixed 82 stalls.
- A 122-word initial v1 attempt releases at +9 on width 15. The
  `omitted` variant passes the legal-input contract yet reports DONE
  on 13 of 63 erased interior lows. The three revised sampling
  programs report none on those probes. A 128-word `unchecked` exact
  variant accepts a missing final fall. The revised `triple` reports
  STALL there. These probes do not classify every malformed frame.

## What ran

The [controller graph](../../experiments/spi_window/graph.py) closes
under every synchronized CS and SCK pair. It tracks input and output
indices separately from the values. The [peer checker](../../experiments/spi_window/peer.py)
joins equivalent histories at every bit and collects every legal cut
state with its preceding clock level. After the eight-clock gap each
such state must converge to the cold run on the first selected low,
with no interrupted success. The resulting induction includes arbitrary
finite retries. The checker requires eight fresh samples per success.

The [RTL relation](../../experiments/spi_window/shadow.sv) checks PC,
wait and loop state, payload progress, output value and direction, and
the write pulse and received data on unconstrained sampled pins. It
assumes a correctly fetched program and continuously enabled clocks
after reset. Twelve program checks and a second check for `four` on
the reduced engine use induction. An initial unconstrained cover search
timed out at 840 seconds. The replacement guides only the example
generation toward a 16-tick clock or a stationary one. The proofs keep
the pins free. The wrong first graph transition fails at step three.
The supporting address, pin and noninterference checks are included
in the machine record.

| Public replay | Edges per implementation |
|---|---:|
| Production Icarus, Verilator and submitted functional gates | 890,311 |
| E0072 RTL and E0096 repaired gates | 505,174 |
| Reduced E0108 four-class RTL and gates, `exact` and `four` only | 342,254 |

The traces exercise the public loader, enable, two-stage synchronizer,
direction, status and RX readback. Experimental engines and netlists
are identified by their prior hashes. The digital simulation has no
annotated delay. Physical timing, analog behavior, general protocol
compliance and global word optimality remain open.
