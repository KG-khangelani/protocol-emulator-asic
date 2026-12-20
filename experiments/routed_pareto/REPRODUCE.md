# Reproduce the routed controller comparisons

| Goal | Staged engine | Record |
|---|---|---|
| [G18](../../docs/specs/resident-io.md) | Five-operation GPIO floor | [E0092](../../evidence/E0092-routed-controls/README.md) |
| [G23](../../docs/specs/route-repairs.md) | Seven operations and extended `WAIT_PIN` | [E0096](../../evidence/E0096-repaired-routes/README.md) |
| [G25](../../docs/specs/four-operations.md) | Four operations including `SHIFT_STEP` | [E0098](../../evidence/E0098-four-opcode-route/README.md), `four` |
| [G28](../../docs/specs/split-five-cost.md) | Five operations including `DRIVE` and `SAMPLE` | [E0098](../../evidence/E0098-four-opcode-route/README.md), `split5` |
| [G36](../../docs/specs/constant-state.md) | Both designs with proved constant state removed | [E0108](../../evidence/E0108-constant-state/README.md), [six reroutes](../trimmed/README.md) |

## Check retained results offline

Run from the repository root with Python 3.11 or newer. Use the checked-in
evidence, including the E0047 submission ZIP. The last command requires
both the E0098 and E0108 captures.

```sh
python -B tools/production_sram.py
python -B test/test_routed_quality.py
python -B test/test_route_closures.py
python -B test/test_minimum_routes.py
python -B test/test_lockstep.py
python -B -m experiments.routed_pareto.audit_routes
python -B -m experiments.routed_pareto.closures
python -B -m experiments.four_op.price
python -B -m experiments.trimmed.price
```

The readers reconstruct each `result.json` and require byte equality.
They hash the production profile and recorded inputs, decompress the
attempts, recheck the measurements and bind the recorded proofs and
replays to their designs. E0092 independently reads the G4 package
`evidence/E0047-g4-submission-candidate/ci-43543626249/14094913228.zip`.
The compact records contain digests of the large files. Rehashing those
files, running a solver or replaying a netlist requires the local inputs
below.

## Prepare a full rebuild

Run the following examples in a single Bash session on the Docker host.
Keep existing runs intact by using a fresh worktree or new paths. Each
`--out` directory under `build/` must be new. The original G18 launcher
can reuse completed metrics and can replace an incomplete variant tree.
Use plain paths without spaces, symlinks or shell metacharacters inside
the worktree.

- Use Linux containers, the [locked workbench](../../tools/workbench/README.md)
  and [LibreLane image](../silicon_characterization/analyze_v010.py)
  `ghcr.io/librelane/librelane@sha256:b4f7c1e0f99a5d5b419571277a3e93bac37ea22eb7e4af3787d59927b73067c5`.
  The route launchers mount the populated Docker volume
  `protocol-emulator-g1-pdk-89d42ee6` read-only at `/pdk`. It must contain
  `ciel/ihp-sg13/versions/89d42ee6d2fd9b50b86a1aada6fee6673c3e6008/ihp-sg13cmos5l`.
- Run route and equivalence commands with **host Python**. They invoke
  Docker themselves. [Equivalence](../formal_eqy/run_eqy.py) uses
  LibreLane to read the typical Liberty equations, then runs Yosys in
  `protocol-emulator-asic-workbench:2026-07-29`. Each proof shares an
  SRAM black box across the staged RTL and its routed netlist. Replacing
  one inverter with a buffer must leave unproven points.
- The `wb` function below runs Linux tools inside the workbench, including
  Icarus, Verilator and SymbiYosys. Functional replay uses three hashed
  cell files under `build/local-gl/pdk` and the checked SRAM models.
  Skip setup and the model download if those exact inputs already exist.

