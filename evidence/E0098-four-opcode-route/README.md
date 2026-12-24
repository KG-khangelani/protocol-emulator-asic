# E0098. Physical cost of both minimal SPI instruction sets

20 December 2026 · [G25](../../docs/specs/four-operations.md) · [G28](../../docs/specs/split-five-cost.md) · [D101](../../docs/decisions/0101-route-both-minima.md) · [Record](result.json) · [Full rebuild](../../experiments/routed_pareto/REPRODUCE.md)

**The two working controllers differ by only 32.6 µm² of standard
cells.** The four-class set samples early. The five-class set can
separate sample time from drive time. Both use the same nine native
SRAM buffers, 49,488.5 µm² memory and 8×4 outline as the reference.
The measured 0.06% gap gives little reason to prefer the smaller
instruction set on physical grounds. Each point comes from one
routed implementation.

| Controller | FFs | Standard cells µm² | Cells + SRAM µm² | Wire µm | Worst setup / hold slack ns |
|---|---:|---:|---:|---:|---:|
| Submitted | 353 | 61,294.1 | 110,782.6 | 226,973 | [E0092](../E0092-routed-controls/README.md) |
| Five-class GPIO | 298 | 47,281.4 | 96,769.9 | 160,318 | [E0092](../E0092-routed-controls/README.md) |
| Four including SHIFT_STEP | 334 | 54,007.4 | 103,495.9 | 168,966 | 4.605 / 0.118 |
| Five including DRIVE and SAMPLE | 321 | 53,974.8 | 103,463.3 | 164,226 | 5.405 / 0.121 |

The GPIO reference costs 6,693.4 µm² less than the split target and
has the same class count. It cannot transmit a runtime-dependent
reply under fixed external inputs. The count does not price the data path.

## All measured attempts

| Capture | Extra buffers | Standard cells µm² | Worst slew / cap / fanout counts | Outcome |
|---|---:|---:|---|---|
| [Four, plain](four-plain.json.gz) | 0 | 53,983.8 | 1 / 0 / 0 | Slow slew at address bit 7 |
| [Four, address](four-address.json.gz) | 1 | 53,998.4 | 0 / 0 / 1 | Antenna diode gave `_4797_/X` a ninth load |
| [Four, east](four-east.json.gz) | 2 | 54,007.4 | 0 / 0 / 0 | Six eastern loads moved to one buffer |
| [Split, plain](split5-plain.json.gz) | 0 | 53,773.4 | 32 / 1 / 0 | Write mask slew and DOUT31 capacitance |
| [Split, mask](split5-mask.json.gz) | 9 | 53,974.8 | 0 / 0 / 0 | Eight groups of four mask inputs and one read driver |

Each repair consumed the same native OpenDB checkpoint as its own
plain predecessor. The [audit](../../experiments/four_op/price.py)
checks staged engine, actual buffer loads, settings and outputs, reads
the individual violating pins, and reconciles all three nominal
extraction corners. Both selected designs passed the measured route,
KLayout DRC, LVS, antenna, rail, connectivity, annotation, clock and
electrical checks with a 20 ns clock constraint. Magic DRC and
KLayout XOR were disabled. These are experimental layouts.

## Three independent comparisons

1. **Instruction projection.** Compare all issued words against
   production with unsupported classes mapped to an invalid operation.
   [E0097](../E0097-four-opcode-controller/README.md) establishes the
   four-class projection. The [split proof](../../experiments/four_op/split.py)
   passed induction. Its control re-enabled a broader shift decoder.
   On `0xbd600000` it advanced prefetch to 1 while the reference held 0
   at step 2. This reserved encoding exercises an unintended alias.
2. **RTL against gates.** The first Yosys comparisons left 138 of
   488 and 41 of 491 points open. Dropping an RTL simplification still
   left 91 open on four. Inspecting state exposed zero registers that
   synthesis had retained. [SAT lemmas](../../experiments/four_op/invariants.py)
   established reset and preservation of those bits on the actual gate
   design before any substitution. Rechecking proved 488/488 and
   491/491 points. A deliberately altered inverter left 349 points
   unproved on each. In a [second check](../../experiments/four_op/lockstep.py)
   with no constant substitution, the reset relation paired all
   334 and 321 routed state bits with RTL state. Each step compares
   24 public outputs and 154 SRAM inputs for arbitrary common 32-bit
   read data. Each control changed SRAM write enable. SRAM internals
   are outside this proof.
3. **Public pins.** Functional gates matched 356,510 clocks on four,
   covering event, SPI, serial and unsupported-word traces. Both split
   RTL and its routed gates matched 974,568 clocks each. That includes
   [split](../E0099-subset-frontier/README.md), [guarded and
   last](../E0100-spi-aperture/README.md), [tight and negative
   controls](../E0103-spi-deadline/README.md). Gate replay has no delays.

Run `python -B -m experiments.four_op.price` to reconstruct the audit
from the compressed captures. [E0108](../E0108-constant-state/README.md)
prices the state that remained constant.
