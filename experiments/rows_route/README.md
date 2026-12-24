# G54 · Reproduce the B1 timed-row layout

[Contract](../../docs/specs/timed-rows.md) ·
[Decision](../../docs/decisions/0128-rows-route.md) ·
[Measured results](../../evidence/E0126-rows-route/README.md)

[Route](route.py) pins the complete B1 engine and wrapper generated
by [the timed-row experiment](../timed_rows/rtl.py). Compare all five
files against the [A2 source set](../dense_store/rtl.py). Only
`m1_engine.v` and `project.v` change. The latter changes the
interface ID to `0xb1` and connects the timed-row engine.

## Verify the compact record

Use Python 3.11 or newer from the repository root.

```sh
python -B tools/production_sram.py
python -B -m experiments.rows_route.price
python -B test/test_rows_route.py
```

[Price](price.py) reconstructs E0119, checks the selected A2 and
all B1 attempts, and requires byte equality with the saved result.
These checks use the retained measurements and solver receipts.
The full GDS, netlists, tool outputs and PDK remain outside the
evidence directory. The public functional
[gate replay](../../evidence/E0126-rows-route/gates.json) is separate.

## Rebuild the original measurements

Use the [local Linux containers and PDK](../routed_pareto/REPRODUCE.md#prepare-a-full-rebuild).
Follow the [E0119 guide](../dense_route/README.md) to retain the
selected A2 run, including its Yosys synthesis directory.
The A2 netlist must match the audited reference. The host launcher
uses fresh isolated paths under `build/`. Keep Windows `TEMP` and
`TMP` on the build drive. Run one layout at a time. Docker uses
only installed images, without pulling or network access.

```sh
r=build/routed_pareto
h=build/rows
python -Bu -m experiments.rows_route.route --out "$r/rows-a"
```

The original B1 run needed no extra repair after its nine standard
SRAM input buffers. The retained slow corner uses 1.08 V at 125 °C.
The fast corner uses −40 °C for logic and I/O and −55 °C for SRAM.

The launcher checks the protected production files before and
after the run. It applies separate Verilator lint to the staged
RTL, then invokes the same physical flow as E0119. Preserve the
complete run directory through the proof and capture.

```sh
python -Bu -m experiments.rows_route.route --proof "$r/rows-a/b1" --out "$h/proof-b1"
python -Bu -m experiments.rows_route.price --out "$h/capture" \
  --verification "$h" --reference "$r/dense-seven-b/seven" \
  --attempt plain "$r/rows-a"
python -B -m experiments.rows_route.price --check "$h/capture"
```

## What capture verifies

- [Physical records](../dense_route/physical.py) check the 8×4
  template, clock, SRAM, electrical limits, post-native OpenDB
  checkpoint, corner reports and final handoffs. Verify that every
  original signal and clock connection survives. Retain detailed
  routing warnings and iteration counts. Check KLayout against the
  final GDS and Netgen against the powered netlist and DEF-based
  Magic extraction.
- [Standalone timing](../choice_route/timing.py) rereads the final
  netlist, SDC and nominal SPEF with the same three sets of Liberty
  files in standalone OpenSTA. Compare worst slack to 0.000001 ns and
  match the verdict of each electrical rule. The last slew query
  on the SRAM memory-enable net returns the worst pin on that net.
- [Area accounting](measure.py) checks the Yosys mapped cell histogram
  against each mapped netlist. Compare synthesis area with the pinned
  Liberty table. Multiply mapped and final device counts by the same
  LEF dimensions to compare area before and after layout. Use the
  Netgen device list for the final counts. Exclude filler, decoupling
  cells and the fixed SRAM in both systems. Split the difference into
  register area, remaining mapped area and layout growth.
- [Logic checks](../dense_route/proof.py) compare each final netlist
  to the complete staged RTL by Yosys equivalence and separate SAT
  obligations. Pair every state bit. Prove all-zero reset from
  arbitrary independent defined states, output equality for any
  matched state and preservation across one arbitrary step. Include
  both disabled and enabled cycles, all public outputs and every
  SRAM input. The 32-bit memory response is shared and free.
  A single inverter changed to a buffer must leave unproven
  equivalence points and give a concrete post-reset discrepancy.
- [Memory control](../dense_route/influence.py) holds gate state
  and public inputs equal between copies, varies memory responses
  independently, and checks both enables and the complete write
  tuple when writing. A controlled readback difference must appear
  on the correct driven byte lane. No timing exception is applied.

## Exercise the memory feedback

[Feedback](feedback.py) takes the final netlist verbatim, the same
cell equations used by the proof and a [small bench](feedback.sv).
The capture step runs Icarus in the pinned workbench. A synchronous
RAM model starts unknown, implements per-bit writes, returns a
registered read and invalidates the output on writes. Verify all 255
populated words before starting. Every write uses the loader pins.

The bench observes all 157 Qs in two copies of the gate system.
Both copies fetch the same initial row. At the next fetch only bit
12 differs between programs. Check the resulting SRAM addresses,
hold the inputs through a disabled edge, then check the public PC on
each enabled edge up to a common HALT. Repeat with the origin and
destination exchanged. Equal program images provide a negative
control. Independently collect the launch and capture pins, transition
directions and setup slack for each address bit from slow `max.rpt`.
This tests the endpoint dependency. It does not identify which
reconvergent path carried the transition, or how long it would take.

A fresh build can change placement and routing. Compare the recorded
metrics and bound netlist hashes before reusing a gate trace or
drawing a new conclusion.
