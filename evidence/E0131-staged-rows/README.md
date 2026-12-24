# E0131. A byte can cross from scratch to TX0 during capture

20 December 2026 · [B2 contract](../../docs/specs/staged-rows.md) ·
[D133](../../docs/decisions/0133-stage-an-old-byte.md) ·
[Measurements](result.json) · [Driver](../../experiments/staged_rows/run.py)

**On a single enabled edge, B2 can make the old scratch byte
available for transmission and commit a different, updated byte
to RX.** In a direct run the two values were `0x54` and `0x55`.
An immediate SEND uses the former. The change uses the low bit of
the TAKE operand. B1 would fault on these rows. Cover both devices
with explicit IDs and check them before loading.

## Actual engine and store

The [isolated source generator](../../experiments/staged_rows/rtl.py)
adds a write strobe, the connection to TX0 and the new ID. The
synchronizer and dense program store retain the same source bytes as
[B1](../E0124-timed-rows/README.md). The initial generated engine
inherited Verible storage-type and line-length diagnostics. The
updated version uses explicitly typed constants and a wrapped fault
expression. Project Verible, Verilator engine and data-store lint and
generic engine synthesis passed. The isolated comparison is 614 cells
versus 601 on B1. Both engines hold 50 state bits. The data store and
input mux lie outside this count. Compare complete layouts separately.

The [formal checks](../../experiments/staged_rows/proof.py) use
three successful SBY and Z3 inductions. Each checks the solver input
digest, number of properties, actual base and induction logs and
assumptions. The steps are solver depth settings.

| Check | Depth | Assertions | Claim |
|---|---:|---:|---|
| [B1 and B2 together](../../experiments/staged_rows/compatible.sv) | 4 | 4 | Equal engine state, next address and receive writes for arbitrary raw words after a common reset, normalizing STAGE to TAKE on B1 |
| Public top | 6 | 63 | Decode, ownership, TX, RX, two input stages, program metadata, reset, disable and held rows |
| Top with memory observation | 6 | 84 | Adds an arbitrary-address observer to the locked functional SRAM model and checks initialized data and prefetch |

The first proof supplies identical TX inputs to the two engines.
It proves the new strobe predicate independently. In the integrated
proofs the [data checker](../../experiments/staged_rows/data.svh)
predicts both byte destinations from raw instruction bits, the
synchronized pins and the current scratch value. It does not take
the DUT strobes as its specification. In particular, disabled reads
and host writes cannot accidentally stage a byte. A host write to
either TX invalidates RX. An uncommitted internal STAGE preserves
the previous RX value and validity.

## Executed public challenges

All **539,415 edges** matched Icarus and Verilator separately.
[The source](../../experiments/staged_rows/workloads.py) sends all
65,536 low half-words through actual SRAM byte writes. A four-word
program fixes both branch destinations. Each newly enabled row runs
with both all-low and all-high inputs. A live register read on the
operation edge checks TX0. Full PC, RX, validity and ownership are
observed between consecutive edges.

| Low half-word category | Encodings |
|---|---:|
| B1-valid and retained | 50,632 |
| Formerly reserved, now STAGE | 1,024 |
| Still reserved | 13,880 |

The 66,560 attempts issued 32,368 immediate nonterminal transitions,
20,304 waits, eight halts and 13,880 faults. Another 128 cases force
a different old and new bit at every pin and lane for both levels.
A repeating program executes 512 STAGE and immediate SEND pairs
with 1,024 disabled inputs between active operations. Seven explicit
ownership cases test chip reset, pause, both host writes, a load
read, a disabled write and an ordinary dual write.

Each [deliberate alteration](../../experiments/staged_rows/controls.py)
is compiled separately and must fail on the exact first changed
public row on both simulators. Counting edges from zero, taking
scratch too late, omitting the write, writing on a disabled edge
and committing stale RX all failed at 40. Clearing valid on an
uncommitted STAGE failed at 49. A simulator crash or other mismatch
cannot satisfy these controls.

## Replay

Run `python -B -m experiments.staged_rows.run` for the software
replay and byte comparison. Run
`python -B -m experiments.staged_rows.run --out build/b2-fresh --eda --compare`
in the pinned workbench to repeat simulations, deliberate failures,
synthesis and proofs. The program cost, actual conditional retry,
routed gate checks and power or silicon behavior require separate
experiments.
