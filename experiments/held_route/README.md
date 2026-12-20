# G42 · A routed five-class engine with a preserving WAIT_PIN

[Contract](../../docs/specs/held-route.md) · [Results](../../evidence/E0114-held-route/README.md) · [Comparison layouts](../trimmed/README.md)

The [generator](engine.py) starts at the SHA-checked E0072
`council_non_abort_waitpin`. Remove the immediate wait, burst,
drive and sample operations. Keep the explicit bit-21 exclusion on
SHIFT_STEP. Otherwise the constant burst decoder would turn a serial
word with the burst flag and a zero period into a legal step. Keep the
full loop state and the extended WAIT_PIN timeout semantics.
Only disposable designs under `build/` use this encoding.

## Check the retained records

Use Python 3.11 or newer from the repository root.

```sh
python -B tools/production_sram.py
python -B test/test_held_route.py
python -B -m experiments.held_route.price
```

The last command rebuilds the comparison from the archived measurements,
checks both prior layout campaigns and requires byte equality with the
recorded JSON. It checks the stored solver conclusions and witness
values. To execute the tools again, follow the steps below.

## Rebuild from source

Use the [routed workbench setup](../routed_pareto/REPRODUCE.md#prepare-a-full-rebuild)
in one Bash session. It defines `wb` for Linux tools, `r` for the route
root and `pdk` for the hashed functional cell models. Use fresh output
paths for each run. Host Python starts Docker for the layout, E0077
comparison and direct SAT runs.

```sh
h=build/held
d="$r/hold-five-b/hold5"
wb experiments.held_route.projection --out "$h/proof-d"
python -Bu -m experiments.held_route.route --out "$r/hold-five-b"
```

The [monitor](pair.sv) forces the first synchronous reset. All later
words, validity, reset, enable, sampled pins and transmit payloads are
free. Compare the 8-bit fetch address, 128 other output bits and 11
internal bits including wait destination and phase state. Test the two
edits separately.

1. Feed the full E0072 reference each allowed instruction unchanged.
   Replace each rejected word on the reference side with a reserved
   HALT encoding. Preserve the order bit and RX index so the unstroked
   receive bus must also agree. Assert that the reduced decoder faults
   on rejected RUN issues. Prove that its period stays zero.
2. Give the reduced decoder and its constant-period implementation
   identical arbitrary words. Prove equality again, including all 16
   period bits. Exercise the final design directly against the first
   reference for covers and deliberate faults.

[Projection](projection.py) also runs separate full-top Verilator
lint. [Receipts](receipts.py) checks the simulator version, source
copies, SBY configuration, executed Yosys scripts, proof outcomes
and exact event predicates in the VCDs. Keep the raw proof tree.

The [launcher](route.py) uses the `no_phase` staging path for the
matched E0108 configuration. It substitutes the generated engine and
checks all production locks. Keep the complete run directory. This
comparison uses the standard nine SRAM buffers with no extra buffer
plan. Inspect the [measurement requirements](../routed_pareto/REPRODUCE.md#read-the-measurements)
before proceeding with a fresh layout.

## Compare the netlist twice

```sh
python -Bu -m experiments.held_route.qualify "$d" --out "$h/equiv-verified-hold5"
python -Bu -m experiments.held_route.lockstep "$d" \
  --models "$h/equiv-verified-hold5" --out "$h/step-hold5"
```

The first check uses E0077 `equiv_make`. The [second](lockstep.py)
uses a separate flattened miter without `equiv_make` and matches every
Q bit by a shared name. Its inventory is the 309 live four-class
bits plus two loop addresses, a remaining count and an active bit.
Every residual RTL-only phase flag needs a zero invariant. Arbitrary
independent initial states must join after one reset. Prove every
registered bit zero at reset, one-step preservation, public outputs and
all memory inputs, with common free 32-bit SRAM read data. Require a
reachable joined state and a pin difference for the same single inverter
replacement used by the first check. Both use the same cell equations.

## Replay the public load and SPI transactions

Regenerate the model vectors using the earlier digital records. If
`build/E0112-full` and `build/E0113-full` already contain the verified
vectors, skip the first two commands.

```sh
python -Bu -m experiments.spi_window.run --out build/E0112-full --compare
python -Bu -m experiments.spi_ceiling.run --out build/E0113-full --compare
wb experiments.held_route.qualify "$d" --out "$h/gates-hold5" \
  --pdk-root "$pdk" --window build/E0112-full --ceiling build/E0113-full
wb experiments.held_route.boundary "$d" --pdk-root "$pdk" --out "$h/boundary-hold5"
python -Bu -m experiments.held_route.price --route "$d" --out "$h/capture" \
  --verification "$h" --proof "$h/proof-d"
python -B -m experiments.held_route.price --check "$h/capture"
```

The [replay](qualify.py) checks every vector digest before and after
simulation. It uses the E0091 public pin bench for both staged RTL and
routed gates. Four E0112 programs use split phases and are excluded.
The deliberate controls must reproduce the earlier observations,
including the failed protocol outcomes.

The extra [decoder probes](boundary.py) reuse the public loading
transaction, then specify the expected pin values directly. The 31
rejected words include every single reserved bit in a manual step and
a full E0072 burst with period 16,384. Test each as word zero and after
seven legal steps. Check the PC, sticky fault, preserved outputs, TX
registers and absence of an RX commit. Eight successful transfers vary
order, payload and output mode. Four more programs compare ordinary and
preserving branches on both immediate and delayed timeouts in a loop.

[Capture](price.py) checks the raw proof and simulation files before
retaining compact records. [Physical checks](physical.py) compare
slack and total negative slack with the individual STA reports, match
unannotated drivers to open clock load outputs, and reconcile diode
insertions with the routed netlist. Run-specific digests can change on
a new execution. Compare the measured quantities, commands, controls
and source identities with the archived campaign.
