# G36 · The routed cost of constant state

[Contract](../../docs/specs/constant-state.md) · [Reference layouts](../routed_pareto/REPRODUCE.md) · [Engine edits](engine.py) · [Paired measurements](price.py)

How much does removing unreachable state save once the design is routed
again? The first four-operation layout retained 25 register bits that
always read zero after reset. The split-phase controller needs a live
delay bit. Compare each controller to its own decoder-only reference
with its instruction set, loader, SRAM, pin timing and die unchanged.

## Check the register edits

Both generated engines give the original loop flag, endpoints and
remaining count constant-zero values. The four-operation design also
fixes the entire shift period at zero. The split engine keeps
`delayed_sample` as bit zero of that period, including across a disabled
clock. All 16 status bits remain visible to the engine comparison.
Only staged files under `build/` change.

Run at the repository root with Python 3.11 or newer. The host tests
check the generated source, interface mapping, proof obligations and
negative controls.

```sh
python -B tools/production_sram.py
python -B test/test_trimmed.py
python -B test/test_trimmed_price.py
python -B test/test_lockstep.py
```

For the remaining commands, use the [full rebuild setup](../routed_pareto/REPRODUCE.md#prepare-a-full-rebuild)
in one Bash session. It defines `wb` for the Linux workbench, `r` for
`build/routed_pareto` and `pdk` for the functional models. Host Python
launches the route and equivalence containers. Give each run a fresh
output directory.

## Prove the change at the engine boundary

```sh
wb experiments.trimmed.projection --out build/trimmed-projection
```

The [paired monitor](pair.sv) applies one synchronous reset and then
allows arbitrary raw instructions, validity, sampled pins, both payloads,
reset and enable. It compares the eight-bit prefetch address, 128 other
output bits and 11 internal bits, including receive data while the
write strobe is low. The [proof runner](projection.py) requires
induction, reachable examples and a control that changes the next
fetch. The examples exercise invalid fetch, a paused wait and a result
write.

| Design | Proof depth | Cover steps | Control held at zero | First fetch mismatch |
|---|---:|---|---|---:|
| `four` | 4 | 3, 4, 9 | `wait_timeout_skip` | 3 |
| `split5` | 4 | 3, 5, 17 | `delayed_sample` | 5 |

Keep the complete proof tree. During collection the reader checks the
reference, candidate, control and monitor hashes in the individual
jobs against `projection.json`.

## Route each implementation

Run the commands individually. A measured violation returns a nonzero
exit status. Check the reason and keep the results of each failed
attempt before proceeding. An incomplete run gives no measurement.
The two `plain` runs, `data31` and `wide` fail on electrical limits.

```sh
python -Bu -m experiments.trimmed.route --design four --out "$r/trim-four-a"
python -Bu -m experiments.trimmed.route --design four --plan address --out "$r/trim-four-b"
python -Bu -m experiments.trimmed.route --design split5 --out "$r/trim-split-a"
python -Bu -m experiments.trimmed.route --design split5 --plan data31 --out "$r/trim-split-b"
python -Bu -m experiments.trimmed.route --design split5 --plan wide --out "$r/trim-split-c"
python -Bu -m experiments.trimmed.route --design split5 --plan write23 --out "$r/trim-split-d"
```

The [launcher](route.py)
checks the original engine hash before replacing the disposable copy.
Keep every completed attempt and its `src/runs/routed` tree. Inspect
the native three-corner timing and electrical reports, final metrics,
power checks and nine-buffer SRAM audit using the [same measurement
rules](../routed_pareto/REPRODUCE.md#read-the-measurements) as E0098.
Only routes with `PASS_MEASURED_CHECKS` proceed to logic verification.

## Compare each passing layout to its staged RTL

Use the same four vector directories as E0098. The [reference
commands](../routed_pareto/REPRODUCE.md) generate `build/four-full`,
`build/front-full`, `build/aperture-full` and `build/deadline-full`.
The path assignments identify the two designs that passed the measured checks.

```sh
f="$r/trim-four-b/four"
t="$r/trim-split-d/split5"

python -Bu -m experiments.four_op.qualify "$f" --trimmed --out build/trim/equiv-verified-four
python -Bu -m experiments.four_op.qualify "$t" --trimmed --out build/trim/equiv-verified-split5
python -Bu -m experiments.four_op.lockstep "$f" --trimmed \
  --models build/trim/equiv-verified-four --out build/trim/step-four
python -Bu -m experiments.four_op.lockstep "$t" --trimmed \
  --models build/trim/equiv-verified-split5 --out build/trim/step-split5

wb experiments.four_op.qualify "$f" --trimmed --out build/trim/gates-four \
  --vectors build/four-full --pdk-root "$pdk"
wb experiments.four_op.qualify "$t" --trimmed --out build/trim/gates-split5 \
  --vectors build/front-full --extra build/aperture-full \
  --deadline build/deadline-full --pdk-root "$pdk"
```

- [Yosys equivalence](../four_op/qualify.py) compares the full staged
  system to its own netlist with the SRAM at a common boundary. Require
  all points proved and sensitivity to an inverter-to-buffer substitution.
- [Direct SAT](../four_op/lockstep.py) reads both flattened circuits,
  checks the positive-edge clock and accounts for every state bit.
  Starting with independent arbitrary defined states, it requires a
  single reset edge to clear every bit on both sides. Matching states
  must stay matched and agree on all public outputs and SRAM inputs
  for arbitrary common inputs, including SRAM read data. Any remaining
  RTL-only phase flags need a separate zero-preservation proof. The
  split comparison must pair `delayed_sample` as live state. The
  inverter control must produce a concrete post-reset pin difference.
- Icarus replays the four E0097 traces on the `four` gates. The
  `split5` RTL and gates each replay `split`, `guarded`, `last`, `tight`
  and `controls`. The reader requires matching vectors and edge counts
  across the paired implementations. These are functional simulations
  without delay annotation.

## Collect and recheck the paired measurements

The collector first reconstructs `evidence/E0098-four-opcode-route/result.json`
and requires `PASS_MINIMUM_ROUTES`. Supply one `--attempt` per registered
plan, including failed routes. Each argument ends at the parent of the
engine directory. Collection
requires exactly one verified passing route per design.

```sh
python -Bu -m experiments.trimmed.price --out build/e108 \
  --projection build/trimmed-projection --verification build/trim \
  --attempt four plain "$r/trim-four-a" --attempt four address "$r/trim-four-b" \
  --attempt split5 plain "$r/trim-split-a" --attempt split5 data31 "$r/trim-split-b" \
  --attempt split5 wide "$r/trim-split-c" --attempt split5 write23 "$r/trim-split-d"
python -B -m experiments.trimmed.price --check build/e108
python -B tools/production_sram.py
```

With a retained E0108 capture, `python -B -m experiments.trimmed.price`
checks the compact evidence offline. The expected status is
`PASS_CONSTANT_STATE`. Deltas equal trimmed minus reference. Standard
cells and cells plus the fixed SRAM have separate percentage changes.
Check the direction of wire-length and corner-slack changes independently.
This experiment prices two implementations on a fixed floorplan.
It leaves smaller circuits and other placements open.
