# G48. Pricing an arbitrary byte classifier

The [compact compiler](firmware.py) needs at most **250 words** for any
binary function of an aligned, stable command byte. One table requires
all 250 in the grammar below. Reading only the eight centers has a
different price. In the centered grammar, the same table needs **at
least 265 words** for decisions and both service arms alone.

These are bounds on two specified layouts. They leave open other
instruction schedules, alternative retry handlers, active loops that
preserve decision state, cross-phase sharing and additional input or
feedback paths. The [G48 contract](../../docs/specs/byte-reply.md)
defines the external protocol. The bounds concern program space.

## State and timing

Read bits `x0` through `x7` in that order, least significant first.
At depth `d`, fix the low `d` bits to `p`. The residual function on the
unread high bits `h` is

```text
F(d,p)[h] = table[p + 2^d × h].
```

A residual is sensitive to the current bit if its two child functions
differ. Equal residuals at the same depth may share a PC. Different
ones need different continuations because some common remaining input
requires different replies. The decision phase is deterministic, with
the PC as its only live classifier state. No driven outputs, in-flight
shift, active loop, external timing information or hidden state carries
the decision across words. Each PC has a single layer and phase.
There is no reuse of a PC at a different time with compensating delays.
Reserved code and decision words are disjoint.

Both layouts reserve two independent 40-word G32 services. The aligned
layout also reserves four entry words, two stop probes and five framing
failure words. These **91 fixed words** include the post-stop CS check
in each arm. All lengths below count 32-bit instructions.

### Aligned layout

Decisions begin on the first tick of a stable cell. A sensitive node
uses a serial `WAIT_PIN` with timeout `P−1`. A miss consumes all P
ticks and jumps to the next boundary. A match consumes one tick and
falls through to its own timed jump. This second word tests CS low
while CS stays high. It consumes the remaining ticks and jumps to the
selected destination. An insensitive node needs only a timed jump.
The match and miss paths can be exchanged by reversing the serial
predicate. A serial miss always lands at the next boundary. Only a
static timed jump can skip intervening boundaries.

An unshortened transfer to the next cell costs P ticks. The true
outcome has a half-cell WAIT at stop onset. The compact layout omits
the all-zero residuals on two remaining bits, one remaining bit and
the zero outcome's half-cell WAIT. Whenever a child is omitted,
orient the match toward it and go directly to the zero stop probe.
If both children agree, simply take the one static jump. Therefore
every full-cell miss still has a destination.

Taking the first data boundary as time zero, bit `d` starts at `dP`
and the stop probe is due at `8P + P/2`. For a shortened branch the
static timeout is

```text
(8−d)P + P/2 − c − 1
```

where `c` is one after a serial match and zero for a direct static
jump. The last subtraction pays for issuing the WAIT_PIN. The earliest
shortcut is at depth five. Writing `P = 2m` gives the largest timeout
`7m−1`, attained on the all-zero table. Thus `m ≤ floor(65536/7)`
and **P ≤ 18,724**. The endpoints here are even P from 8 through
18,724. The next even period would require 65,540 in that field.

### Universal upper bounds

Through depth five, each layer has at most `2^d` states at two words
each. With two bits left there are four possible children. Their
ordered pairs give 12 sensitive states, each costing two words, and
four diagonal states, each costing one. Omit the all-zero diagonal
to obtain 27. With one bit left, the same calculation on two children
gives five. The explicit control keeps the zero landings and charges
two words for every nonconstant residual, including one insensitive
to its current bit.

| Layout | Depths 0–5 | Depth 6 | Depth 7 | Half-cell waits | Fixed | Total |
|---|---:|---:|---:|---:|---:|---:|
| Compact | 126 | 27 | 5 | 1 | 91 | **250** |
| Explicit | 126 | 30 | 6 | 2 | 91 | **255** |

The explicit pressure program locates a final decision pair beyond
the service and framing code. Its matched transfer executes at PC 254.
It is a deliberate capacity check.

## Why the pressure table needs 250

