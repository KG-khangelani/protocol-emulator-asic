# E0115. I²C with seven operations

20 December 2026 · [G43 contract](../../docs/specs/seven-i2c.md) ·
[Result](result.json) · [Receipts](measurements.json) ·
[Public events](events.jsonl.xz) · [Replay](../../experiments/seven_i2c/README.md) ·
[Decision](../../docs/decisions/0117-seven-i2c.md)

**The original 97-word write plus repeated START and read works
unchanged.** The [E0072 test](../../test/test_pareto_min7_public.py)
checked assembly and length. Its [record](../E0072-isa-pareto-ablation/functional_report.json)
contains a word count for I²C. Here the host loads and reads back
each image through the public interface before execution.

| Transaction | G2 words | Seven-operation words | Shortest low | Shortest high | Shortest cycle | Fastest |
|---|---:|---:|---:|---:|---:|---:|
| Write | 54 | 54 | 5.26 µs | 4.90 µs | 508 clocks | 98.425 kHz |
| Read | 53 | 54 | 5.24 µs | 4.88 µs | 506 clocks | 98.814 kHz |
| Write then read | 96 | 97 | 5.24 µs | 4.88 µs | 506 clocks | 98.814 kHz |

These minima use the 768 unstretched payload tests and a 20 ns
clock. The [G2 wire oracle](../../tools/i2c_oracle.py) measures
complete low/high cycles and spacing between sampling edges.
TX0 holds twice the address plus one for read-only. TX1 holds the
write byte. [Program generation](../../experiments/seven_i2c/cases.py)
takes the E0072 substitution from the historical test and applies it to
each receive site. An [independent translation](../../experiments/seven_i2c/run.py)
checks every word, including relocated branches and the longer loop.

## Public evidence

Icarus and Verilator ran the isolated `minimal_complete_7op` RTL.
Icarus also ran the complete matrix on the [E0096 seven-triple
repair](../E0096-repaired-routes/README.md) with functional cell
and SRAM models. Each run contains 1,183 bus cases and two decoder
probes. **All three runs matched on all 294,352 public event rows**,
including initial observations and terminal holds. The uncompressed
stream has SHA-256
`3a665797f12814e7cd5cd6ac2dc9ba6c3faad1286db5f28140bf014219530e26`.

The loader checks every program byte, then writes both payloads
and flushes the input
synchronizer with two disabled clocks. The target only sees public
edges. Runtime selectors expose state, PC, RX and valid.

| Cases per run | Accept | Reject | What was varied |
|---|---:|---:|---|
| 768 | 768 | 0 | 256 paired payloads for each transaction kind, all 112 ordinary addresses |
| 6 | 6 | 0 | Every supported address or data NACK |
| 380 | 380 | 0 | Five stretch conditions on each of 19 + 19 + 38 clock releases |
| 6 | 0 | 6 | Original G2 rejection controls |
| 23 | 16 | 7 | Response timing, delayed samples, a warm load and premature timeout |

The original 1,160 cases gave 996 OK, six NACK and 152 TIMEOUT
outcomes plus the six intended rejections. The latter include active
high drive, incorrect address, reversed receive order, SDA held on
cleanup, accepting a late clock and a high-phase SDA glitch.
All error categories match the [historical matrix](../E0049-review-council/powered-netlist/i2c-matrix/result.json).

The [replay](../../experiments/seven_i2c/replay.py) also compares the
full event histories. All 353 write traces match their G4 digests
directly. For 352 reads and 455 combined cases, it reverses the
address and WAIT changes, restores the original SCL direction for
one clock and lets the scripted target respond anew to those edges.
Every resulting trace matches its G4 digest. RX, marker values and
their timestamps remain as observed. This reconstruction runs only
after the unchanged oracle checks the actual trace.

## Why the early fall is safe

The high-phase WAIT operand changes from 240 to 239. Let D be the
new DRIVE clock. The old open-drain STEP and the new SAMPLE execute
at D+1. Both programs explicitly pull SCL low with SET at D+2.

| Current TX0 bit | Original fall | Seven-operation fall | SAMPLE relative to new fall | Successful matrix bits |
|---|---:|---:|---:|---:|
| 0 | D+1 | D | +1 clock | 2,894 |
| 1 | D+2 | D+2 | −1 clock | 2,570 |

The [G2 contract](../../docs/specs/p-i2c-controller-100k.md) puts
changes strictly after an edge on a 5 ns grid. A change `r` ticks
after fall F reaches the engine at `F + floor(r/4) + 3` core clocks.
Even at `r = 1` this leaves two clocks between SAMPLE and the first
possible observation of the next change. For a SAMPLE at edge S
the replay takes the last raw bus level strictly before edge S−2.
It assembles those bits and checks the public byte.

For both read programs, address `0x55` exercises both SCL paths.
With target byte `0xaa`, response ticks 1, 2, 3, 4 and 690 pass.
Tick 691 fails the data-valid limit. Delaying SAMPLE by one clock
still works at tick 1. Delaying by two at tick 1 or 3 leaves the
wire byte correct but reads `0xfe` in read-only and `0xff` in the
combined case. Tick 4 restores `0xaa` on both mutated images.
Another test reloads without reset after reading `0x5a`. Payload
loading clears valid, then the combined read returns `0xa5`.
Substituting the stale byte at HALT fails the oracle.

## Clock stretching

The observation deadline is 50,000 core clocks from controller
release. These measurements cover every release, including ACK,
repeated START and STOP preparation.

| Raw high after release in 5 ns ticks | Decision in clocks | Result |
|---:|---:|---|
| 1,001 | 253 | Continue |
| 199,987 | 49,999 | Continue |
| 199,991 | 50,000 | Continue |
| 199,992 | 50,000 | TIMEOUT |
| Held low | 50,000 | TIMEOUT |

Timeout marks and releases one clock after the decision and halts
two clocks after it. Decreasing the timeout operand by one rejects
the last winning observation. Increasing it by one accepts a late
clock. The oracle detects both mistakes.

## Proof scope

- [Decoder comparison](../../experiments/seven_i2c/proof.py)
  proves equality to v1 for arbitrary valid instruction inputs
  with serial words restricted to DRIVE and SAMPLE with the burst
  flag clear. Invalid fetches, pins, payloads, enable and further
  resets are free after the initial synchronous reset. The
  comparison includes prefetch,
  status, receive data and internal state. A separate assertion
  checks the two-register input delay.
- [Program comparison](../../experiments/seven_i2c/align.sv)
  proves both complete receive images against their G2 counterparts.
  Assume correct ROM fetch, one initial reset, continuous enable
  and arbitrary fixed TX0 and TX1. Two synchronizers can see
  unrelated raw pins from the first edge after each receive DRIVE
  through most of the following low wait. They share raw pins
  again before the next release. The proof establishes the PC and
  WAIT relation, identical RX writes and data, marker and halt
  timing, and precisely the SCL enable difference above.
- All three inductions passed at depth five. The bounded cover job
  reached bad fetch, resumption of a paused timed shift and byte
  write at steps 3, 5 and 17. Applying the decoder comparison to
  STEP gives the expected prefetch counterexample at step 2.
  In the separate public probes, both STEP and BURST at PC zero
  yield status `0xe0` with value and direction zero on three
  consecutive enabled clocks.

The proofs compare RTL engines and programs. External transaction
correctness comes from finite bus tests. The payload sweep pairs
values and addresses. It leaves other combinations and unscripted
targets open. Gate simulation exercises the selected repaired netlist
without annotated delays. The ideal digital model omits analog rise
and fall and metastability. The production SRAM profile and previous
evidence remain unchanged.
