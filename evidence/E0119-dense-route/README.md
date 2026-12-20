# E0119. Dense loading on two routed controllers

20 December 2026 · [Contract](../../docs/specs/dense-store.md) ·
[D121](../../docs/decisions/0121-dense-route.md) ·
[Rebuild](../../experiments/dense_route/README.md) ·
[Physical records](result.json) · [Public gate traces](gates.json)

**The same 256×32 SRAM serves 255 executable words with 118 fewer
flip-flops in each design.** The full controller saves 16.05% of
standard-cell area against its 128-word reference. The seven-class
controller saves 18.43%. Both retain the original 8×4 outline.
Each first layout passed the logic comparisons and failed an electrical
limit. The measured savings below include the repairs. The offline
comparison returns `PASS_DENSE_ROUTES`.

## Measured costs

| System | Usable words | Flip-flops | Standard cells | Cell area (µm²) | Wire (µm) | Result |
|---|---:|---:|---:|---:|---:|---|
| [Submitted full](../E0092-routed-controls/README.md) | 128 | 353 | 4,679 | 61,294.1 | 226,973 | Control |
| [A1 first](full-plain.json.gz) | 255 | 235 | 4,095 | 51,035.4 | 227,354 | Slew and fanout |
| [A1 buffered](full-branches.json.gz) | 255 | 235 | 4,117 | 51,454.6 | 226,693 | Pass |
| [Closed seven-class](../E0096-repaired-routes/README.md) | 128 | 337 | 4,386 | 57,805.0 | 199,073 | Control |
| [A2 first](seven-plain.json.gz) | 255 | 219 | 3,755 | 47,036.5 | 196,627 | Capacitance |
| [A2 buffered](seven-read.json.gz) | 255 | 219 | 3,760 | 47,154.4 | 196,662 | Pass |

Cell area excludes filler and the fixed 49,488.5 µm² memory. Adding
the memory reduces the relative savings to 8.88% on A1 and
9.93% on A2. Each layout reports 1,225,260 µm² of die. The
public pinout, 20 ns clock constraint, SDC bytes, Metal4 ceiling
and SRAM placement stay fixed. The historical submitted control
records Magic DRC. The local A1, A2 and seven-class experiments use
KLayout DRC.

[E0118](../E0118-dense-store/README.md) establishes the loader
tradeoff. With ordered first writes, an eight-bit count, one error bit
and one extra bank bit replace 128 validity bits. A1 keeps the full
instruction engine. A2 uses the same seven-class engine as its E0096
control. Both keep address 255 as the fault guard.

The sequential-cell area falls by 5,780.6 µm² on A1 and 5,780.7 µm²
on A2. Within rounding, that accounts for 58.7% and 54.3% of the
total cell savings. The remainder includes changes in decoder logic,
placement and buffering. These measurements cannot price an
individual instruction or predict a smaller outline.

## What failed and what changed

All four layouts used the same isolated flow configuration. The separate
lint check ran before routing. Each repair consumed a fresh copy of
the same controller's post-native checkpoint, after the nine standard
SRAM buffers. The auditor checked both OpenDB hashes, all original
instance types, and every clock and signal connection. Removing
physical filler and diodes and collapsing just the added buffers
restored all 4,108 A1 nets and 3,781 A2 nets.

* **A1.** At the slow corner 16 write-mask pins and memory enable
  exceeded the 0.5952 ns slew limit. The worst was 0.748674 ns.
  Eight mask pins also failed at nominal. Two drivers, `_5160_` and
  `_5324_`, each had eight functional loads and an added antenna
  diode. Both failed the eight-load limit at all corners. We added eight
  local mask drivers, one driver on memory enable and one on address
  bit 7. We split distant loads on fifteen eight-load logic nets whose
  rounded half-perimeter reached 400 µm at the native checkpoint.
  That group includes the two failing nets. The repair used 25
  buffers, reduced nine diodes to six and added 419.2 µm².
* **A2.** SRAM read output 29 saw 0.067090, 0.065906 and 0.064912 pF
  at fast, typical and slow against a 0.064 pF limit. Its extracted
  wire alone was 0.052372 pF. We placed a local driver on each read
  wire exceeding 0.035 pF in the original nominal SPEF. This picked
  bits 1, 2, 3, 12 and 29. Only 29 had an actual capacitance
  violation. The selection threshold uses wire alone. STA includes
  the pin loads. The five new buffers added 117.9 µm². The segment from
  bit 29 to its local buffer fell to 0.002652 pF. Its downstream
  wire now loads the buffer.

