# E0092. The cost of a control-only machine

20 December 2026 · [G18](../../docs/specs/resident-io.md) · [Measurements](result.json) · [Audit code](../../experiments/routed_pareto/audit_routes.py)

**47,281.4 µm² of standard cells** bought timed GPIO, conditional waiting,
loops and stop. With the same 49,488.5 µm² memory that saves 22.86% of
the standard-cell area, 12.65% of cells plus memory and 29.37% of routed
wire relative to the submitted implementation. All use the same 8×4
footprint, 1,724.16 × 710.64 µm. There is no tile saving in this experiment.

## First recheck the baselines

The E0075 summary read unavailable keys for electrical limits, and its
report writer printed constant zeros in the route, KLayout and LVS column.
The [updated reader](../../experiments/routed_pareto/quality.py) requires
finite values, reconciles the aggregate count with the worst corner and
checks individual violation rows against the per-corner totals in
`checks.rpt`. The [writer](../../experiments/routed_pareto/write_report.py)
now uses the measurements and shows missing values as unknown. Gate
results require a matching netlist and recorded cases. Historical
[E0075](../E0075-routed-cmos5l-pareto/README.md) remains unchanged.

The original E0075 engines, routed netlists, SDC, SPEF, DEF, GDS, area,
wire and timing were matched to their old records. The submission was
read from its retained [G4 archive](../E0047-g4-submission-candidate/README.md).
The original layout and setup/hold successes survive the recheck. The
two older experimental routes also have electrical failures.

| Route | FFs | Standard cells µm² | Wire µm | Slew / cap / fanout violations | Result for measured checks |
|---|---:|---:|---:|---|---|
| Submitted | 353 | 61,294.1 | 226,973 | 0 / 0 / 0 | Pass |
| E0075 seven opcodes | 337 | 57,766.9 | 199,243 | 0 / 0 / 1 | Fail |
| E0075 extended | 353 | 64,529.1 | 257,217 | 31 / 3 / 3 | Fail |
| Five opcodes, initial | 298 | 47,025.6 | 160,145 | 1 / 5 / 0 | Fail |
| Post-route resizer options | 298 | 47,025.6 | 160,145 | 1 / 5 / 0 | Fail |
| Six added buffers | 298 | 47,158.1 | 160,285 | 0 / 1 / 0 | Fail |
| Eleven added buffers | 298 | 47,281.4 | 160,318 | 0 / 0 / 0 | Pass |

Counts are maxima over three corners. In the seven-opcode case
`_5557_/X` has nine loads against a limit of eight at every corner.
Each of the four offending fanout nets across both original designs
has eight other loads plus an antenna diode. Those loads all count.
See [E0096](../E0096-repaired-routes/README.md) for the follow-up.

## Four five-opcode routes

1. The original route had slow-corner slew 0.658862 ns at SRAM
   `A_DIN[23]` against 0.595200 ns. Read pins 18 and 20–23 exceeded
   their capacitance limits.
2. The post-global-route resizer with 25% margins produced the same
   netlist and failed the same limits.
3. Targeting the six original violations fixed all six. Read pin 26
   exceeded the limit after rerouting, reaching 0.078722 pF against
   0.064 pF at the fast corner.
4. The selected plan keeps the write fix and buffers all ten original
   read wires above 40 fF in the extracted SPEF, indices 16–23, 26 and 31.
   That threshold selects candidates. The library limits and loads
   including pin capacitance still determine success.

| Selected route at 20 ns | Worst setup slack ns | Worst hold slack ns |
|---|---:|---:|
| Slow, 1.08 V, 125 °C | +6.9827 | +0.6576 |
| Typical, 1.20 V, 25 °C | +9.3595 | +0.3184 |
| Fast, 1.32 V, −40 °C | +10.1955 | +0.1219 |

The local flow measured zero route DRC, KLayout DRC, LVS, antenna, final
power-grid and filtered unannotated-net counts. Five nets were unannotated
before filtering on the selected route. Initial PDN generation reported
disconnected shapes and PSM-0069 before the SRAM bridges. The dedicated
power check after bridging and the IR step each confirmed both rails
connected. Magic DRC and KLayout XOR were disabled in the local comparisons.
Lint was disabled for the five- and seven-opcode experiments. These are
block-level estimates from one layout per configuration. They do not
establish shuttle acceptance, analog timing, yield or minimum possible area.

## What survived the reduction

For the initial and eleven-buffer routes, the E0077-style Yosys miter
proved 477 of 477 points after 21 alias pairings, with SRAM at a common
boundary. Substituting a buffer for one inverter left 147 unproven points
each time. Both functional gate models replayed the same 377,474 public
event and serial clocks from [E0091](../E0091-resident-io/README.md).
The two-copy engine proof in E0091 excludes selecting different pin
responses by changing TX0 alone on the five-opcode machine. This is a
specific separation with instructions and pin inputs fixed. The host
can always load a different program.

## Replay without a PDK

```sh
python -B test/test_routed_quality.py
python -B -m experiments.routed_pareto.audit_routes
```

The six compressed JSON files preserve complete final metrics, three raw
STA rule reports, power excerpts, identities and the applicable gate and
equivalence records. The script independently reads the retained E0047 ZIP.
It requires the recorded failures too. It does not launch a flow or reprove
the recorded logic checks. [Full rebuild](../../experiments/routed_pareto/REPRODUCE.md)
needs the pinned tools, PDK and the original E0075 artifacts.
