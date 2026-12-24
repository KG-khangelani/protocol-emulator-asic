# E0122. Physical cost of deciding at the end of a delay

20 December 2026 · [G50](../../docs/specs/timed-choice.md) ·
[D124](../../docs/decisions/0124-choice-route.md) ·
[Measurements](result.json) · [Reproduce](../../experiments/choice_route/README.md)

**A3 adds 2,405.9 µm² of standard cells to the closed A2 layout
and keeps all 219 flip-flops.** That is a 5.10% increase in cell
area or 2.49% including the unchanged 49,488.5 µm² SRAM.
Routed wire length increased 20.53%, or 40,376 µm. The register
count alone misses both costs.

[The timed-choice test](../E0121-timed-choice/README.md) fits every
binary function of a nine-bit command, two independent responses,
completion and retry in at most 237 words under its specified layout.
The instruction samples only on the last enabled clock. The physical
run uses those same five generated source files. A2 and A3 differ
only in the engine and the top-level ID. The production files remain
unchanged.

## Compare like with like

Every row uses one ordered 255-word store on the same 256×32 SRAM,
the same macro placement and 8×4 outline, Metal4 ceiling and 20 ns
target. The [A2 results](../E0119-dense-route/README.md) include
all five buffers added to its closed layout. Plain layouts are
diagnostics and have unresolved electrical violations.

| Layout | Flip-flops | Standard cells | Cell area µm² | Wire µm | Setup ns | Hold ns |
|---|---:|---:|---:|---:|---:|---:|
| A2 plain | 219 | 3,755 | 47,036.5 | 196,627 | 3.421528 | 0.121795 |
| A3 plain | 219 | 3,916 | 48,879.9 | 235,186 | 4.979096 | 0.122079 |
| A2 closed | 219 | 3,760 | 47,154.4 | 196,662 | 3.450701 | 0.120048 |
| **A3 closed** | **219** | **3,951** | **49,560.3** | **237,038** | **4.862027** | **0.120557** |
| A1 full, closed | 235 | 4,117 | 51,454.6 | 226,693 | 4.945779 | 0.121573 |

Setup and hold are the worst slacks across corners. The two closed
A2 and A3 layouts meet the maximum fanout of eight exactly. The
smallest slew margins are 76.577 ps and 212.927 ps respectively.
The smallest capacitance margins are 19.968 fF and 21.936 fF. The
larger A3 setup slack in this run does not establish a higher clock
limit. A1 is context for the cost of retaining the original engine.
A3 omits `SHIFT_STEP` and `SHIFT_BURST` and uses 3.68% less cell area
than A1. It also uses more routed wire.

## Account for the area difference

[The independent count](area.json.gz) separates mapped logic from
layout overhead. The mapped standard-cell netlists have 3,413 cells
for A2 and 3,587 for A3. Both have 10,728.5472 µm² of sequential
cells. Typical Liberty areas total 40,815.7974 and 42,907.6494 µm².
One used cell, `sg13cmos5l_a22oi_1`, costs 10.8486 µm² in Liberty
and occupies 10.8864 µm² in LEF. Its counts are 121 and 125.
Using the same LEF dimensions before and after placement gives a
consistent accounting.

| Contribution to A3 minus A2 | Area µm² |
|---|---:|
| Mapped logic before placement | +2,092.0032 |
| Difference in growth from mapping to plain layouts | −248.5728 |
| Extra retry buffers after charging both layouts | +562.4640 |
| Change in diode counts from plain to closed, across the pair | 0 |
| **Total from LVS device counts and LEF geometry** | **+2,405.8944** |

The counts exclude physical fill and decoupling. They include
antenna diodes and all clock, hold and electrical repairs. Every
per-type count change between plain and closed is explained by the
added buffer sizes and any change in diode count. The all-cell area
sums match the rounded OpenROAD reports. This decomposition describes
one pair of placements. A different physical repair could change
the overhead.

## What failed and how the retry was chosen

The [plain A3](a3-plain.json.gz) completed routing, all three timing
corners, KLayout and LVS. Its worst setup and hold slacks were positive.
The electrical checks still failed.

| Nominal interconnect | Setup ns | Hold ns | Excess slew | Excess capacitance | Fanout above eight |
|---|---:|---:|---:|---:|---:|
| Fast | 10.155155 | 0.122079 | 16 | 3 | 3 |
| Slow | 4.979096 | 0.644105 | 17 | 2 | 3 |
| Typical | 9.265475 | 0.304930 | 16 | 3 | 3 |

The slow corner had a worst transition of 0.830818 ns at SRAM
`A_BM[16]` against a 0.595200 ns limit. Bits 16…31 of the write mask
failed at every corner. Write data bit 9 failed in slow only. The
largest load on read data bit 1 was 70.742 fF against 64 fF in fast.
Bits 0 and 1 failed at all corners. Bit 3 also failed in fast and
typical. Memory enable met the slow transition limit by 29.598 ps.
The [buffer plan](../../experiments/choice_route/relief.py) covers these
pins and charges nearby preventative buffers too.

The fanout failures came from antenna diodes. Seven diodes went in
during global repair and another four during detailed repair. Three
of the latter took an eight-load signal to nine loads. Read-only
OpenROAD analysis of the detailed checkpoint before that last repair
found exactly three of 271 internal eight-load logic nets over an
antenna limit. Their measured ratios divided by the applicable limit
were 153.990% (`_2277_`), 120.945% (`_2556_`) and 105.955%
(`_1721_`). The next highest was 78.520%. The placed half-perimeter
of `_2556_` was only 356.76 µm. The 400 µm size test used for
[E0119 A1](../E0119-dense-route/README.md) would miss that one.

