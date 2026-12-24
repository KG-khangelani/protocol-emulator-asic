# G61. How many tiles does the B1 system need?

20 December 2026. Keep the [timed-row machine](timed-rows.md) and all
[ordered-store semantics](dense-store.md) frozen. Test whether the exact
five-file B1 design from [E0126](../../evidence/E0126-rows-route/README.md)
can leave its 8×4 comparison die and close on the smallest available
digital template that can contain this SRAM. Work in isolated staging
under `build/`. The production files and their qualification stay intact.

## Finite search and lower bound

Use the IHP CMOS5L digital `tt_block_*_pgvdd.def` files from
`TinyTapeout/tt-support-tools` at
`9d13ff3e3e6202090740110438c6a10c1d62ca0f`, the revision locked by
[E0031](../../evidence/E0031-8x4-physical-comparison/upstream-audit.json).
A row in `tile_sizes.yaml` alone gives dimensions. Require a matching
digital DEF for admission. Check the full DEF directory against its Git
tree ID, including the analog subtree ID, and the per-file geometry
against the YAML. Reconstruct every digital template from the pinned
8×4 bytes and check against the downloaded originals.

Count requested tiles as column count times row count. For every
template compute the exact rectangular core from its placement rows,
including both inherited horizontal and vertical margins. Test both
orientations of the hard macro's bounding box even though the actual
power plan uses FS. A template that cannot contain the bare box in
either orientation cannot satisfy the stronger clearance and routing
requirements. A fit is only a necessary condition. This argument
relies on the fixed standard-cell core and this particular macro.
Custom templates, different margins, other memories or shuttles can
change the bound.

## Physical trial

Target 3×2 first. Require an unchanged 416.64 × 118.78 µm SRAM, FS
orientation, left edge at 20.16 µm, grid-aligned lower edge at
30.24 µm and unchanged halo. Translate the nine SRAM input buffer
requests with the macro. Keep the 72 matched supply columns, all
144 edge connections, supply overlap tests, conductor widths, layer
ceiling and full-height external power-port rule. Retain every original
outer strap that fits, keeping the original pitch. Compare all 43 public
signal pins against the template and inspect power clearances on the
finished die. Require in-bounds rows, actual remaining placement sites,
and evidence that the macro and reserved area have remained clear.

Keep the 20 ns SDC, PDK, libraries, flow versions and electrical limits
from E0126. A buffer retry must identify its exact edit and share the
original mapped design and native checkpoint. Retain every failed
trial or interrupted stage separately. If 3×2 fails, larger available
templates can provide upper bounds. Failure of a route alone does
not exclude an outline.

## Acceptance

Check external Verilator lint, the final netlist against B1 by
equivalence and independent reset/step SAT with negative controls,
the read-to-address witness, and matched SRAM inputs. Require actual
route, supply and antenna checks, declared KLayout rules, extracted
DEF LVS, setup and hold and zero slew, capacitance and fanout
violations in all three library corners on nominal RC. Independently
reread each final netlist, SDC and SPEF with OpenSTA. Reconcile mapped
and routed area against E0126, including unchanged sequential area.
Keep complete stage provenance and compact records replayable without
the full build.

The conclusion concerns this local measured flow. The fast SRAM and
standard cells use different temperatures. This experiment cannot
establish shuttle admission, precheck, all manufacturing checks,
analog operation, board performance or process-wide timing.