```sh
bash tools/workbench.sh Setup
python -B evidence/E0049-review-council/panel-c/fetch_pdk_models.py \
  --out build/local-gl/pdk/ihp-sg13cmos5l/libs.ref

wb() {
  docker run --rm --init --network none --user "$(id -u):$(id -g)" \
    --env HOME=/tmp --mount "type=bind,source=$PWD,target=/workspace" \
    --workdir /workspace protocol-emulator-asic-workbench:2026-07-29 \
    python -Bu -m "$@"
}
r=build/routed_pareto
pdk=build/local-gl/pdk
nl=src/runs/routed/final/nl/tt_um_khangelani_protocol_emulator.nl.v
gpio=gpio_only_5op_floor
seven=minimal_complete_7op
extended=council_non_abort_waitpin
archives=/path/to/original/E0075/build/routed_pareto
```

Set `archives` to the parent of the original `$seven` and `$extended`
run trees. E0092 capture requires their staged sources, reports and
layout files. E0096 can additionally verify their original OpenDB files
with `--archives`. A new route can differ from the historical digests.
Keep any such measurements separate.

All experiments use the E0043 8×4 DEF, the 256×32 SRAM, 20 ns clock and
Metal4 routing ceiling. The [stager](run_routed_pareto.py) copies inputs
to `$r/<attempt>/<engine>`. Check `librelane_stdout.log` there and
`src/runs/routed/final/metrics.json` before moving to the next attempt.
Run each command separately. Expected electrical failures return nonzero
after a complete route. A tool crash or missing final metrics leaves an
incomplete run.

## G18 · GPIO floor

```sh
python -Bu experiments/routed_pareto/run_routed_pareto.py \
  --variants "$gpio" --work-dir "$r/resident" --evidence-dir build/resident-route
python -Bu -m experiments.routed_pareto.repair "$gpio" --out "$r/repair-gpio"
python -Bu -m experiments.routed_pareto.repair "$gpio" --out "$r/pin-gpio" --pin-buffers
python -Bu -m experiments.routed_pareto.repair "$gpio" --out "$r/wide-gpio" --wide
```

The initial layout and the post-global-route resizer with 25% margins
each failed one slew and five capacitance checks. Six targeted buffers
cleared those pins and left read bit 26 over its limit. The passing
eleven-buffer plan drives `A_DIN[23]` and isolates the ten read wires
above 40 fF in the initial SPEF. The library checks include pin loading.

