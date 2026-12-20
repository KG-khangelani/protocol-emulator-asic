# E0114. Physical cost of the held SPI reply engine

20 December 2026 · [G42 contract](../../docs/specs/held-route.md) ·
[Rebuild instructions](../../experiments/held_route/README.md) ·
[Measurements](result.json) · [Compact capture](hold5-plain.json.gz) ·
[D116](../../docs/decisions/0116-route-the-held-reply-engine.md)

**The five-class implementation uses 53,553.8 µm² of standard cells,
334 flip-flops and 163,433 µm of routed wire.** It can run the
[121-word held-output SPI program](../E0113-spi-ceiling/README.md).
The completed layout passes the measured timing, electrical and
physical checks without extra buffer stages.

## What the comparison measures

| Implementation | Flip-flops | Cells, µm² | Wire, µm | Extra buffers | Antenna diodes |
|---|---:|---:|---:|---:|---:|
| [E0108](../E0108-constant-state/README.md) four classes | 309 | 48,101.6 | 135,118 | 1 | 1 |
| E0108 split five | 312 | 51,231.4 | 146,231 | 5 | 0 |
| **E0114 held five** | **334** | **53,553.8** | **163,433** | **0** | **1** |
| [E0096](../E0096-repaired-routes/README.md) full preserving engine | 353 | 64,933.7 | 257,865 | 21 | 2 |

All four use the same 8×4 outline, 49,488.5 µm² SRAM, placement
constraints, 20 ns clock, Metal4 ceiling and nine native SRAM buffers.
The flow reports 1,225,260 µm² of die area for each. “Extra” counts
experiment-specific buffers after the native stage. The controller
change saves 11,379.9 µm² of cells and 94,432 µm of wire relative to
the full preserving implementation. Standard-cell area falls 17.53%.
Counting the fixed memory in the denominator, the saving is 9.95%.

Relative to the four-class design, cells cost 11.33% more, or 5.59%
more with memory. The additional 25 live bits are two loop addresses,
a count and a flag. Relative to the five-class split engine, cells
cost 4.53% more, or 2.31% more with memory. Each design has a distinct
workload and separately routed logic. These numbers include synthesis,
placement, buffering and routing choices. They do not identify the
individual gate cost of LOOP or a timeout mode. Die size has not changed.

## Timing and layout

| Native STA corner | Setup slack, ns | Hold slack, ns |
|---|---:|---:|
| Fast 1.32 V, −40 °C | 10.607831 | 0.138425 |
| Typical 1.20 V, 25 °C | 9.989992 | 0.335251 |
| Slow 1.08 V, 125 °C | 5.852005 | 0.687449 |

[The reader](../../experiments/held_route/physical.py) cross-checks
individual worst slack and total negative slack reports against final
metrics. Total negative slack is zero for setup and hold at every corner.
No cap, slew, fanout, setup or hold violations appear. The 27 drivers
omitted from parasitic annotation at each corner all match clock loads
with open outputs in the routed netlist. No partial drivers or remaining
filtered nets were reported.

The connectivity audit around steps 38 and 39 accounts for seven
address inputs, write enable and data input 15. Native legalization
moved 14 existing instances. Initial PDN generation logged PSM-0069
on both supply nets. The dedicated SRAM check and final IR analysis
both confirmed complete VPWR and VGND connectivity. Global routing
reported zero antenna violations. Detailed routing found one and
inserted a diode. Final counts are zero for antenna nets and pins,
route DRC, KLayout DRC, LVS and power-grid violations.

## Which instructions were preserved

The [generator](../../experiments/held_route/engine.py) keeps SET,
LOOP, HALT, WAIT_PIN and manual SHIFT_STEP. In E0072 a timeout jump
with bit 25 set unwinds the loop while preserving a partial transfer.
Production 0x22 reserves that encoding. The loader, synchronizers,
memory and data registers are unchanged. Use this program only with
the matching experimental decoder.

The [formal monitor](../../experiments/held_route/pair.sv) forces one
synchronous reset. It leaves subsequent words, fetch validity, sampled
pins, both payloads, enables and resets free. For supported encodings
it compares against the original E0072 engine. On rejected encodings
the reference sees an invalid HALT with the order and RX index retained
to check the receive bus even when no write is strobed. A rejected
RUN issue must fault without an RX write. Compare the prefetch PC,
all remaining 128 output bits and 11 internal bits on every step.

Two depth-six Bitwuzla inductions passed. First the decoder comparison
proves disabled phase and burst modes stay inactive and the period
register stays zero. Then an identical-word comparison proves replacing
the period with zero preserves the reduced machine. The separate
full-top Verilator lint passed. These results make the E0113 positive
program applicable to this implementation under the same assumptions.
The previous all-schedule argument depends on the firmware proof, the
held MISO interval, continuous enable, a single load, stable bit data
and the stated selection and abort rules.

