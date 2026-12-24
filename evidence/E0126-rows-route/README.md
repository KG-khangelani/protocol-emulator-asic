# E0126. Timed rows on the same SRAM floorplan

20 December 2026 · [Contract](../../docs/specs/timed-rows.md) ·
[D128](../../docs/decisions/0128-rows-route.md) ·
[Rebuild](../../experiments/rows_route/README.md) ·
[Capture](b1-plain.json.gz) · [Result](result.json) ·
[Public gate replay](gates.json)

**B1 cuts standard-cell area by 34.80% and routed wire by 48.79%
against the closed A2.** It keeps the 255-word ordered loader, one
256×32 SRAM, synchronizer, data registers and 8×4 outline. The slow
setup margin improves by 2.526571 ns at a 20 ns constraint. The
first B1 layout passed the measured checks. The offline comparison
returns `PASS_ROWS_ROUTE`.

## Where the area went

| Measure | [A2 seven-class](../E0119-dense-route/README.md) | B1 timed rows |
|---|---:|---:|
| Controller flip-flops | 112 | 50 |
| Complete system flip-flops | 219 | 157 |
| Mapped standard cells | 3,413 | 2,131 |
| Final standard cells | 3,760 | 2,369 |
| Standard-cell area reported by the flow (µm²) | 47,154.4 | 30,745.0 |
| Routed wire (µm) | 196,662 | 100,712 |
| Memory area (µm²) | 49,488.5 | 49,488.5 |
| Die area (µm²) | 1,225,260 | 1,225,260 |

The six B1 controller registers are PC, state, remaining time,
pin value, pin enable and scratch. Explicit successors replace the
incrementing PC path. The waiting row stays in SRAM. Software
manages the shared scratch byte and explicit bit indices. The
other 107 flip-flops include the two input synchronization stages.
Both systems use the same clock and SRAM pin constraints. The figures include all added
buffers and antenna diodes, and exclude physical filler and decoupling
cells. A2 needed five read buffers beyond the nine standard SRAM
input buffers. B1 used just those nine and no antenna diodes.

[Independent accounting](../../experiments/rows_route/measure.py)
uses the placed dimensions from LEF for every cell type. The mapped
counts come from the Yosys netlist and synthesis statistics. The
final counts come from both sides of the Netgen match. As a cross-check,
the synthesis tool's own Liberty areas are 40,815.7974 µm² for A2 and
26,475.8382 µm² for B1. The table uses one consistent LEF basis.

| Contribution in µm² | A2 | B1 | Saved |
|---|---:|---:|---:|
| Registers | 10,728.55 | 7,691.24 | 3,037.31 |
| Other mapped cells | 30,091.82 | 18,788.11 | 11,303.71 |
| Growth from mapping through routing | 6,334.07 | 4,265.65 | 2,068.42 |
| Final | 47,154.44 | 30,745.01 | 16,409.43 |

Removing 62 state bits accounts for about **18.5%** of the cell
savings. Other mapped logic accounts for 68.9%. Growth after mapping
accounts for 12.6%. These comparisons include the B1 PORT correction
and the wrapper change to ID `0xb1`. They price the two whole systems.
They cannot allocate a marginal cost to a particular instruction.
Including the same SRAM cuts the improvement to 16.98%. The die
dimensions did not change.

## Timing and physical checks

| B1 corner | Setup slack (ns) | Hold slack (ns) |
|---|---:|---:|
| Fast, 1.32 V | 10.459010 | 0.119504 |
| Typical, 1.20 V, 25 °C | 9.742582 | 0.307236 |
| Slow, 1.08 V, 125 °C | 5.977272 | 0.644814 |