At depth six, form all 16 ordered child pairs from the four functions
`0`, `1`, `x7` and `!x7`. Four pairs ignore `x6`. At depth five the
[pressure fixture](firmware.py) includes all 12 ordered unequal pairs
of those four insensitive states. The remaining 20 pairs are distinct,
have unequal children and cover all 12 sensitive depth-six states.

The 32 depth-five residuals are distinct and sensitive. If two earlier
prefixes shared a residual, extending both by the same bits through
depth five would duplicate one of the 32. If an earlier residual were
insensitive, its two branches would similarly duplicate a residual.
Consequently the sensitive counts by depth are

```text
1 + 2 + 4 + 8 + 16 + 32 + 12 + 2 = 77.
```

Each sensitive test needs its own serial word and match fallthrough,
for 154 words. Three further boundary costs are unavoidable.

* **Into depth six**, each unequal pair of insensitive children must
  land its miss at one of the two children. Mark every child with
  such a landing. These marks must cover every edge of the complete
  graph on four vertices. At least three marks are needed, since
  two unmarked vertices would leave their edge uncovered.
* **Into depth seven**, the residual `x6` has children constant zero
  and constant one. At least one of those two needs a miss landing.
* **Into the stop cell**, a real `x7` test must land one branch at
  stop onset. Its half-cell delay is still owed.

Each marked child needs a distinct entry because it implements a
different residual at that depth. These entries cannot be charged
to a sensitive test or its match word. They start at a boundary for
an insensitive residual, or for an outcome awaiting the stop midpoint.
This gives `91 + 154 + 3 + 1 + 1 = 250`. The compact construction
attains the lower bound. The proof applies only under the stated
timing and code-sharing rules.

## Midpoint-only exclusion

In the centered grammar each sensitive bit uses one zero-timeout
serial test at its center. Both continuations start on the very next
tick in fresh RUN control. Match falls through to the next PC.
Each continuation requires at least one delay word before the next
center. Delay words may be shared at the same phase. The two retry
arms retain their disjoint 80 words. There is no overlap between
tests and delays, no other serial observations during a decision cell,
and no live loop or writable state to distinguish two visits to a PC.

At a layer with `s` sensitive tests there must be at least `s`
different first delay PCs because their match fallthrough addresses
are distinct. Also, if the tests lead to `r` distinct sensitive child
residuals, the first delay PC must distinguish those children.
Identical control on the following tick, with equal time left, would
make the resulting future behavior identical. The two counts may
overlap. Charge only `max(s,r)`. For the pressure table this gives

```text
center tests      1  2  4   8  16  32  12  2     77
first delays      2  4  8  16  32  32  12  2    108
```

The total is at least `77 + 108 + 80 = 265` before any separate
entry or failure code. A general ISA impossibility remains open.

The aligned implementation itself has a simple counterexample to
midpoint-only sampling. For the pressure table, `0x20` selects TX1.
Raise only the first synchronized tick of bit zero. The predicate
matches immediately and the static CS jump ignores the remaining
ticks of that cell. Execution now follows `0x21` and selects TX0.
All eight midpoint samples are unchanged. The earlier table similarly
changes from `0x04` to `0x05` with the opposite reply change.

## Independent checks

[bounds.py](bounds.py) groups direct table-index projections without
using the compiler's residual builder. It enumerates the small vertex
covers, prices both packings and checks every command path from raw
words. It uses no assembly labels or schedule. The fixed service
blocks are checked against their independent encodings. The earlier
seed-1729 example costs 241 compact or 247 explicit words. Its
aligned floor is 238, so this example leaves room for improvement.

```sh
python -B -c "import json; from experiments.byte_reply.bounds import audit; print(json.dumps(audit(), indent=2))"
python -B test/test_byte_bounds.py -v
```

The finite checks cover A1 and A2, both packings, the pressure,
earlier, zero and one tables, and periods 8, 16, 434 and 18,724.
That is 64 images and 16,384 decoded command paths, including both
possible issue costs on shortcuts. These checks complement the
universal counting argument. Engine timing, public pins, retry
behavior and physical tests require separate evidence.