| Observed predicate in a separate witness | SBY step |
|---|---:|
| Valid old burst `0xb6680000`, period 16,384, faults with no RX write | 3 |
| Ordinary timeout clears a partial shift | 4 |
| Immediate jump exits a loop and retains a partial shift | 5 |
| Expired wait exits a loop and retains a partial shift | 6 |
| Eighth step commits a receive byte | 9 |

Deliberately removing the bit-21 exclusion lets `0xa0a00000` advance
prefetch from 0 to 1 at step two. The reference faults at 0. Making
every timeout jump destructive changes prefetch from 239 to 240 at
step four. The [receipt checks](../../experiments/held_route/receipts.py)
verify both mismatches and every cover from sampled waveforms.
The symbolic instruction port permits addresses above 127. The second
witness is at the engine boundary. Separate 11-word public programs
below exercise the same jump distinction within the loader limit.

## Two checks of the routed circuit

The E0077 comparison proves 513 of 513 points, with 21 DFF alias pairs.
Replacing inverter `_3000_` with a buffer leaves 183 points unproven.
The separate [direct SAT miter](../../experiments/held_route/lockstep.py)
matches every routed Q bit to the staged RTL, starting from independent
arbitrary states. All 335 RTL and 334 gate bits reset to zero. The
sole RTL-only bit `phase_active` remains zero. From matched states the
next state agrees, along with all 24 public output bits and 154 SRAM
input bits. A joined state is reachable. With the same changed gate,
an enabled tick immediately after reset differs on SRAM write enable
and address bit zero.

The methods share the cell equations and a common free 32-bit SRAM read
bus. Neither proof establishes the SRAM internals. The routed netlist
SHA-256 is `1b5ea7f752826bdf247c4edccbd5cd2f9ade9541001397265a42e686305d2d94`.

## Public pins

The staged RTL and its own functional gate netlist each matched
**1,456,981 edges in 3,208 cases**. Each edge compares all 24 output
bits after settling. The ten earlier fixtures contribute 1,451,434
edges. The two E0113 programs account for 399,643 of those.

| Fixture source | Cases | Edges per backend |
|---|---:|---:|
| [E0112](../E0112-spi-window/README.md) `exact` and `four` | 771 | 342,254 |
| E0112 `adaptive`, `compact`, `omitted` and `initial` | 1,251 | 548,057 |
| E0112 `triple` and `unchecked` | 356 | 161,480 |
| E0113 `hold` | 378 | 199,806 |
| E0113 `loose` | 378 | 199,837 |
| Additional [decoder probes](../../experiments/held_route/boundary.py) | 74 | 5,547 |

This includes the recorded failure behavior of `initial`, `omitted`,
`unchecked` and `loose`. In particular the 105-word `loose` image
halts at 97 and 100 public ticks on its stationary low and high probes.
Subtracting the two synchronizer ticks gives 95 and 98, both over the
93-sample limit. The 121-word image halts at 95 public ticks on
each of its two probes, meeting that limit. The earlier `legacy`, `wide`,
`one_guard` and `overrun` images use excluded split phases.

The additional probes exercise 31 removed or reserved words, first
at entry and then after seven valid steps. Each must fault with the
same PC and pins, no receive commit and unchanged transmit payloads.
Eight positive transfers vary bit order, payload selection and output
mode. Four programs differ only in timeout length and the preserving
bit. After one step and a loop exit, seven more steps must commit a byte
and halt for a preserving jump. For a destructive jump they leave a
partial byte, so HALT must fault. Both immediate and delayed cases match.

## Attempts and limits

[Development records](development.json) retain the mismatched initial
configuration identity, solver summaries, monitor changes and the
induction trace that motivated the added invariants.

- `hold-five-a` stopped before execution. The council seed set
  `RUN_LINTER=1` where the E0108 comparison requires zero. Staging
  through `no_phase` gave the exact matched configuration. The held
  engine hash stayed the same. `hold-five-b` is the only completed route.
- The first proof returned UNKNOWN. Base cases passed, and the
  induction trace started in an impossible input wait with zero time
  remaining. Adding proved invariants on RUN and WAIT state closed
  induction without restricting the inputs.
- A BTOR example run returned PASS but its exported traces confirmed
  only two of five cover statements. The collector rejected it.
  Bitwuzla confirmed all five. A final run strengthened the fault
  witness to the specific period-16,384 burst above.
- Magic DRC and stream XOR were disabled. Timing uses the reported
  process corners. Simulation uses functional models without delay
  annotation. This work establishes neither maximum frequency nor
  pad timing, analog margins, board behavior, silicon qualification
  or a submission precheck. The production profile is unchanged.
