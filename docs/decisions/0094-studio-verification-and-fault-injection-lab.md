# D94: Interactive Verification & Inject-a-Bug Proof Lab in React 19 Silicon Studio (`G14`)

> Correction, 25 December 2026: expression coverage is 94.69% (214/226) with 23 uncovered points, not
> 96.11% (173/180) with 18. The parser skipped 46 points; see the
> [E0090 correction](../../evidence/E0090-verilator-coverage-and-bus-fuzzer/correction-2026-12-25.md).

- **Date:** 2026-12-07
- **Status:** Adopted (`G14` — Interactive DV visualization and browser RTL fault-injection playground backed by `E0089`/`E0090`/`E0073`/`E0077`; `0` RTL or physical-lock edits)
- **Related:** D48, D77, D81, D92, D93, [`tools/export_studio_data.py`](../../tools/export_studio_data.py), [`web/src/studio/od128_engine.mjs`](../../web/src/studio/od128_engine.mjs), [`web/src/studio/peers.mjs`](../../web/src/studio/peers.mjs), [`web/src/studio/components/VerificationDVView.tsx`](../../web/src/studio/components/VerificationDVView.tsx), [`test/test_studio_engine.mjs`](../../test/test_studio_engine.mjs), [`test/test_studio_ui.mjs`](../../test/test_studio_ui.mjs)

## Context

`E0089` (D92) established a 30-mutant, 3-layer RTL mutation-testing kill matrix (`30/30 = 100.00%` union across directed simulation, constrained-random fuzzing, and SymbiYosys + Z3 formal proofs) and `E0090` (D93) established Verilator 5.051 production RTL coverage (`99.78%` toggle, `98.31%` branch, `96.11%` MC/DC expr, `95.71%` line, `18` structurally audited points with `0` unexplained gaps) plus `63/63` (`100.00%`) functional covergroups across `282,271` zero-mismatch Verilator↔Python edges. However, these verification artifacts were previously inspectable only as raw JSON/Markdown files rather than inside the browser-based React 19 Silicon Studio, and judges had no interactive way to inject real `E0089` RTL bugs live on protocol waveforms and inspect exact cycle-by-cycle pin divergence.

## Decision

1. **Export authoritative `E0089`, `E0090`, `E0073`, and `E0077` DV telemetry into `studio_data.json` (`tools/export_studio_data.py`, schema `protocol-emulator-silicon-studio-v4`):**
   - Adds a structured `dv_verification` payload containing:
     - `mutation_matrix`: all 30 frozen-RTL mutants (`id`, `slug`, `module`, `category`, `description`, `layer1_killed`, `layer2_killed`, `layer3_formal_killed`, `killed_by_any`, first-fail witness summaries, and live-playground fault links), per-module and per-layer totals (`29/30`, `28/30`, `24/30`, `30/30 = 100.00%`, baseline `0` mismatches), and complementarity sets (`M27` formal-only, `M17` fuzzer blind spot, `M01/M04/M12/M14/M15/M16` simulation-only).
     - `verilator_coverage`: per-module and aggregate Line (`95.71%`), Branch (`98.31%`), Toggle (`99.78%`), and Expr/MC/DC (`96.11%`) hits/totals plus the complete 18-point honest uncovered-point audit (`0` unexplained gaps).
     - `functional_covergroups`: all 8 covergroups (`63/63 = 100.00%` bins) and fuzzer provenance (`282,271` edges, `0` mismatches, `240` random ISA programs, `42` scenarios, seed `0x20261207`, `trace_sha256`).
     - `formal_summary`: `E0077` (`532/532` EQY cells across 3 chips + caught single-gate mutant) and `E0073` (Z3 `T1`–`T3` k-induction PASS + RTL/netlist differential edge totals).
   - Preserves byte-for-byte parity between `web/studio/public/studio_data.json` and `site/studio/studio_data.json` after `npm run build:studio`.

