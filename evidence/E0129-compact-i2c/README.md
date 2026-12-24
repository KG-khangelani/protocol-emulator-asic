# E0129. One combined I²C transfer in 128 rows

20 December 2026 · [Contract](../../docs/specs/compact-i2c.md) ·
[Decision](../../docs/decisions/0131-compact-i2c.md) ·
[Assembly](../../experiments/compact_i2c/combined.asm) ·
[Replay](../../experiments/compact_i2c/README.md)

The compact B1 program uses **128 rows and 1,046 cold load clocks**.
It saves 93 rows and 722 load clocks relative to the
[G55 combined image](../E0127-rows-i2c/README.md). TX0 is twice the
address and TX1 carries the write byte. The entire transfer, including
all cleanup paths, occupies 512 instruction bytes. The hardware still
has its 255-row capacity.

## How the same 34 comparisons serve twice

Let s be scratch on entry to the first numbered comparison, r0.
After j misses, rj compares `(s + j) mod 256` with its count minus
one. A hit clears scratch and dispatches the operation. The operation
then jumps into a suffix of those comparisons. On this second visit
they all miss. Their increments prepare the next s while SCL is low.

- The first address SEND enters r6 with scratch zero. Its 28 misses
  leave 28. The repeated START seeds five instead, so the same SEND
  leaves 33. The two visits dispatch to different continuations.
- The first write-data bit seeds 230 and enters r7. The 27 misses
  wrap scratch to one. Seeding 231 instead selects a receive path
  prematurely and gives only 19 of the expected 38 clock releases.
- After capturing receive bit seven the next entry is 29 or 157.
  The latter hits r4. The former hits r5 one clock later. Both hits
  clear scratch. The r4 path spends its extra clock restoring bit
  seven before both paths capture bit six. Omitting restoration
  turns `0xaa` into `0x2a`.

Once scratch holds an arbitrary longer prefix, the six remaining
capture sites use separate bit indices. Each has a single AT of
246 clocks, used twice. The preceding SCL-low instruction repeats
until the two input registers report its own falling edge. This takes
three additional clocks. The first AT then sees low and releases SCL
on the next clock. After a high observation the same AT sees high
and selects TAKE. Only the final bit commits. Removing the repeated
low instruction shortens a clock to 498 cycles and fails G2.

## Schedule argument

The [checker](../../experiments/compact_i2c/certificate.py) reads the
assembled words and builds actions independently of the assembler's
listing and of the simulator's row model. It checks a separate
schedule, including every SEND slot, bit, open-drain mode and timestamp.
No branch depends on transmitted data. The only SDA branches occur
on ACK falls. Capture data can affect control, so it checks all 256
receive bytes. The two successful dispatch paths cover 128 bytes
each. Each first negative ACK terminates before receive.

Under correct fetch, continuously enabled execution, the
[B1 row specification](../../docs/specs/timed-rows.md) and
[G2 bus premises](../../docs/specs/p-i2c-controller-100k.md), this
symbolic transmit argument covers 112 ordinary addresses × 256 writes
× 256 replies, or 7,340,032 successful payload combinations.
The finite hardware tests use paired values.
The matching [E0124 engine proof](../E0124-timed-rows/README.md)
checks individual row transitions. Its five digital build source
hashes match this experiment.

Every release leads immediately to two UNTILs spanning clocks
1…49,920 and 49,921…50,000. A hit on either last clock wins. Both
hits join at one PC. With raw delay r in 5 ns ticks the extra wait
is `floor(r/4)` clocks over the unstretched three-clock observation.
No outputs or scratch change during the wait. The target must leave
a risen clock high until the controller pulls it low. Thus the same
subsequent edge sequence applies with that time shift, independently
at each release. Without a hit, the second expiry goes directly to
PORT release and then HALT. The checker covers seven static wait
pairs and verifies this exit at 9,274 precommit and 512 postcommit
prefixes across the enumerated paths.

## Wire timing

At 20 ns per core clock the nominal bit period remains 501 clocks,
or 99.8004 kHz. Ordinary low and high now take 250 and 251 clocks.
The shared low path spends 30 clocks selecting and preparing
the next operation, then 7 + 6 + 2 + 204 clocks in delays and one
on SCL release. Those small delays also align high-phase decisions.
The first and second receive prefixes follow different internal paths
with identical wire timings.

| Successful event | G55 clocks | Compact clocks |
|---|---:|---:|
| START | 235 | 235 |
| First SCL rise | 695 | 685 |
| SCL rise before repeated START | 9,713 | 9,705 |
| Repeated START | 9,952 | 9,952 |
| RX commit | 18,668 | 18,668 |
| SCL rise before STOP | 19,430 | 19,424 |
| STOP | 19,633 | 19,633 |
| HALT | 19,869 | 19,869 |

Regular rises move ten clocks earlier. Every ordinary high lasts
`1,004 − (r mod 4)` ticks. The minimum consecutive sampling interval
is 2,001 ticks. The shortest repeated START setup is 985 ticks and
the shortest successful STOP setup is 833. A negative ACK takes
40 more clocks to stop and halt than in G55. The timeout deadline
is unchanged relative to each earlier SCL release.

