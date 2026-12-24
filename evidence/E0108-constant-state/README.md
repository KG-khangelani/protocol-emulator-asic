# E0108. Removing proven constant bits changes the routed comparison

20 December 2026 · [G36](../../docs/specs/constant-state.md) · [D110](../../docs/decisions/0110-remove-proven-constant-state.md) · [Record](result.json) · [Rebuild](../../experiments/trimmed/README.md)

The original comparison in [E0098](../E0098-four-opcode-route/README.md)
put the split five-class controller 32.6 µm² below the four-class
one. Both carried constant state through synthesis. After a proved
state reduction and new routes, the four-class controller costs
**3,129.8 µm² less**. The split design can receive data that becomes
reliable later. Each design preserves its own timing semantics.

| Controller | Routed flip-flops | Cells µm² | Cells + SRAM µm² | Wire µm | Worst setup / hold slack ns |
|---|---:|---:|---:|---:|---:|
| Four, original | 334 | 54,007.4 | 103,495.9 | 168,966 | 4.605 / 0.118 |
| Four, reduced | 309 | 48,101.6 | 97,590.1 | 135,118 | 5.634 / 0.132 |
| Split, original | 321 | 53,974.8 | 103,463.3 | 164,226 | 5.405 / 0.121 |
| Split, reduced | 312 | 51,231.4 | 100,719.9 | 146,231 | 6.445 / 0.137 |

Against their own original layouts the reductions in standard cells
are 10.94% and 5.08%. Including the common 49,488.5 µm² SRAM gives
5.71% and 2.65%. Wires shorten by 20.03% and 10.96%. Slow-corner
setup improves by 1.029 and 1.041 ns. Split setup loses 0.054 ns at
fast and 0.062 ns at typical. All hold slacks improve. The die and
20 ns period remain fixed. These are one-layout comparisons.

## Each attempted route

The [collector](../../experiments/trimmed/price.py) checks the same
native global-route and SRAM-buffer checkpoints before additional
repairs within each variant. All attempts include the nine native
buffers. The columns below count further explicit buffers and the
worst electrical counts across corners.

| Capture | Extra buffers | Cells µm² | Slew / cap / fanout | Finding |
|---|---:|---:|---:|---|
| [Four, plain](four-plain.json.gz) | 0 | 48,087.0 | 1 / 0 / 0 | Address 7 slew at slow and typical |
| [Four, address](four-address.json.gz) | 1 | 48,101.6 | 0 / 0 / 0 | Isolate the SRAM address load |
| [Split, plain](split5-plain.json.gz) | 0 | 51,131.6 | 1 / 1 / 0 | DIN31 slew at all corners and DOUT31 capacitance at fast and typical |
| [Split, data31](split5-data31.json.gz) | 2 | 51,169.7 | 0 / 1 / 0 | DOUT26 at fast reached 0.064146 pF against 0.064 pF |
| [Split, wide](split5-wide.json.gz) | 4 | 51,216.9 | 1 / 0 / 0 | DIN23 slew exceeded the slow limit by 0.010147 ns |
| [Split, write23](split5-write23.json.gz) | 5 | 51,231.4 | 0 / 0 / 0 | Isolate the additional write-data load |

Only DOUT26 and DOUT30 exceeded the 0.040 pF wire threshold in
the second split layout. Buffering both cleared read capacitance.
One final buffer isolated DIN23. Both selected routes pass measured
routing, KLayout DRC, LVS, antenna, connectivity, power-grid, timing,
annotation and electrical checks. Magic DRC and KLayout XOR were
disabled. The results do not establish shuttle qualification.

## Behavioral checks and controls

1. [Projection](../../experiments/trimmed/pair.sv) checked arbitrary
   words, fetch validity, payloads, resets, enables and input histories
   by induction against each previous engine. Delayed sampling must
   remain live on the split path. Removing it caused the first prefetch
   mismatch at step 5. Removing the four-class timeout-skip bit failed
   at step 3. Cover reached invalid fetch, pause and resume, and
   receive write. The collector checks the six proof jobs, staged
   source and solver commands and eight waveform witnesses.
2. The [RTL and gate comparisons](../../experiments/four_op/qualify.py)
   proved 488/488 and 491/491 points. The inverter controls left 158
   and 155 unproved. A separate [one-step SAT check](../../experiments/four_op/lockstep.py)
   matched all 309 and 312 routed storage bits from reset. Four has
   one additional RTL-only zero bit. For every common 32-bit SRAM
   read value, the checks compare the next state, 24 public outputs
   and 154 SRAM inputs. The altered gates changed SRAM A_WEN. SRAM
   internals remain outside this proof.
3. The same pin vectors as E0098 matched 356,510 rising edges on the
   four-class gates. Split RTL and gates each matched 974,568, including
   last-tick transfer and malformed-clock controls. These are functional
   gate runs without delay annotation.

Run `python -B -m experiments.trimmed.price` to recheck the captures
and reconstruct the paired differences. The compact records retain
the failures alongside the selected routes. Full physical reruns use
the [documented sequence](../../experiments/trimmed/README.md#route-each-implementation).