The retry selected all 14 nets reaching 40% of a positive limit.
It evaluated 238 groups of two to six loads per net before splitting
a branch. It also buffered 13 SRAM read outputs over 35 fF of extracted wire
capacitance, six mask groups, write data bit 9 and memory enable.
These 16 size-four and 19 size-eight buffers cost 680.4 µm² on
their own. Maximum read-wire capacitance drops from 55.8446 fF to
31.4287 fF. This measurement covers the original driver nets, excluding
pin loads and the wires after the new buffers. The two layouts share a mapped netlist
and the native checkpoint after nine SRAM input buffers.
The [electrical replay](../../experiments/choice_route/timing.py)
loads final netlists, SDCs and nominal SPEFs independently in standalone
OpenSTA. It reuses the flow's STA engine and libraries.

## Why the setup endpoint matters

Both A2 slow setup paths run from `A_DOUT[20]` to `A_WEN`. A3's
plain and closed slow setup paths start at bits 24 and 27 respectively
and end at `store.read_present`. That register records whether a
prefetched instruction is available. An endpoint
can be affected by a bit even when SRAM writes are independent of
the entire returned word. The solver checks these distinctions on
the actual mapped logic with SRAM cut at its boundary.

* Give two copies equal current Q bits and public inputs, but let
  the memory return data differ arbitrarily. Memory enable and write
  enable stay equal. On an enabled write, address, data and mask stay
  equal. The positive control injects a single differing read bit
  during a public loader read and observes the correct UIO difference.
* Check the next fetch-valid bit against the reset, write, address and
  initialized-count rule. The copies differ on this bit exactly when
  reset is released and the requested addresses are on opposite sides
  of the initialized range.
* Each [two-word example](../../experiments/choice_route/endpoint.py)
  exercises that boundary. Both copies load a zero word and append
  word 1 through its high byte with the other bytes cleared. They
  publish length two and issue PC 0. The synchronized sample at PC 1
  is `0x02`, the length written two enabled clocks earlier. At that
  edge all 219 Q bits agree and one returned bit differs.

| Word at PC 1 | Operation | Prefetch PC | Next `read_present` |
|---|---|---:|---:|
| `0xc2000000` | Immediate matching `WAIT_PIN` | 2 | 0 |
| `0xc3000000` | First clock of two-clock `BRANCH_AT` | 1 | 1 |
| `0xc1000000` | Test pin 0 low, match | 2 | 0 |
| `0xc9000000` | Test pin 1 low, miss and jump | 0 | 1 |

The first pair differs only at bit 24 and the second only at bit 27.
In both pairs the first program deliberately falls out of range.
Each witness checks the write transactions, addresses, position of
the changed bit, common state and both next outcomes. This establishes
a functional dependence between endpoints. The delay of individual
gate arcs in operation remains unknown. All static paths remain timed.

The [first monitor run](development.json) failed. Its proof script
skipped the step that lowers clocked processes, and Yosys warned
that it ignored the monitor module. The corrected script requires
three explicit monitor registers. The same provisional gate model
and monitor passed after lowering, then both final netlists were
checked from fresh proof directories.

## Check the final files

Yosys proves all 398 comparison points on each final netlist,
including the [closed A3](a3-relief.json.gz). A separate reset and step check
pairs all 219 gate registers with RTL registers. The other 15 RTL
bits are reset-zero period bits that stay zero. Given the same
32-bit SRAM return value, the comparison covers 24 public outputs
and 154 signals into the SRAM. Corrupting the mode inverter on each
netlist leaves 187 points unproved and produces a direct counterexample
with all eight output enables different. In the loader readback check,
bit 24 changes UIO bit 0 on the plain layout and bit 27 changes UIO
bit 3 on the closed one.

The final files used for timing, geometry, extraction and equivalence
are tied to their flow handoffs by digest. The repaired design has
3,933 routed clock and signal nets, including 60 clock nets. All
23 initially unannotated drivers are open dummy loads from clock
tree synthesis. The filter leaves no missing functional annotations.
Netgen matched 45 pins, 3,956 devices and 3,993 nets. See the separate
[public gate replay](gates.json) for program-level coverage.

The [gate driver](../../experiments/choice_gates/run.py) checked the
selected netlist and repeated the 1,485,002 public clocks from
[G49](../E0121-timed-choice/README.md) against Icarus, Verilator and
the functional gates. This includes both retried reply paths and
the nonserial detector. The separate 32,768 disturbances were
measured in RTL. The [replay guide](../../experiments/choice_route/README.md)
gives the inputs for new simulations.

## Scope

The design uses the same nominal interconnect view at all three
library corners. In the fast corner the standard-cell model is at
−40 °C and the SRAM model at −55 °C. Geometry checks cover the 327
main KLayout rule categories with recommendations disabled. Netgen
compares the powered netlist with a Magic extraction from DEF. This
run omits Magic DRC, GDS-based LVS, KLayout XOR and official shuttle
precheck. The proofs assume defined digital inputs, the extracted
functional cell equations and a cut memory interface. They do not
model analog settling, clock-domain reliability or SRAM transistor
behavior. No physical frequency ceiling, silicon measurement or
production replacement follows from this comparison.