The SDA changes can also move within a low period. Counting from
each byte's first falling edge, write-address bits start at offsets
1, 2, 5, 6, 7, 8, 9 and 10 clocks from their respective falls.
Write-data offsets are 1 and 12 through 18. The read address uses
1 and 20 through 26. The first two target ACKs get controller
release at offsets 11 and 19. The read-direction bit already leaves
SDA released. The final NACK also leaves SDA released.

The retained [earlier 128-row candidate](../../experiments/compact_i2c/first.hex)
is a model-only timing control. Reads of `0x55` and `0xaa` pass G2
but show 501…564 clocks per bit and HALT at 21,031 and 21,033
clocks. The final schedule eliminates that data-dependent delay.

## Stretch and cleanup bounds

For each of the 199,992 raw delays that allow a synchronized high
by the deadline, the schedule checker subtracts the raw delay
from the additional controller wait. The worst difference is
−3 ticks. Any stretch on the next rise adds to the interval.
The checker also bounds the whole trace, including the post-HALT
observation, for each exit. The following HALT times are in core
clocks. The last column assumes at least one timeout on that path.

| Intended exit | SCL releases | Nominal | Latest completion | Latest timeout |
|---|---:|---:|---:|---:|
| Success | 38 | 19,869 | 1,919,755 | 1,919,315 |
| Address NACK | 10 | 5,683 | 505,653 | 505,173 |
| Data NACK | 19 | 10,192 | 960,135 | 959,655 |
| Read address NACK | 29 | 15,400 | 1,465,313 | 1,464,833 |

The [host tests](../../test/test_compact_i2c.py) reach all eight
extremes in the row model. They also cover 232 combinations of a
NACK location and stretched releases. At one release use raw delay
199,987, 199,991, 199,992 or hold forever. Every other release takes
the last winning delay. The first expiry ends the transfer. At six
stretch lengths, target data setup of 50 ticks passes while 49 ticks
fails. These are additional model checks.

## Public observations

Icarus and Verilator each ran 612 transactions on the B1 RTL. Icarus also
ran them on the [E0126](../E0126-rows-route/README.md) functional gates.
The [unchanged G2 oracle](../../tools/i2c_oracle.py) checked the
observations in each run. All three agree byte for byte on
1,005,068 snapshots including initial and terminal observations.
The unmodified image passed 505 successful transfers, four NACKs
and 85 timeouts. One deliberately shortened image passed on an
unstretched bus. All 17 negative cases failed with the expected
sets of error classes.

- Stretching all 38 releases to the last winning observation
  reached 1,919,755 clocks. The campaign also exercised every
  release around the two waits' handoff and the final deadline.
  Moving the timeout one clock either way failed. Replacing timeout
  PORT with MARK lost a required output enable.
- The shortened image ran a 500-clock cycle. Delaying the first
  raw rise by one to three ticks caused a frequency violation.
  Using SDA in place of SCL for STOP preparation produced a wrong
  outcome. Suppressing the final receive commit lost the byte.
- In 11 transactions without reset the host rewrote all instruction
  bytes and both payloads after an earlier successful receive of
  `0x5a`. For a NACK or a timeout after zero to seven TAKEs, the
  old byte remained visible and invalid. The eighth TAKE exposed
  `0xa5` with valid set on both the warm success and the later
  timeout. Across all primary cases five timeouts have valid set.
  Only a checked OK at HALT authorizes accepting the byte.

The [G55 comparison](../../experiments/compact_i2c/replay.py) uses
572 common accepted cases. All decoded bits, SCL falls and receive
commit times agree. HALT stayed fixed on 493 successes. It moved
40 clocks later on three NACKs and earlier on 76 timeouts, by ten
clocks on 72, eight on two and six on two. Even ignoring timestamps,
449 transfers changed a low-phase pin sequence. These differences
occurred after falls 9, 10 and 18 in 449, 96 and 302 cases
respectively. These counts overlap.

## A limitation of event-triggered readback

The first full model comparison failed. The
[bus adapter](../../experiments/i2c/public_bus.py) reads the full
program counter when GPIO, ordinary status or a target event wakes
it. Ordinary status exposes only five counter bits. In 4,419 model
transitions the only change was a jump of 32 from address 23 or
40 through 46. Those address changes cannot wake the adapter.
The host replay permits those exact omissions with every other
recorded field unchanged. It retains the jump from 94 to 126 on
timeout because execution state also changes.

The separate [selector replay](../../experiments/compact_i2c/selectors.py)
checked eight transactions on Icarus RTL, Verilator RTL and the
[E0126 functional gates](../E0126-rows-route/result.json).
Each compared 310,527 consecutive clocks, including public loading,
and covered all eight jump sites over 62 occurrences. The vector
includes full PC, initialized count, sticky error, RX and valid.
Changing just the expected full PC from 72 to 40 failed at edge
11,718 on Icarus RTL and gates. Normal status and both GPIO bytes
matched on that edge.

The 612-case run checks selector values on observed events, with
device ID, payloads, initialized count and sticky error checked
before and after each transaction. Scratch remains private.
The eight every-clock cases replay fixed bus inputs. Functional
gates use zero delay. No analog compliance, silicon result, smaller
physical memory or minimum row count follows from this experiment.
