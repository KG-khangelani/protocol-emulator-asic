# G47 · Physical comparison of the dense program store

[Contract](../../docs/specs/dense-store.md) · [Measurements](../../evidence/E0119-dense-route/README.md) · [Source generator](../dense_store/rtl.py)

The experiment installs the same ordered first-write store under
two existing controllers. The full engine uses experimental ID `0xa1`.
The E0072 seven-class engine uses `0xa2`. Neither ID belongs to the
production profile. All routed sources stay in `build/`.

## Inspect the archived measurements

Run from the repository root with Python 3.11 or later.

```sh
python -B tools/production_sram.py
python -B -m experiments.dense_route.price
python -B test/test_dense_route.py
```

[Price](price.py) reconstructs E0092 and E0096, checks every retained
attempt and requires byte equality with `result.json`. Tests alter
state maps, DEF connectivity, branch loads, design rules, timing reports
and solver transcripts. These commands require no containers. The
full physical tools and solvers run only in a fresh rebuild.

## Generate the layouts

Use the [existing local images and PDK](../routed_pareto/REPRODUCE.md#prepare-a-full-rebuild).
Host Python invokes Docker with pulls disabled and networking off.
The [launcher](route.py) names the exact local workbench image ID.
The pinned LibreLane image receives the PDK volume read-only and can
write only its own isolated directory. Keep each output directory
fresh. On Windows place `TEMP` and `TMP` on the build drive.

The launcher first uses the E0114 staging path, then overwrites **all
five** Verilog inputs with the shared generator output. It verifies
those files, the unchanged SRAM black box, the configuration and the
production lock. Each attempt runs separate Verilator lint. Use the
same hardware and tool settings for both engines.

```sh
r=build/routed_pareto
h=build/dense
python -Bu -m experiments.dense_route.route --kind full --out "$r/dense-full-a"
```

The first command exits nonzero on the archived setup. Preserve the
complete run, including its failing metrics. Check the failing pins
in `src/runs/routed/*-openroad-stapostpnr/*/checks.rpt`. An incomplete
run or a tool error cannot stand in for the completed electrical
failure. Continue one route at a time.

```sh
python -Bu -m experiments.dense_route.route --kind full --plan branches --out "$r/dense-full-b"
python -Bu -m experiments.dense_route.route --kind seven --out "$r/dense-seven-a"
```

The original A2 route also reports a measured failure. Preserve the
paths and the nominal SPEF. Then run the read-data repair.

```sh
python -Bu -m experiments.dense_route.route --kind seven --plan read --out "$r/dense-seven-b"
```

The native buffer stage uses nine SRAM inputs. Each repair runs the
same stages through that checkpoint. The A1 plan adds local drivers
for the write masks, memory enable and high address bit. It splits
distant loads on eight-load logic nets with a rounded half-perimeter
of at least 400 µm, using placed instance origins. This heuristic
includes the two branches where antenna insertion broke the limit.
For A2, add a local driver to each SRAM read wire exceeding 0.035 pF
in the first nominal extraction. That selection heuristic excludes
the pin capacitance used in STA. Only bit 29 exceeded the actual limit.
Hard-coded load names tie the repair to a particular placement.
A different implementation needs a new measurement and review.

## Compare every completed layout

The failed layout also receives a logic check. A proof on that
netlist is diagnostic. Only a passing physical result can be selected.

```sh
python -Bu -m experiments.dense_route.proof "$r/dense-full-a/full" --out "$h/diagnose-full-plain"
python -Bu -m experiments.dense_route.proof "$r/dense-full-b/full" --out "$h/proof-full"
python -Bu -m experiments.dense_route.proof "$r/dense-seven-a/seven" --out "$h/diagnose-seven-plain"
python -Bu -m experiments.dense_route.proof "$r/dense-seven-b/seven" --out "$h/proof-seven"
```

[Proof](proof.py) reads the actual staged RTL and final netlist.
E0077 constructs cell equations from the pinned typical Liberty
library, then uses Yosys `equiv_make`, one-step induction and
`equiv_simple`. The separate SAT miter uses the same cell models.
It exposes the SRAM boundary, instruments every visible flip-flop Q
and compares two independently flattened machines without `equiv_make`.

* Force one active synchronous reset edge from independently arbitrary
  defined initial states. Check both the matched state and an all-zero
  reset. On A2, separately prove that the omitted period bits remain
  zero from any state satisfying this invariant.
* Under the resulting state relation, prove equality of all 24 public
  output bits and all 154 inputs to the SRAM, including clock, masks,
  test controls and address. Prove preservation across an arbitrary
  step. All external input pins and the 32 bits returned by the SRAM
  are shared. The proof covers enabled and disabled cycles.
* Demand a reachable post-reset state. Replace one inverter reached
  through buffers from `ui_in[7]` with a buffer. Require both unproven
  equivalence points and a concrete output discrepancy immediately
  after reset. [Development](../../evidence/E0119-dense-route/development.json)
  preserves the earlier probe where the first inverter in netlist
  order could not produce that immediate witness.

### Check the slow setup path

The slowest A1 setup report starts at SRAM `A_DOUT[26]` and ends
at `A_WEN`. The [dependence check](influence.py) compares two copies
of the same instrumented gate system. It fixes their current Q bits
and external inputs to common arbitrary values while varying the two
32-bit memory responses independently. Prove equality of `A_WEN`
and `A_MEN`. Whenever a write is enabled also prove equality of the
address, data and mask. Address during a read can depend on the
instruction being returned.

For a positive control, reset both machines, write the first word
through the lane containing the slow launch bit, then request that
byte. On the read response inject a difference in that bit alone.
The two models must still have equal Q bits, write controls and
active output enables. On A1 the injected bit 26 gives `0x04` and
`0x00` on readback. The deliberately corrupted return value checks that a
memory input really can propagate. This is a settled Boolean property.
Keep the physical path in STA, including its full setup requirement.

## Collect and verify

```sh
python -Bu -m experiments.dense_route.price --out "$h/capture" --verification "$h" \
  --attempt full plain "$r/dense-full-a" \
  --attempt full branches "$r/dense-full-b" \
  --attempt seven plain "$r/dense-seven-a" \
  --attempt seven read "$r/dense-seven-b"
python -B -m experiments.dense_route.price --check "$h/capture"
```

[Physical capture](physical.py) reopens solver-independent measurements.
[Interconnect](interconnect.py) checks every native cell, signal and
clock net. Remove filler and recorded antenna diodes from the comparison,
then collapse only the added branch buffers. Every original cell and
connection must reappear. [Reports](reports.py) verifies the analysis
inputs against the final file hashes. It reads each corner's worst
setup and hold path alongside slack summaries. The audit checks the
exact three Liberty paths in each timing log. The fast corner uses
−40 °C standard cells and I/O with a −55 °C SRAM model. KLayout checks
the final GDS using the main deck with recommendations disabled. Netgen compares
the powered netlist with Magic's DEF extraction.

Keep all run directories until the capture passes. The compact records
retain hashes, measured reports and proof receipts. A new build can
vary in file hashes and placement. Compare behavior and measurements
before drawing conclusions. Public functional simulation is recorded
separately in [the gate replay](../../evidence/E0119-dense-route/gates.json).
