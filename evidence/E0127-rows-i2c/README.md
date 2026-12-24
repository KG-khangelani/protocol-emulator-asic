# E0127. A complete I²C transaction in 221 timed rows

20 December 2026 · [G55 contract](../../docs/specs/rows-i2c.md) ·
[Decision](../../docs/decisions/0129-rows-i2c.md) · [Replay](../../experiments/rows_i2c/README.md) ·
[Result](result.json) · [Receipts](measurements.json) · [Public events](events.jsonl.xz)

**B1 meets the G2 digital bus tests.** Its three images fit the 255-row
store with a common 501-clock bit period. Icarus and Verilator each ran
1,435 transactions on the isolated RTL top, and Icarus repeated them on the
[E0126](../E0126-rows-route/README.md) functional gates. All three produced the same
356,150 snapshots, including each initial and terminal observation.
The independent row-model replay matched all 11,777,737 uncompressed
bytes. The gate run finished on 20 December and was added to the record on
24 December 2026.

| Transaction | B1 rows | Load clocks | SCL releases | Nominal HALT | E0115 HALT |
|---|---:|---:|---:|---:|---:|
| Write | 146 | 1,174 | 19 | 10,152 | 10,293 |
| Read | 146 | 1,174 | 19 | 10,152 | 10,292 |
| Write then read | 221 | 1,768 | 38 | 19,869 | 20,146 |

Load clocks include identification, cold initialization, full byte
readback, both payloads and two disabled flush edges. HALT times are
core clocks from the first PORT on successful, unstretched transfers.
The [G2 oracle](../../tools/i2c_oracle.py) judged the measured bus
before any comparison with a model. The 1,160 original cases gave
996 OK, six NACK and 152 TIMEOUT, with all six expected rejections.
The [E0115](../E0115-seven-i2c/README.md) challenges added 16 accepted
and seven rejected cases. The B1 checks added 240 accepted and 12
rejected cases. All 25 rejections had exactly the expected error classes.

## What the program has to remember

The [combined image](../../experiments/rows_i2c/firmware.py) visits
the same seven address bits, direction clock and ACK twice. Scratch
starts at zero. At the first direction choice, REPEAT tests for two
and increments to one. After a positive ACK it tests for zero and
increments to two. At the next direction choice it matches, resets
to zero and sends the read direction. After the second positive
address ACK it matches zero and takes the receive path. A negative
ACK at any tested boundary jumps to a shared STOP routine. LITERAL
stores the result there, after any receive commit. The final REPEAT
selects the correct marker.

The [binary checker](../../experiments/rows_i2c/certificate.py) follows
all three success paths and all six first-NACK paths under the
[specified B1 semantics](../../docs/specs/timed-rows.md). It checks
every row against a separately generated schedule with symbolic
payload positions. A TAKE makes scratch unknown. The checker rejects
any subsequent REPEAT until a literal replaces it. Every SCL release
must lead to the two checked waits, a common hit destination and an
expiry path directly through PORT to HALT. These are deductions about
the assembled bytes assuming correct fetch and uninterrupted execution.
The HDL runs exercise finite inputs.

## Why 501 clocks

In [G2](../../docs/specs/p-i2c-controller-100k.md), one 20 ns core
period contains four 5 ns ticks. An event on a grid edge is strictly
after that edge. Every complete SCL cycle and every pair of adjacent
sampling rises in a segment must span at least 2,000 ticks.

Take two unstretched sampling rises N core clocks apart. A target can
hold SCL after the preceding fall and release it one, two or three
ticks after the first planned rise. Leave SDA and every other input
unchanged. The sampled inputs are identical, since SCL is already
high before the next core edge. A deterministic clocked controller
with only that feedback cannot move the second release. The worst
interval becomes `4N − 3`, hence **N ≥ 501** for robustness to those
independent stretches. This applies to adjacent unstretched sampling
rises under the stated transport and peer freedom.