The two plans are measured engineering choices. No minimality or
repeatability across other placements follows.

## Timing after repair

| Corner | A1 setup (ns) | A1 hold (ns) | A2 setup (ns) | A2 hold (ns) |
|---|---:|---:|---:|---:|
| Fast, 1.32 V, −40 °C | 10.048135 | 0.121573 | 10.241921 | 0.120048 |
| Typical, 1.20 V, 25 °C | 9.129156 | 0.313994 | 9.407980 | 0.316052 |
| Slow, 1.08 V, 125 °C | 4.945779 | 0.643554 | 3.450701 | 0.664831 |

The fast corner uses −40 °C logic and I/O models with the
−55 °C SRAM model. The audit checks all three library paths in
each timing log. Both passing layouts have zero setup, hold, slew,
capacitance and fanout violations at every listed corner. All setup
and hold total negative slacks are zero. The slow setup margins changed by
−0.650107 ns for A1 and −2.730965 ns for A2 relative to their
controls. The A1 annotation filter removed 29 unconnected clock-load
outputs. A2 removed 24. Each name and unused output was
checked in the final netlist. Both had zero partially unannotated
drivers and zero unaccounted drivers.

The slowest setup paths launch from SRAM output bit 26 on A1 and
bit 20 on A2. Both end at SRAM write-enable. At fixed current state
and public inputs a write implies that the loader owns the address.
A [separate SAT check](../../experiments/dense_route/influence.py)
varied the two 32-bit memory responses independently. The write and
memory enables stayed equal. On any write the address, data and mask
also agreed. As a control, injecting only the slow launch bit after
reset, a first write and a registered read changed driven UIO bit 2
on A1 and bit 4 on A2. This tests Boolean dependence after
settling. The full paths remain in timing analysis. Glitches, input
changes near an edge and analog SRAM behavior are outside this proof.

## Physical and functional checks

KLayout recorded zero violations across 327 main-deck categories on
each final GDS, with recommended rules disabled. Magic extracted
from DEF. Netgen reported unique matches against the powered
netlists, including 45 top-level pins and one SRAM. The selected A1
comparison covered 4,164 nets and the selected A2 covered 3,812.
Route DRC, final antenna and grid counts were zero. Both rails
reported disconnected shapes at initial PDN generation. The SRAM
connection stage followed. The dedicated power check and final
IR-drop report both confirmed connected VPWR and VGND shapes.

[Two logic proofs](../../experiments/dense_route/proof.py) ran on
every netlist. They used the same Liberty-derived cell models and
a common, free 32-bit SRAM return bus. E0077 proved 414 points on
each A1 layout and 398 on each A2 layout. A separate SAT miter
started from arbitrary independent defined states, checked reset
to zero, one-step preservation and all 24 public output and
154 SRAM input bits. It paired every gate flip-flop and proved
that the 15 additional RTL period bits on A2 stay zero.

The [first mutation](development.json) at the native A1 checkpoint
was invisible one clock after reset. Replacing an inverter reached
from `ui_in[7]` with a buffer of the same drive class gave a direct
post-reset witness. The A1 control changed write-enable and left
203 equivalence points unproven. The A2 control changed address
bit zero and left 187 unproven. No negative control counts as a
functional pass.

[Gate replay](gates.json) checks the two selected netlists separately.
Both simulators and the functional gates agree with the same vectors
for every row in this table.

| Public campaign | A1 edges | A2 edges |
|---|---:|---:|
| [Ordered loading and execution](../E0118-dense-store/README.md) | 205,221 | 187,785 |
| [Byte commands and retried SPI](../E0120-byte-reply/README.md) | 880,129 | 880,129 |
| [Full 255-word centered image](../E0123-center-layout/README.md) | Outside scope | 418,625 |
| Total per backend | 1,085,350 | 1,486,539 |

The [driver](../../experiments/dense_gates/run.py) checks the physical
selection, final netlist hash, model hashes, active RTL and PDK files.
Run `python -B -m experiments.dense_gates.run` to audit the receipt.
For simulation supply `--out build/fresh-dense-gates --pdk-root PDK
--full A1_NL --seven A2_NL --compare`, replacing the three input paths
with the installed PDK root and the two accepted final netlists. The
Verilator-only 32,768 disturbance sweep per design is separate.

The physical audit reconstructs the retained measurements and proof
receipts offline. New runs require the pinned layout
images and PDK. This evidence leaves out Magic DRC on the new layouts,
stream-out XOR, competition precheck, production requalification,
SDF timing simulation, measured power, actual maximum clock rate and
silicon tests.
