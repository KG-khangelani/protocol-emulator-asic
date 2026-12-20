# E0096. Repairing the seven-operation and extended routes

20 December 2026 · [G23 contract](../../docs/specs/route-repairs.md) · [Measurements](result.json) · [Full rebuild](../../experiments/routed_pareto/REPRODUCE.md)

**Both repaired designs passed the measured checks at 20 ns.** Three extra
buffers brought the seven-operation machine to 57,805.0 µm² of standard
cells, 5.69% below the submission. The extended machine used 21 extra
buffers and reached 64,933.7 µm², 5.94% above the
submission. Including the common 49,488.5 µm² SRAM changes those differences
to −3.15% and +3.29%. Both retain the 1,724.16 × 710.64 µm 8×4 die.

## What changed on each route

[E0092](../E0092-routed-controls/README.md) found that each of four
overloaded drivers in the original [E0075](../E0075-routed-cmos5l-pareto/README.md)
layouts drove eight logic loads and one antenna diode. The fanout limit
stayed at eight. Every diode counted.

The seven-operation engine omits `SHIFT_STEP` and `SHIFT_BURST`.
The extended engine keeps all nine classes and adds a shift-preserving
`WAIT_PIN` branch at encoding `[25:24] = 11`. Both retain their original
[E0072](../E0072-isa-pareto-ablation/pareto_report.json) engine hashes.

| Route | Extra buffers | Sequential cells | Standard cells µm² | Wire µm | Worst slew / cap / fanout counts |
|---|---:|---:|---:|---:|---:|
| Submitted reference | 0 | 353 | 61,294.1 | 226,973 | 0 / 0 / 0 |
| Original seven | 0 | 337 | 57,766.9 | 199,243 | 0 / 0 / 1 |
| [seven](seven.json.gz) | 1 | 337 | 57,781.4 | 199,043 | 0 / 0 / 1 |
| [seven-pair](seven-pair.json.gz) | 2 | 337 | 57,795.9 | 199,032 | 0 / 0 / 1 |
| [seven-triple](seven-triple.json.gz) | 3 | 337 | 57,805.0 | 199,073 | 0 / 0 / 0 |
| Original extended | 0 | 353 | 64,529.1 | 257,217 | 31 / 3 / 3 |
| [extended](extended.json.gz) | 21 | 353 | 64,933.7 | 257,865 | 0 / 0 / 0 |

Each count is the maximum across corners. Extra buffers exclude the nine
original SRAM input buffers and the flow's automatic repairs. The
[plans](../../experiments/routed_pareto/close.py) act immediately after
the audited SRAM step. Every completed attempt matched its original
global-routing and post-buffer OpenDB hashes through that step.

1. On the seven-operation design, isolating the long branch from
   `_5557_/X` to `_5561_/A` cleared the original violation. Global antenna
   repair found none. Detailed routing then inserted a diode on
   `_3661_/X`, taking it to nine loads at all three corners.
2. A second buffer isolated two western sinks on that net. Detailed
   routing added a diode on `_5130_/X`, again reaching nine.
3. Isolating its eastern branch to `_5252_/A` cleared the last violation.
   Neither antenna stage inserted a diode on this route.
4. On the extension, four buffers split logic branches, including the
   three original fanout offenders. Three drove SRAM address bit 7 and
   data inputs 19 and 23. Six isolated read bits 0, 1, 3, 4, 19 and 31.
   Eight drove the write mask in groups of four. The two diodes inserted
   during global repair remained in the final netlist.

Earlier staging attempts stopped when a Tcl helper shadowed `split`.
The [corrected helper](../../experiments/routed_pareto/rebalance.tcl)
uses `e96_split`. The table covers every completed repair route.

## Timing and layout

| Native post-route corner | Seven setup / hold ns | Extended setup / hold ns |
|---|---:|---:|
| Slow, 1.08 V, 125 °C | +6.1817 / +0.6214 | +4.5686 / +0.6610 |
| Typical, 1.20 V, 25 °C | +9.6686 / +0.2997 | +9.6693 / +0.3159 |
| Fast, 1.32 V, −40 °C | +10.3873 / +0.1161 | +10.4105 / +0.1237 |

Both selected layouts had zero setup, hold, slew, capacitance, fanout,
route DRC, KLayout DRC, LVS, final antenna and power-grid violations.
There were 34 and 35 unannotated nets respectively before filtering and
zero after filtering. Initial PDN generation reported `PSM-0069` on
both rails. After the SRAM bridges, the dedicated connectivity check
and the IR report each confirmed connected VPWR and VGND.

## Did the behavior survive?

Yosys compared each selected netlist with its own staged RTL, using
the same SRAM black box and 21 register alias pairings. It proved all
516 points on seven and all 532 on extended. Replacing one inverter
with a buffer left 180 and 390 points unproven respectively.

Both functional gate simulations matched 865,356 public event, UART
and SPI clocks from [E0091](../E0091-resident-io/README.md). A separate
331-case SPI comparison matched the original observations on both RTL
and gates. It used TX0 `0xa5`, request `0x69` and a complemented request
on retry. The fixed sweep covered half-periods of 7 through 68 ticks.

| Program | Fixed widths delivered | Uneven widths | Worst abort release | Worst selected stall to halt |
|---|---|---|---:|---:|
| Seven, 34 words | 15 and 16 | Stall | 6 ticks | 22 ticks |
| Extended, 88 words | 7 through 66 | Delivered | 6 ticks | 72 ticks |

Both passed 252 abort-and-retry and 16 stall cases. Other fixed widths
ended in a stall. The observations apply to these programs and peer
schedules.

[E0095](../E0095-manchester-pipeline/README.md) contributed another
388,788 gate clocks on seven and 1,996,414 on extended. Both replayed
the byte cases and GPIO frame. Extended also replayed the compact and
slot frames. The byte bench feeds UIO 1 back to its input. Its delayed
and stuck-low controls each decoded only one of 256 bytes correctly.
Reproducing those failures checks the feedback assumption. Frame
playback uses no feedback.

## Verify the record

From the repository root with Python 3.11 or newer, run

```sh
python -B test/test_route_closures.py
python -B -m experiments.routed_pareto.closures
```

The [reader](../../experiments/routed_pareto/closures.py) checks the
production profile, prior inputs, four compressed captures, native
connectivity records, pin reports, solver tallies and replay receipts.
It rebuilds `result.json` byte for byte. Checking the original OpenDB
files requires the local run trees. Repeating the proofs and simulations
requires the [full tools](../../experiments/routed_pareto/REPRODUCE.md).

Magic DRC and KLayout XOR were disabled. Lint was enabled only for the
extension. Gate replay was functional, with no delay annotation. No
60 MHz timing analysis of these repairs, pad or feedback timing,
fabricated measurements, shuttle acceptance or area optimum is claimed.
The production inputs and submission remain unchanged.