The fast corner uses −40 °C standard cells and I/O with the −55 °C
SRAM model. All corners use nominal extraction. [Standalone
OpenSTA](../../experiments/choice_route/timing.py) read the same final
netlist, SDC and SPEF. All six worst slacks agree to 0.000001 ns.
There are no setup, hold, slew, fanout or capacitance violations.
Total negative slack is zero. The smallest slew headroom is only
**6.057 ps** at slow SRAM input `A_DIN[30]`. The smallest capacitance
headroom is 10.800 fF at fast output `A_DOUT[29]`. Driver `_1897_/X`
reaches the eight-load limit. These margins merit particular care on
any new placement.

The worst hold path joins the two stages of input synchronizer bit
5 at every corner. This timing check does not measure metastability.
All three unannotated drivers were unused outputs of clock-load
cells. The auditor matched each one to the final netlist. No
partially unannotated or unexplained driver remains.

Detailed routing reported 1,051, 507, 558, 3, 1, 1 and finally zero
violations. The router warned seven times that it skipped
`LEF58_ENCLOSURE` entries lacking `CUTCLASS`. The separate KLayout
main deck checked the final GDS with recommended rules disabled.
All 327 reported categories were clean. Magic extracted from DEF.
Netgen found a unique match with the powered netlist over 2,422 nets,
45 top-level pins and one SRAM. The final clock and signal graph
preserved all 2,417 native nets, including 44 clock nets. Initial rail
connectivity diagnostics preceded SRAM hookup. The SRAM power check
and final IR-drop report both confirmed connected VPWR and VGND.

## Which memory feedback is observable?

The slowest setup path starts at SRAM read bit 12 and ends at
write-enable. Two copies of the gate system with equal current state
and public inputs received arbitrary independent memory responses.
SAT proved equal memory and write enables. On a write the address,
data and mask also agree. As a control, changing only read bit 12
after reset, a write and a registered byte read changed driven UIO
bit 4.

A different question is whether bit 12 can affect the address on a
read. All eight slow address setup reports launch at rising
`A_DOUT[12]` and end at falling address pins. The smallest setup
slack is 9.195322 ns on `A_ADDR[6]`. The
[gate witness](../../experiments/rows_route/feedback.sv) uses the
unaltered final netlist twice with the proof's cell models and
separate synchronous masked memories. It loads two 255-row programs
through the public pins and checks every stored row.

| Fetch | First image | Second image | Two next addresses |
|---|---|---|---|
| Row 1 | `fefe0020` | `fefe1020` | 1 and 254 |
| Row 254 | `01010020` | `01011020` | 254 and 1 |
| Row 1 control | `fefe0020` | `fefe0020` | 1 and 1 |

In the first two trials the first image waits 33 enabled edges
at AT. The second changes only bit 12, selecting a one-edge WATCH
with the same two destinations. All 157 current flip-flop outputs
and the live inputs match. Changing just this returned bit changes **all eight**
next address bits. Reversing the two indices covers the falling
direction on each pin across the two trials. Disabling the engine
holds both addresses at the current row. The public PC records the
one-edge or 33-edge exit and both copies halt. The equal-image
control takes 33 edges in both copies.

This demonstrates a settled Boolean dependency at the endpoints.
It cannot identify the path through reconverging gates, prove its
delay or rule out hazards. Both the write and address paths remain
in timing analysis with no waiver.

## Logic checks and limits

The [proof runner](../../experiments/dense_route/proof.py) compared
the entire generated system with the final gate netlist. E0077
proved 344 equivalence points. A second SAT miter using the
same cell models proved all-zero reset from arbitrary independent
defined states, agreement on all 24 public outputs and 154 SRAM
inputs, and preservation across one arbitrary edge. All 157 state
bits pair directly. The two sides share an unconstrained 32-bit
read response. Replacing an inverter reached from `ui_in[7]` by a
buffer left 133 points unproven and changed SRAM write-enable in a
post-reset witness.

The [public functional tests](gates.json) report workload coverage
separately. A single layout cannot establish a minimum or a maximum
clock rate. This is local digital evidence. It omits Magic DRC,
stream-out XOR, precheck, SDF simulation, analog SRAM behavior,
silicon tests, measured power and production qualification.