Generate the [E0091 vectors](../resident_io/README.md#reproduce) once.
The model tier supplies the same public traces for G18 and G23. Check
the initial and final GPIO routes on events and serial decisions.

```sh
python -Bu -m experiments.resident_io.run --out build/resident-all-b --compare
python -Bu -m experiments.routed_pareto.equivalence "$r/resident/$gpio" --out build/equiv-floor
python -Bu -m experiments.routed_pareto.equivalence "$r/wide-gpio/$gpio" --out build/equiv-clean
wb experiments.routed_pareto.replay_resident --netlist "$r/resident/$gpio/$nl" \
  --vectors build/resident-all-b --pdk-root "$pdk" --out build/replay-floor
wb experiments.routed_pareto.replay_resident --netlist "$r/wide-gpio/$gpio/$nl" \
  --vectors build/resident-all-b --pdk-root "$pdk" --out build/replay-clean
python -Bu -m experiments.routed_pareto.audit_routes --archives "$archives" --out build/controls-v1
```

## G23 · Repaired seven-operation and extended machines

```sh
python -Bu -m experiments.routed_pareto.close seven --out "$r/rebalance-seven-b"
python -Bu -m experiments.routed_pareto.close seven-pair --out "$r/rebalance-seven-c"
python -Bu -m experiments.routed_pareto.close seven-triple --out "$r/rebalance-seven-d"
python -Bu -m experiments.routed_pareto.close extended --out "$r/rebalance-extended-b"
```

The first two completed seven-operation routes failed fanout on
`_3661_/X` and `_5130_/X` respectively. Detailed routing added a diode
after global antenna repair found no violations. The third plan kept
both fixes and split the new branch. The extension took 21 buffers.
The [plan definitions](close.py) give the exact sinks and coordinates.
Earlier jobs with a Tcl name collision stopped before completion.

Use the complete [E0095 digital run](../line_rate/README.md#reproduce)
including its GPIO netlist and timing report. The generated
`build/rate-full/result.json` must match the E0095 digest for capture.
The timing report below concerns the submitted block. The byte replay
feeds UIO 1 back directly, a tick late or stuck low. The frame replay
uses no feedback. Both gate models run the GPIO frame. Only the extension
runs the compact and slot frames.

```sh
wb experiments.line_rate.run --out build/rate-full --pdk-root "$pdk" \
  --timing evidence/E0095-manchester-pipeline/timing \
  --gpio-netlist "$r/wide-gpio/$gpio/$nl" --compare
cmp build/rate-full/result.json evidence/E0095-manchester-pipeline/result.json
s="$r/rebalance-seven-d/$seven"
e="$r/rebalance-extended-b/$extended"
python -Bu -m experiments.routed_pareto.equivalence "$s" --out build/equiv-seven
python -Bu -m experiments.routed_pareto.equivalence "$e" --out build/equiv-extended
wb experiments.routed_pareto.check_closed "$s" --vectors build/resident-all-b \
  --rates build/rate-full --pdk-root "$pdk" --out build/closed-seven
wb experiments.routed_pareto.check_closed "$e" --vectors build/resident-all-b \
  --rates build/rate-full --pdk-root "$pdk" --out build/closed-extended
python -Bu -m experiments.routed_pareto.closures --out build/e96 --archives "$archives"
python -B -m experiments.routed_pareto.closures --check build/e96
```

## G25 and G28 · Minimum operation sets

The [four-operation engine](../four_op/subset.py) keeps `SET`, `WAIT_PIN`,
`SHIFT_STEP` and `HALT`. The [split engine](../four_op/split.py) replaces
`SHIFT_STEP` with `DRIVE` and `SAMPLE`. Both projection proofs compare
the staged decoder with v1 presented with illegal words for unsupported
operations. The alias and retained-operation controls must fail at step 2.

```sh
wb experiments.four_op.run --out build/four-full --pdk-root "$pdk" --compare
wb experiments.subset_frontier.run --out build/front-full --pdk-root "$pdk" --compare
wb experiments.spi_aperture.run --out build/aperture-full --pdk-root "$pdk" --compare
wb experiments.spi_deadline.run --out build/deadline-full --pdk-root "$pdk" --compare
wb experiments.four_op.split --out build/split-proof

python -Bu -m experiments.four_op.route --design four --plan plain --out "$r/four-a"
python -Bu -m experiments.four_op.route --design four --plan address --out "$r/four-b"
python -Bu -m experiments.four_op.route --design four --plan east --out "$r/four-c"
python -Bu -m experiments.four_op.route --design split5 --plan plain --out "$r/split-a"
python -Bu -m experiments.four_op.route --design split5 --plan mask --out "$r/split-b"
```

The first four-operation route exceeded the slow slew limit at
`A_ADDR[7]`. Buffering it cleared slew, then `_4797_/X` acquired a ninth
load. The `east` plan adds one more buffer for six eastern sinks. The
initial split route exceeded capacitance on `A_DOUT[31]` and slow slew
on all 32 mask pins. The [mask plan](../four_op/route.py) buffers the
read net and eight groups of four mask pins.

Use the following qualification commands only for passing routes.
`split-b` is the provisional split candidate. Include every completed
attempt in the capture, including failures. Run `qualify` on the host
first to produce `cells.v` and `mutant.v` for the direct comparison.

```sh
f="$r/four-c/four"
t="$r/split-b/split5"
python -Bu -m experiments.four_op.qualify "$f" --out build/equiv-verified-four
python -Bu -m experiments.four_op.qualify "$t" --out build/equiv-verified-split5
python -Bu -m experiments.four_op.lockstep "$f" \
  --models build/equiv-verified-four --out build/step-four
python -Bu -m experiments.four_op.lockstep "$t" \
  --models build/equiv-verified-split5 --out build/step-split5
wb experiments.four_op.qualify "$f" --out build/gates-four \
  --vectors build/four-full --pdk-root "$pdk"
wb experiments.four_op.qualify "$t" --out build/gates-split5 \
  --vectors build/front-full --extra build/aperture-full \
  --deadline build/deadline-full --pdk-root "$pdk"
python -Bu -m experiments.four_op.price --out build/e98 \
  --attempt four plain "$r/four-a" --attempt four address "$r/four-b" \
  --attempt four east "$r/four-c" --attempt split5 plain "$r/split-a" \
  --attempt split5 mask "$r/split-b"
python -B -m experiments.four_op.price --check build/e98
python -B tools/production_sram.py
```

### How to interpret the four-operation proof

The `four-c` route used 54,007.4 µm² of standard cells, 334 sequential
cells and 168,966 µm of routed wire. Its worst setup and hold slacks
were +4.6051 and +0.1184 ns. The first E0077-style comparison proved
350 of 488 points. The 138 unresolved points remain recorded as
`INCONCLUSIVE`. The RTL optimization had removed registers retained
by the routed implementation.

1. [invariants.py](../four_op/invariants.py) proves that reset clears
   the loop flag, eight remaining-count bits and 16 period bits. It
   proves that any following edge preserves their zero values. Applying
   those 25 facts to the gate model allowed Yosys to prove all 488
   points with 21 register alias pairings. The same procedure left
   349 points unproven after an inverter was replaced by a buffer.
2. [lockstep.py](../four_op/lockstep.py) independently reads flattened
   JSON for both circuits, exposes the Q bits and builds a common-input
   comparison without substituting constants. It matched every routed
   bit to an RTL bit. The 344 RTL bits include ten extra zero bits for
   merged loop endpoints and the phase flags. Direct SAT established
   the relation after one reset edge from arbitrary independent defined
   states. It proved preservation of the zero bits, a matching next
   state and equality of all 24 public outputs and 154 SRAM inputs
   under any shared 32-bit SRAM read data. A separate witness reached
   a matching state with reset released and enable asserted. The
   inverter control changed `A_WEN` in that first post-reset frame.

The full comparison requires `PASS_MINIMUM_ROUTES`. The four-operation
gates matched 356,510 public clocks from [E0097](../../evidence/E0097-four-opcode-controller/README.md)
across SPI, events, UART and rejection of unsupported instructions.
The split replay requires `split`, `guarded`, `last`, `tight` and `controls`
on both isolated RTL and gates. Omitting later traces only supports
`PASS_BASE_MINIMUM_ROUTES`. The [G36 experiment](../trimmed/README.md)
tests the effect of removing the constant state in a new layout.

## Read the measurements

The audit commands use [quality.py](quality.py) on native `final/metrics.json` and
`*-openroad-stapostpnr/<corner>/checks.rpt`. The three corners use
nominal extraction with slow 1.08 V at 125 °C, typical 1.20 V at 25 °C
and fast 1.32 V at −40 °C. Missing or nonfinite values fail the audit.
Each aggregate violation count must equal the worst corner. Slew,
capacitance and fanout totals must match individual
violating pins and their reported margins. Check setup and hold slack,
route and KLayout DRC, LVS, antenna, final rail connectivity and filtered
unannotated nets. The G4 reference uses its archived Magic DRC metric.

The E0096, E0098 and [E0108](../trimmed/README.md) collectors also verify the resolved constraints, hash
the OpenDB files before and after the nine native SRAM input buffers,
and check that any experimental step consumes the audited output.
The readers record SHA-256 identities for final netlist, SDC, nominal
SPEF, DEF and GDS. Inspect `capture_sha256` on canonical decoded JSON.
Gzip container bytes can differ.

The experimental flow disables Magic DRC and KLayout XOR. Only the
extension runs lint. Functional gate replay has no SDF delays. A
20 ns timing check cannot establish pad timing, feedback delay, maximum
silicon frequency, foundry signoff or shuttle acceptance. The area and
wiring comparisons describe these layouts at fixed die and SRAM size.
