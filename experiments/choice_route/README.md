# G50 · Physical price of a timed choice

The [A3 contract](../../docs/specs/timed-choice.md) introduces one instruction
for an input decision on the last clock of a delay. Compare the complete
A3 system with the corresponding [A2 system](../dense_route/README.md).
Both use the same ordered SRAM loader, 8×4 outline and 20 ns clock target.
Only the engine and the top-level ID change in the five generated sources.
The [measurement record](../../evidence/E0122-choice-route/README.md) gives
the results and [D124](../../docs/decisions/0124-choice-route.md) sets the scope.

## Offline replay

Run from the repository root in Python 3.11 or later.

```sh
python -B tools/production_sram.py
python -B -m experiments.choice_route.price
python -B test/test_choice_route.py
python -B -m experiments.choice_gates.run
```

[Price](price.py) reconstructs E0119, reads the E0121 formal receipt and
checks the sources at both ends. It rebuilds each physical and solver row
from a compact archive and compares the resulting bytes with `result.json`.
The tests deliberately damage branch selection, pin checks, state maps,
cell geometry, monitor registers and solver results. These commands do
not run Docker or regenerate a routed netlist. Verifying a compact record
requires the retained observations. Recreating the observations requires
the physical tools.

The final command checks the separate [public gate replay](../choice_gates/run.py).
It ties the G49 public input sequence to the selected G50 netlist.

## Fresh run

Use the same [local Docker setup](../routed_pareto/REPRODUCE.md#prepare-a-full-rebuild)
and [E0119 rebuild](../dense_route/README.md) for the original and repaired
A2 layouts. On Windows point `TEMP` and `TMP` at the build drive. The A3
launcher binds just the fresh route directory and the read-only PDK volume
to the pinned LibreLane image. Its four-CPU quota and 6 GiB limit apply to
the container. The OpenROAD configuration still names eight threads. The
solvers use a separate pinned workbench and one CPU per call. No pull or
network access is needed.

```sh
r=build/routed_pareto
h=build/choice_route
python -Bu -m experiments.choice_route.route --out "$r/choice-a"
```

The archived plain run **exits nonzero** after the completed flow reports
electrical violations. Confirm `a3/route.json` has a zero tool return code
and inspect `a3/src/runs/routed/*-openroad-stapostpnr/*/checks.rpt`.
Keep the original directory. A tool crash, incomplete run or missing
metric does not count as a completed failing layout.

```sh
python -Bu -m experiments.choice_route.route --plan relief --out "$r/choice-b"
python -Bu -m experiments.choice_route.proof "$r/choice-a/a3" --out "$h/proof-plain"
python -Bu -m experiments.choice_route.proof "$r/choice-b/a3" --out "$h/proof-relief"
python -Bu -m experiments.choice_route.price --out "$h/capture" \
  --attempt plain "$r/choice-a" --attempt relief "$r/choice-b" \
  --verification "$h" --a2-plain "$r/dense-seven-a/seven" \
  --a2-closed "$r/dense-seven-b/seven"
python -B -m experiments.choice_route.price --check "$h/capture"
```

Always use fresh paths. Direct capture also queries the pinned Liberty
and LEF files, the first detailed route and the four final timing views.
Preserve `drt-run-0` for the plain A3. The archived layout names include
placement-specific cell and pin names. A changed route can need a different
experiment. Compare measurement fields and all handoff hashes on a fresh
build. Timestamps, runtime diagnostics and path-dependent solver scripts
can change archive hashes.

## Choosing loads to split

[Relief](relief.py) takes three independent decisions on the original
layout. It freezes the loads and candidate coordinates before the next
place and route. The trials share the same native checkpoint after the
nine SRAM input buffers. All edits happen in a separate inserted step
before detailed routing.

1. Examine eight-load signal nets internal to the standard cells. An
   extra diode consumes a ninth load. Use the first detailed ODB before
   the detailed antenna repair, which still includes the global diode
   pass. OpenROAD `check_antennas -verbose` reports area ratios per
   pin and layer. Ignore a zero required ratio. For each net, take the
   maximum of the reported partial or cumulative ratio divided by its
   positive limit. Split nets reaching **40%** of a limit. For each
   possible group of two through six sinks, put a tentative site halfway
   from the driver's placed origin to the coordinatewise median of the
   group's origins. Minimize the larger new bounding-box half-perimeter,
   then their sum, then distance from four sinks and finally the sink
   names. This tests 238 groups per selected net. Legalization may move
   the inserted buffer.
2. Follow the A2 threshold of 0.035 pF **wire** capacitance, excluding
   pin loads. Place a size-eight buffer close to each selected SRAM data
   output and move the original sinks behind it. Recheck each wire on
   the new SPEF. The actual capacitance rule in STA includes pin loads.
3. Split mask bytes 0, 2 and 3 into four-bit groups. Byte 1 already
   has separate drivers in the native layout. Add a buffer on data
   input 9 and on memory enable. This includes prevention as well as
   repairs to the observed violations. All inserted area is charged.

The thresholds are heuristics for one placement. The analysis checks
the load names and buffer sizes, collapses the added branches, removes
physical-only cells and compares the resulting signal and clock
connectivity with the native DEF. It requires the same native ODB and
connectivity across retries. The overhead does not estimate a minimum
possible buffer count.

## Separate measurements and falsifiers

[Area](area.py) counts cells in the mapped Verilog and checks Yosys's
typical Liberty sum. It independently multiplies the per-type counts by
the LEF rectangle areas. For the final layout it applies those same
LEF dimensions to the Netgen top device multiplicities and checks
OpenROAD's rounded area. Between each plain layout and its retry, the
complete count difference must be exactly the added buffer sizes and
the net change in antenna diodes. Physical fill and decoupling cells are excluded,
antenna diodes are charged and SRAM area is reported separately. The
geometry calculation uses integer square nanometres and retains only
derived area tables. [Timing](timing.py) directly rereads the netlist,
SDC and nominal SPEF in standalone OpenSTA, without path exceptions.
It requires the same worst setup and hold slacks at all three corners,
checks worst electrical values and identifies the slow setup endpoint.
This rerun uses the same models and STA engine as the physical flow.

[Proof](proof.py) repeats [E0119's logic checks](../dense_route/README.md#compare-every-completed-layout)
on **both** A3 netlists, including the mode-inverter corruption, reset,
matched state, omitted zero period bits, public outputs and SRAM inputs.
Varying the two returned words tests independence of write control and
includes a positive readback witness. The two proof methods share the
functional cell models. The SRAM storage array itself is a cut point.

[Endpoint](endpoint.py) asks a separate question about the memory data
path. From equal state and public pins, let the two 32-bit memory
responses differ arbitrarily. Prove that the next `store.read_present`
in each gate copy equals reset released, no write and address below
`initialized_count`. Their next bits differ exactly when reset is
released and the addresses lie on opposite sides of that boundary.
Each seven-frame witness writes a zero word and appends the high byte
of word 1. It publishes length two, runs PC 0, and supplies the
corresponding word at PC 1 with equal Q vectors. One version advances
past the initialized range. In the bit-24 pair the other starts a
delayed choice. In the bit-27 pair the second program jumps to zero
after testing another pin. The checks include the actual write masks,
data, addresses, common state and next validity bits. These deliberately
test out-of-range fall-through on a cut-memory model. An endpoint dependency does
not identify every sensitizable gate arc or justify a timing exception.
The [first monitor attempt](../../evidence/E0122-choice-route/development.json)
failed when the solver skipped an unlowered sequential process. The
corrected check requires all three monitor registers and rejects warnings.