2. **Add opt-in, zero-overhead RTL fault injection to the browser simulator (`web/src/studio/od128_engine.mjs` and `web/src/studio/peers.mjs`):**
   - Preserves 100% bit-exact parity with `tools/od128_sim.py` across all 13 repo programs when `fault` is omitted or `'NONE'`, and fails closed on unknown fault identifiers.
   - Accurately models **6 real `E0089` RTL mutants** matching `experiments/rtl_mutation/mutants.py` line-for-line:
     1. `M01_WAIT_OFF_BY_ONE` (`src/m1_engine.v`): `WAIT` terminates 1 cycle early (`wait_left > 2`).
     2. `M04_SET_OE_VAL_SWAP` (`src/m1_engine.v`): `SET` swaps `value[7:0]` and `oe[15:8]` operands (matching the real `E0071` bring-up bug).
     3. `M06_WAIT_PIN_SKIP_CLEARS_SHIFT` (`src/m1_engine.v`): immediate `WAIT_PIN(on_timeout=skip)` clears `shift_active` (the exact `E0073`/`E0089` Z3 Theorem `T1` mutant).
     4. `M10_SHIFT_BIT_ORDER_FLIP` (`src/m1_engine.v`): inverts serial TX `MSB <-> LSB` bit extraction.
     5. `M11_OPEN_DRAIN_OE_BROKEN` (`src/m1_engine.v`): forces `serial_drive_oe = tx_mask` on open-drain logic-1 bits instead of releasing Hi-Z.
     6. `M26_SYNC_SINGLE_STAGE` (`src/m1_input_sync.v`): bypasses the 2nd synchronizer flip-flop stage (`sampled_in <= async_in`, 1-cycle latency instead of 2-cycle CDC sync).
   - Exports `runProgram(...)`, `runFaultComparison(asmSource, opts, faultId)` (running Golden vs. Mutated on identical cycle-by-cycle `uio_in` stimulus and returning `{ faultId, killed, golden, mutated, firstMismatchCycle, mismatchCount, diffs }`), and `runPeerFaultComparison(...)` (combining identical-stimulus pin diffs with live hardware peer decoder verdicts).

3. **Add the `Verification & DV` tab (`web/src/studio/components/VerificationDVView.tsx`) to React 19 Silicon Studio:**
   - Displays the 4 headline DV KPIs (`30/30` mutation kill, `99.78%` toggle / `98.31%` branch / `95.71%` line, `63/63` covergroups / `282,271` edges, `532/532` formal EQY + Z3 `T1`–`T3`).
   - Provides the live **Inject a Real `E0089` RTL Bug** playground with protocol selector, one-click fault pills, verdict badge (`BASELINE GOLDEN — 0 DIFFS` / `KILLED AT CYCLE #N` / honest `SURVIVED ON THIS WORKLOAD` with a one-click jump to a killing workload), side-by-side first-diverging cycle diff table with bit-level XOR highlighting, and an interactive HiDPI dual-trace pin diff canvas in both light and dark themes.
   - Renders the filterable 30-mutant 3-layer kill matrix (filterable by module, complementarity, or live-injectable status, with one-click `Inject ↑` links into the playground), the per-module Verilator 5.051 structural coverage heatmap with collapsible 18-point uncovered audit, and all 8 functional covergroup cards.
   - Adds a compact `Inject RTL Bug →` navigation pill in `LiveLab.tsx` without cluttering the waveform workspace.

## Verification

- `.venv\Scripts\python.exe -B tools\export_studio_data.py` → exports `web/studio/public/studio_data.json` with `dv_verification` (`30` mutants, `18` audited uncovered points, `8` covergroups / `63` bins).
- `cd web; npm run build:studio; npx tsc --noEmit; npm run data:check; npm test` → strict TypeScript 7.0.2 passes (`0` errors), Vite 8.3.3 builds `site/studio/` (byte-identical `studio_data.json`), Atlas checks and `24/24` unit tests pass.
- `node test/test_studio_engine.mjs` → `4/4` pass: `fault='NONE'` remains 100% bit-exact across all 13 programs, all 6 injected faults diverge deterministically on matching presets, and invalid fault IDs fail closed.
- `node test/test_studio_ui.mjs` → Playwright Chromium verifies the `Verification & DV` tab KPIs, 30-row matrix + `Formal-Only` filter, live `M04`/`M01`/`M06` (`KILLED AT CYCLE #139`) fault injection, 18-row uncovered audit, and light/dark renders with `0` console errors and `0` page errors.
- `node test/test_pages_site.mjs` → `4/4` pass.
- `.venv\Scripts\python.exe -B tools\verify_v1_release.py --with-browser` → `PASS_V1_RELEASE_READINESS_AUDIT` with unchanged 20-file production SRAM lock.

## Claim Boundary

D94 is a visualization and interactive fault-injection layer over the retained `E0089`, `E0090`, `E0073`, and `E0077` verification records and the cycle-exact browser simulator. Frozen `v1.0.0` RTL (`src/*.v`), physical layout inputs (`tools/production-profile.json`), and historical evidence files remain completely untouched; fabricated 130 nm IHP silicon remains `NOT_EVALUATED`.