The images spend 260 clocks low and 241 high on ordinary nominal
bits, giving **99.8004 kHz**. For a raw release delay r ticks, the
first observed high is `floor(r/4) + 3` core clocks after release.
The high width is `964 − (r mod 4)` ticks. The minimum adjacent-rise
interval is 2,001 ticks. The shortest repeated START and STOP setup
times are 953 and 809 ticks. Shortening each ordinary high by one
clock passes the three unstretched controls. Delays of one through
three ticks on the first rise then give 1,999, 1,998 and 1,997 ticks.
All nine fail `clock_frequency`. The [audit](../../experiments/rows_i2c/replay.py)
checks identical sampled inputs and controller actions within each
short-cycle family.

## Split timeout

UNTIL encodes 49,920 as 390 × 128. Its last miss dispatches an 80-clock
UNTIL on the very next clock. Both final observations can win. The test
covers all 76 dynamic positions at each delay below, including ACK,
repeated START and STOP preparation. The combined image has 29 static
wait pairs because nine are visited twice.

| Raw delay in 5 ns ticks | Decision in clocks | Result |
|---:|---:|---|
| 1,001 | 253 | First wait |
| 199,667 | 49,919 | First wait |
| 199,671 | 49,920 | First wait |
| 199,672 | 49,921 | Second wait |
| 199,987 | 49,999 | Second wait |
| 199,991 | 50,000 | Second wait |
| 199,992 or held low | 50,000 | TIMEOUT |

Timeout releases both bus pins and drives the marker one clock after
expiry, then halts on the next. Moving the deadline one clock either
way fails. Replacing the timeout PORT with MARK loses a required
output enable. [Host tests](../../test/test_rows_i2c.py) also fork a
representative wait at every first-hit clock and exercise all 38
releases together at the last winning delay. That model run halts
at 1,919,755 clocks. The hardware matrix stretches one position at
a time.

## What changed on the wires

All 1,154 accepted historical cases match the E0115 decoded events
after removing timestamps. The untimed pin changes differ in 360
transactions. The comparison partitions pin changes at SCL falls
and checks the high-phase sequence separately.

| Falling edge counted from START | Cases | Low-phase change |
|---|---:|---|
| Write 10 | 96 | The first data bit can pull SDA one clock sooner after address ACK. |
| Write 19 | 232 | STOP preparation pulls SDA one clock later after data ACK. |
| Combined 27 | 128 | The second direction bit leaves SDA released after an odd address. E0115 briefly pulled it low. |

The first 96 are included in the 232. The order of target release
and controller pull can change at an ACK handoff. All changes remain
within the low interval. Nominal START moves from 237 clocks to 235.
Nominal STOP moves from 10,055 to 9,916 for write, from 10,054 to
9,916 for read and from 19,908 to 19,633 for the combined transfer.

## Receive and observation limits

For 683 successful matrix reads the audit reconstructs all 5,464
captured bits from the bus strictly before the edge two clocks before
TAKE. Every TAKE executes one clock before its SCL fall. Only bit zero
commits. Target responses at ticks 1, 2, 3, 4 and 690 pass and 691 fails
the data-valid limit. Moving capture to two clocks after the fall
still reads `0xaa` at tick 1. Moving to three clocks after it reads
`0x55` at tick 1 or 3 and recovers `0xaa` at tick 4. A warm load
leaves an old `0x5a` visible with valid clear until the new `0xa5`
commits. A stale HALT byte and a missing commit both fail the oracle.

E0115 could leave valid set after transmitting. B1 keeps it clear
through 313 successful writes, all six NACKs and 144 timeouts. Among
those timeouts, 116 execute no TAKE and 28 execute one to seven.
The remaining eight time out after a complete receive, with valid
set. TIMEOUT still precludes accepting that byte. Partial captures
are inferred from executed row addresses. Scratch is internal.

The loader reads its error flag twice, after initialization and after
commit. [Bus snapshots](../../experiments/i2c/public_bus.py) record
state, full PC, RX, valid, GPIO and target changes. They omit the
runtime loader-error selector. RX selectors are sampled on public
changes, target events and terminal hold. The model checks predict
stable intervening levels. This experiment does not continuously
probe every selector. It establishes no electrical timing, analog
behavior, general row minimum or production qualification.
