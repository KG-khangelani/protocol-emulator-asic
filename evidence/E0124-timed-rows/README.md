# E0124. Timed rows under an arbitrary program and a real SRAM model

20 December 2026 · [Specification](../../docs/specs/timed-rows.md)
· [Decision](../../docs/decisions/0126-test-timed-rows.md)
· [Record](result.json) · [Experiment](../../experiments/timed_rows/run.py)

## Engine cost

Every row identifies its own successor. The SRAM address stays
fixed while the engine counts. This removes a saved instruction and
the need to increment the program counter. The [engine](../../experiments/timed_rows/engine.v)
has 8 address bits, 2 state bits, 16 counter bits, 16 pin bits and
an 8-bit scratch register. The existing loader, memory, synchronizer
and data registers are outside this count.

| Isolated engine | Generic cells | Flip-flops | Limitation |
|---|---:|---:|---|
| A3 | 1,752 | 112 | Existing reference with timed choice |
| B1 before PORT | 558 | 50 | Cannot assert two low outputs at once from reset |
| B1 with PORT | 601 | 50 | Explicit bit positions and shared scratch |

The first engine is regenerated and checked against its original file
hash. All three use the same Yosys command and port boundary at the
engine level. The engine interfaces reflect their different state.
B1 passed Verilator lint with all warnings enabled. These figures
exclude the remainder of the chip. They provide no IHP area or
frequency estimate.

## Direct checks

- Icarus and Verilator each executed 159,744 four-edge trials.
  Reset, a nonzero scratch preload and a port preload precede each
  raw test. The 65,536 low half-words include 50,632 valid and 14,904
  reserved patterns. Exercise both input polarities and all four
  outcomes on distinct WATCH pins. Distinct high bytes identify the
  destination. Every case checks the resulting state and public write.
- Verilator timed 4,288 waits through expiry over 67,772,592 active
  edges. Count overlapping encodings separately. The 1,024 long codes
  give 1,020 distinct lengths and the 32 short codes give 30.
- At the full top both simulators ran **114,313 public edges each**.
  The run covers all 1,020 first byte positions, 4,080 reverse patches,
  735 rejected load attempts, address 254, guard address 255, reset or
  load during a wait, a paused last edge of a 65,536-clock timer, and
  all pin and slot choices in both output modes. A paused receive
  commits the assembled byte once. A 256-iteration count leaves it
  readable. The two input synchronizer stages still sample on pause.

## Attempts to falsify

The direct [transition proof](../../experiments/timed_rows/reference.svh)
compares a second next-state calculation with the engine, including an
arbitrary starting state, raw 32-bit row, valid flag, input byte, TX
slots, reset and enable. It covers the entire 50-bit update, target,
write strobe and data on commit. A transition proof does not imply
that every starting state is reachable.

Both integrated jobs start with reset and the functional SRAM model.
One uses its normal interface. The other observes one arbitrary
address and checks its contents through the loader and prefetch.
Each includes the public metadata, synchronized inputs and data-store
contracts. The [hold assertions](../../experiments/timed_rows/hold.svh)
check stable fetch and address, count advancement, disabled holds,
final row destinations, zero drive outside enables and fault release.

The first version of each integrated proof returned UNKNOWN at depth
six. Induction could begin with a reserved AT already waiting, for
example words ending in `07e2` and `4400`. Such a word faults on
issue. Added a proved invariant that a waiting AT has bit 10 clear.
The reset and input assumptions stayed unchanged. The final three
jobs passed base and induction with 4, 59 and 80 assertions. The
[checker](../../experiments/timed_rows/proof.py) pins each compiled
solver model and checks the executed steps.

Each deliberately changed engine failed on both simulators with
the exact predicted first public mismatch. Offsets include loading.

| Mutation | Edge | Observation |
|---|---:|---|
| Commit previous scratch | 40 | `54` instead of `55` hexadecimal |
| Discard an event at expiry | 40 | Went to row 2 instead of 1 |
| Let an event beat a veto | 38 | Went to row 1 instead of 2 |
| Use the PORT value as direction | 30 | Both low status outputs released |
| Advance a disabled wait | 31 | Reached row 1 during pause |
| Lose destination bit 7 | 950 | Went to row 0 instead of 128 |

## Repeat

Run from the repository root in the locked workbench with a fresh
directory under `build/`.

```sh
python -B -m experiments.timed_rows.run
python -B -m experiments.timed_rows.run --out build/b1-check --eda --compare
```

The first reconstructs the digital expectations and checks the
receipt. The second also runs the simulators, mutations, synthesis
and proofs. Omitting `--eda` with an output directory writes model
vectors only. These tests leave protocol timing, physical closure
and the cost of longer programs to G53–G55.
