# G49. A deadline for one synchronized decision

[BRANCH_AT](../../docs/specs/timed-choice.md) repurposes the reserved
WAIT_PIN combination with both bits 25 and 24 set. The tests use
[generated A3](../timed_choice/rtl.py) and [A2](../dense_store/rtl.py)
with the default engine parameters. Production sources stay unchanged.

## Reproduce

Run the compact audit and host tests with Python 3.11 or later from
the repository root.

```sh
python -B -m experiments.choice_formal.run
python -B test/test_choice_formal.py -v
```

For a new proof run, start the [locked workbench](../../tools/workbench)
image `protocol-emulator-asic-workbench:2026-07-29` with networking off,
the repository mounted as working directory, and a fresh output path.
The runs used a limit of three CPUs and 3 GiB of RAM.

```sh
python -Bu -m experiments.choice_formal.run --out build/choice_formal_replay --compare
```

[formal.json](../../evidence/E0121-timed-choice/formal.json) retains
the source identities, normalized solver results, witness observations
and digests of the actual SMT2 models, BTOR models, BTOR witnesses and
Yosys simulation summaries and waveforms. The runner binds that manifest
to the first checked workbench run. `replay_audit(folder)` accepts
either the file or its containing directory and checks the production
lock and recomputed tasks. Given a full output directory, it additionally
checks both copies of every staged source, the proof logs, compiled
property counts, raw artifact hashes and selected VCD bits. The compact
audit alone cannot re-establish the solver results. Use the full command
for that. Raw stages remain under `build/`.

## Four induction tasks

Each task runs SBY with Z3 for a five-step base case and temporal
induction. The first two tasks leave all input pins and initial
engine states unconstrained. Their history properties take effect on
a sampled reset. Both public-top tasks require reset on the first edge
and permit every subsequent input history, including reset, loader
traffic, disabled clocks and arbitrary raw program bytes.

1. [Projection](relation.sv) connects the A2 and A3 engines to common
   inputs. [stage.py](stage.py) exposes all 26 clocked fields, their
   next values and every original output, including prefetch, using
   read-only connections. Both engines have 128 bits of declared
   clocked state and 136 output bits. Starting from equal state,
   every transition outside a new issue or a pending choice has
   identical next state and outputs. A separate invariant keeps both
   states equal from reset until the first enabled, valid new issue
   in RUN. A disabled, invalid or merely visible encoding does not
   end the comparison. The engines may diverge after the new issue.
   The next reset restarts comparison. A3 also advertises its own
   public ID.
2. [The reference clock](monitor.svh) advances on every enabled
   engine edge and wraps modulo 1,024. On issue at time `t` it saves
   the absolute deadline `t + 2(d+1) − 1`, origin PC, outputs, pin,
   level and two destinations. At most 511 clocks remain after
   issue, so the modular distance plus one uniquely specifies the
   countdown. Every 8-bit delay and both targets are unconstrained.
   Before expiry, the PC, output value and enables hold. The selected
   synchronized sample on the last active edge alone chooses the
   next fetch address. A disabled edge holds even at expiry. Reset
   takes precedence. No result is published by issue or waiting.
   Loop, pending phase and partial transfer activity clear on issue.
   The match address temporarily occupies the inactive loop-start
   byte. Expiry clears both destinations. Inactive shift payload
   latches can still contain old bits.
3. The full A3 top uses the original functional vendor SRAM models,
   the same monitor, and [E0118 pin and prefetch checks](../dense_formal/top.svh)
   with the A3 ID. The zero-destination rule also permits a delayed
   match to address zero. [Additional assertions](top.svh) check
   data registers, the two synchronization stages even while paused,
   loader and reset precedence and result inhibition. Prefetch
   predicts the next PC. Every ready PC below length has a valid
   fetch. A missing RUN fetch faults on the next enabled engine edge.
   Address 255 cannot execute.
4. A second integrated proof adds [the arbitrary-address observer](../dense_formal/store.svh).
   The A1, A2 and A3 store bytes must match before instrumentation.
   One read-only port exposes a constant arbitrary index on the
   complete 256 × 32 vendor array. A separate logical word checks
   physical content below count, the zero shadow, patch and append
   rules, registered address, lane and presence, and fetched data.
   Both reset assumptions constrain the same first public edge.

## Directed witnesses

[The two harnesses](directed.py) use BTOR reachability and Yosys
witness replay. [The VCD checker](witness.py) compares every drive,
the observation masks, expected values, and every selected bit at
each sample. It rejects unknown values inside a mask. Sample numbers
are zero-based and refer to the state just before the active edge.

* In the seven-sample engine witness, a two-clock choice sees the
  opcode change and instruction validity drop during a pause and on
  completion. A changed pin still selects the original match address
  255. An invalid next fetch faults.
* [The public sequence](cases.py) uploads 23 words and first captures
  RX `0xff`. At step 135 a 512-clock choice interrupts a live loop
  with seven completed bit pairs and an eighth DRIVE awaiting its
  SAMPLE. The GPIO value and enable remain `0x18` and `0x38`.
  The early synchronized pulse at 143 has no effect. Steps 646 and
  647 pause with one clock left. The raw high at 646 reaches the
  engine at 648 and selects PC 22. Its two-clock choice sees a
  mismatch at expiry and selects PC 255. The guard faults and the
  public reads return the still-valid original RX. A second upload
  exercises equal destinations, a loader read and reset on separate
  expiry attempts, and a valid HALT.

Seven bounded checks intentionally corrupt actual A3 logic. Success
requires the original stimulus through exactly the indicated first
discrepancy and the predicted signal values.

| Fault | Harness and step | Wrong observation |
|---|---|---|
| Prefetch current PC | Engine 1 | PC 0 instead of 1 |
| Read match address from live instruction | Engine 4 | PC 0 instead of 255 |
| Publish pending eighth bit | Public 135 | Result write asserted |
| Leave previous work active | Public 136 | Loop, shift count and prepared phase survive |
| Take the first transient match | Public 143 | PC 22 instead of 20 |
| Count disabled clocks | Public 646 | PC 21 instead of 20 |
| Reverse match and mismatch | Public 648 | PC 21 instead of 22 |

The PC discrepancies in the table are combinational prefetch values.
Directed coverage establishes reachability of those histories. The
unbounded claims come from the separate inductions. This is digital
evidence. It makes no claim about analog input behavior, timing
closure, physical register count or the correctness of a particular
protocol workload.
