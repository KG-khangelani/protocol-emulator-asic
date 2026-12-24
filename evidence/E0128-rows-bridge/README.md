# E0128. Every nine-bit decision with a retriable SPI reply on B1

20 December 2026 · [Contract](../../docs/specs/rows-bridge.md) ·
[Decision](../../docs/decisions/0130-share-spi-phase.md) ·
[Results](result.json) · [Driver](../../experiments/rows_service/bridge.py)

**249 rows suffice for any binary decision on 512 serial commands,
followed by either of two independent byte replies.** The machine is
the same [B1](../E0124-timed-rows/README.md) that runs the
[separate training and SPI programs](../E0125-rows-standalone/README.md).
The host sets both replies. The program selects one and retains it
through repeated cuts. DONE identifies a successful transfer. RX valid
alone can describe an earlier or interrupted transfer.

## Why it fits

After a prefix of length d, group together prefixes that make the
same decision on every remaining suffix. A level has at most 2^d
prefixes and at most 2^(2^(n−d)) distinct binary functions. Each
node needs one AT row with two explicit next addresses. Keep levels
distinct for their sample times. The [compiler](../../experiments/rows_service/firmware.py)
and [independent checker](../../experiments/rows_service/certificate.py)
reconstruct the table and the times from relocated words. The
[pressure tables](../../experiments/timed_choice/firmware.py) reach
the layer counts simultaneously.

| Bits | Maximum layer widths | Decisions | Separate guards | Shared guards |
|---|---|---:|---:|---:|
| 8 | 1, 2, 4, 8, 16, 32, 16, 4 | 83 | 201 | 185 |
| 9 | 1, 2, 4, 8, 16, 32, 64, 16, 4 | 147 | 265 | 249 |
| 10 | 1, 2, 4, 8, 16, 32, 64, 128, 16, 4 | 275 | 393 | 377 |

The last line is a count for this layout only. The compiler accepts
eight and nine bits. The actual separated nine-bit source failed
assembly at the 255-row limit. The working image uses two entry
rows, two 45-row handlers and ten common exit and recovery rows in
addition to the decisions. Each handler tests stop and CS, marks
READY, waits for selection, runs eight five-row bits and resolves a
timeout or deselection. The two handlers have different live TX slots.

At synchronized age one of each half the clock selects transmit or
receive. Low leads to SEND on the next clock. High leads to TAKE.
WATCH checks the opposite edge with deselection as a veto. A rising
edge returns to the current phase test and a falling edge advances
to the next bit. This removes sixteen duplicated guards without
changing their clock cost.

## Executed comparisons

Both Icarus and Verilator matched the model and independent peers on
**1,779,061 public clocks each**, including program loading. All
counts below are per backend unless a tool is specified.

* The 9-bit image served 1,024 requests after one load. The second
  pass inverted all 69,120 off-center data ticks. Both passes
  traversed all 512 commands. The 8-bit image also served 1,024
  requests. Both cases include all 512 reply-slot and request pairs.
  READY was at raw tick 172 or 156 respectively, relative to tick
  zero of the start. Additional cases use 8, 434 and 512 clocks per
  cell. All are aligned digital sources.
* The separate 32,768-trial Verilator sweep reproduced the
  [A3 recordings](../E0121-timed-choice/README.md) byte for byte.
  All 30,720 off-center disturbances preserved READY and reply.
  Of the 2,048 center changes, 1,064 changed the selected reply
  and 984 kept it. Moving the first sample one clock early and
  repaying that clock at the next level gave an on-time wrong
  reply for command 1 with tick 23 inverted. It changed `0xa5`
  to `0x3c`.
* The shared schedule survived all 504 cuts across the two arms.
  MISO released on the fourth or fifth raw deselected sample.
  The 256 mixed-width tests exercised every width at each of
  sixteen positions and inverted MOSI everywhere in the data bits
  except high age two. Fixed 7…16 clocks delivered. All fixed
  widths 17…68 reported error.
* The separate 25-row four-pin detector observed all 512 combinations
  of nine inputs at raw ticks 1, 3, 13, 25, 73, 585, 617, 621 and 623.
  It accepted 16 and rejected 496. Its output pulse at tick 626
  repeated on a 630-clock period. One changed selector reversed
  an observed decision.

## Bounds and rejected schedules

Seven inductions passed. Four check repeated service at a 16-clock
serial period with 8 or 9 bits and independent 15…16 or 7…16
half widths. The wider interval gives 10^16 combinations per byte.
The proof varies both live replies, commands, arbitrary off-center
data, cuts and fresh requests. The [peer](../../experiments/rows_service/arm_stream.sv)
fixes idle, gap, parked and trailer timing as encoded there. It
runs the actual engine with assembled words and the RX register on
synchronized inputs. The independent detector proof uses raw inputs
and the synchronizer. The two remaining inductions check release
for arbitrary synchronized histories on the nine-bit image and its
alternative. These formal obligations use the particular pressure
programs. The general table count and checker apply independently.

| Same-size nine-bit handlers | Shared phase | Falling edge only |
|---|---:|---:|
| Required MOSI on shortest bit, zero-based | 17 | 29 |
| Latest release after deselection, synchronized samples | 3 | 4 |
| Stationary selected limit proved, synchronized samples | 20 | 36 |
| Worst raw deselected release in 504 cuts | 5 | 6 |
| Fixed widths delivered among 7…68 | 7…16 | 15…16 |

With `0x69` inverted for the first 18 ticks of each shortest bit,
the shared program reads `0x96` and the later program reads `0x69`.
The latter consumes two 8-clock bits as one and treats the final
deselection as an interruption. A fresh request still works. An
early selection with SCK high takes until raw sample 38 to release.
Choose a program according to the input guarantee.

An early safety induction was inconclusive. The corrected invariant
includes the edge just before the error marker and constrains each
waiting row to its actual duration. Three cover jobs reached steps
444, 711 and 1,167 for retry and both decisions, 199 and 211 for
release, and 629 and 1,259 for detector repetition. Four deliberate
failures reached steps 193 (early serial sample), 211 (release by
19), 212 (falling-only release by 20) and 629 (wrong detector pin).
The 19-sample failure is specific to this full program.

## Reproduction

Run `python -B -m experiments.rows_service.bridge` to rebuild the
model, check the archived sweep and compare all receipt bytes.
In the pinned EDA workbench run
`python -B -m experiments.rows_service.bridge --out build/bridge-fresh --eda --compare`
with a fresh output directory to repeat both simulators, the sweep
and all 14 formal jobs. The separate G54 run compares the public
sequence with routed gates. Timing tolerance of an independent
serial oscillator and physical behavior remain outside this run.
