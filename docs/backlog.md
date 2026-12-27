
# Executable backlog

## Codex research on resident firmware

The [initial contract](specs/resident-io.md) defines the first three workloads and controls.
See the [findings and reproduction commands](reports/resident-io-frontier.md).

| ID | Task | Acceptance | Status |
|---|---|---|---|
| G15-EVENT | Compile recurring event responses | Independent pin oracle, gap sweep, held input, no-event, timeout, reset, host-service comparison | Done · [E0091](../evidence/E0091-resident-io/README.md) |
| G16-SPI | Compile a clock window around each external edge | All byte pairs, both abort polarities and fresh selection, selected stalls, timing counterexamples | Done · [E0091](../evidence/E0091-resident-io/README.md) |
| G17-STREAM | Compile serial predicates with equal sampling times | Exhaustive decisions, long back-to-back run, framing errors, capacity rejection and measured cost | Done · [E0091](../evidence/E0091-resident-io/README.md) |
| G18-FLOOR | Quantify the existing E0072 GPIO-only design after routing | Matched die and memory, three timing corners, physical checks, gate replay of G15 and G17, payload-independence proof with a production counterexample | Done · [E0092](../evidence/E0092-routed-controls/README.md) |
| G19-TOKEN | Check the W16 subclaims at the digital interface | [Token contract](specs/token-stream.md), independent published vectors, exhaustive CRC fields, stuffed and corrupted lines, length and clock controls | Done · [E0093](../evidence/E0093-token-stream/README.md) |
| G20-REPLY | Compile a one-chip IN responder | [Response contract](specs/token-reply.md), all encoded endpoints, timed digital NAK, shared-pin ownership and autonomous rearm | Done · [E0094](../evidence/E0094-token-reply/README.md) |
| G21-PIPE | Move bit preparation off the Manchester output | [Rate contract](specs/manchester-pipeline.md), all raw bytes, both polarities, preamble, feedback controls, 60 MHz block STA | Done · [E0095](../evidence/E0095-manchester-pipeline/README.md) |
| G22-FRAME | Compress a minimum digital Ethernet frame | [Frame contract](specs/manchester-pipeline.md), recover all 576 bits, independent FCS and timing checks, reject overflow | Done · [E0095](../evidence/E0095-manchester-pipeline/README.md) |
| G23-ROUTE | Repair the archived seven-opcode and extended routes | [Physical contract](specs/route-repairs.md), unchanged constraints, electrical audit, equivalence, mutant and dynamic target replay | Done · [E0096](../evidence/E0096-repaired-routes/README.md) |
| G24-MIN | Classify subsets for a full-duplex target | [Subset contract](specs/four-operations.md), accepted and rejected schedules, arbitrary inputs, matched abort/stall probes, formal necessity arguments and a second application | Done · [E0097](../evidence/E0097-four-opcode-controller/README.md) |
| G25-COST | Measure operation count against cells and wires | [Physical contract](specs/four-operations.md), isolated ablation, zero production edits, exact projection proof, three corners, violations and equivalence controls | Done · [E0098](../evidence/E0098-four-opcode-route/README.md) |
| G26-ALL | Classify all 512 v1 subsets | [Classification contract](specs/subset-frontier.md), independent necessity proofs, abort and completion constraints, constructive witnesses and sensitivity controls | Done · [E0099](../evidence/E0099-subset-frontier/README.md) |
| G27-APERTURE | Separate input and output deadlines | [Aperture contract](specs/spi-aperture.md), proof with arbitrary early data, search all receive pins, both orders and both transmit slots, independent check and failing controls | Done · [E0100](../evidence/E0100-spi-aperture/README.md) |
| G28-SPLIT | Price the minimal split-phase controller | [Physical contract](specs/split-five-cost.md), full decoder projection, matched layout, independent electrical check, equivalence, replay and measured price versus G18 and G25 | Done · [E0098](../evidence/E0098-four-opcode-route/README.md) |
| G29-SELECT | Emit a verified SPI image from a timing and resource request | [Selection contract](specs/spi-profiles.md), compact loop alternatives, proof of sampling and protected release, complete subset checks, public execution and rejection boundaries | Done · [E0101](../evidence/E0101-spi-profiles/README.md) |
| G30-GUARD | Recheck both line bits during SE0 and turnaround | [Guard contract](specs/checked-reply.md), retain both failures, prove the new sampling schedule, retest clean endpoints, measure residual blind spots | Done · [E0102](../evidence/E0102-checked-reply/README.md) |
| G31-TIGHT | Search for a construction matching the K=29 lower bound | [Deadline contract](specs/spi-deadline.md), arbitrary histories, full repeated-prefix proof, public sensitivity controls and comparison with E0100 | Done · [E0103](../evidence/E0103-spi-deadline/README.md) |
| G32-BRIDGE | Use a serial classification to choose the SPI payload | [Bridge contract](specs/serial-spi.md), exhaustive input decisions, alternating replies, interrupt and retry, loaded once, measured errors and proof | Done · [E0104](../evidence/E0104-serial-spi/README.md) |
| G33-TIME | Capture a START to STOP interval as a stable result | [Arrival contract](specs/arrival.md), charged feedback, all bins, boundary tests, long runs, independent receiver and a failing pulse | Done · [E0105](../evidence/E0105-arrival-windows/README.md) |
| G34-EXACT | Combine coarse windows with a fast phase measurement | [Arrival contract](specs/arrival.md), proof over all 50 million integer ticks, actual RTL and public gate samples, skew and alias probes | Done · [E0106](../evidence/E0106-exact-arrival/README.md) |
| G35-SHORT | Observe STOP between counter operations | [Interleaved contract](specs/interleaved.md), certify all intervals, audit two-tick coverage, pin and word costs, one-tick failures and full-duration digital traces | Done · [E0107](../evidence/E0107-interleaved-arrival/README.md) |
| G36-STATE | Remove only provably constant register bits from the two minimal subsets | [Physical comparison](specs/constant-state.md), arbitrary-word projection, matched routes, gate proof, control and public tests | Done · [E0108](../evidence/E0108-constant-state/README.md) |
| G37-PULSE | Decode a one-tick event, including a missing observation | [Single sample](specs/single-tick.md), charge deadline and sensing, prove uniqueness, test absence and skew, establish lower bound with its assumptions | Done · [E0109](../evidence/E0109-single-tick/README.md) |
| G38-PINS | Resolve the one-pin gap between the terminal-code bound and the G35 layout | [Eight pins](specs/eight-pins.md), whole-horizon proof, explicit lost observations, full RTL, gates, shortest pulse, absence and a failing control | Done · [E0110](../evidence/E0110-eight-pins/README.md) |
| G39-FOUR | Close the missing four-engine case | [Four copies](specs/four-capture.md), two-pin lower bound, period proof, direct RTL checks, gate controls and all engine-count tradeoffs | Done · [E0111](../evidence/E0111-four-capture/README.md) |
| G40-CLOCK | Compare variation inside a byte | [Two timing contracts](specs/spi-window.md), consecutive high-width bound, at least seven choices per half, arbitrary release and retry checks, RTL and gate comparisons | Done · [E0112](../evidence/E0112-spi-window/README.md) |
| G41-HOLD | Bound independent widths for a held reply | [Held MISO](specs/spi-ceiling.md), construction and exclusion, both decoder rules, class count, wider failing image, two simulators and E0096 gates | Done · [E0113](../evidence/E0113-spi-ceiling/README.md) |
| G42-ROUTE | Price the five-class preserving engine | [Matched flow](specs/held-route.md), decoder inclusion and exclusions, proved period removal, routed equivalence and public SPI replay | Done · [E0114](../evidence/E0114-held-route/README.md) |
| G43-I2C | Test combined I²C transfers on the seven-class engine | [I²C matrix](specs/seven-i2c.md), open-drain timing, independent captures, errors, warm load and repaired gates | Done · [E0115](../evidence/E0115-seven-i2c/README.md) |
| G44-SERIAL | Match the archived SPI and UART controller suites on seven classes | [SPI and UART](specs/seven-serial.md), exact tick comparison, host deadlines, failed controls and gate replay | Done · [E0116](../evidence/E0116-seven-serial/README.md) |
| G45-PAIR | Price two programs on one ISA subset | [UART training](specs/uart-training.md), address bound, ten ROM inductions, SPI replay, all masks, both netlists | Done · [E0117](../evidence/E0117-uart-training/README.md) |
| G46-STORE | Test a 255-word initialized prefix | [Storage contract](specs/dense-store.md), induction, public loader, high addresses, reset, invalid controls, long program and guard faults | Done · [E0118](../evidence/E0118-dense-store/README.md) |
| G47-ROUTE | Route both dense loaders | [Matched IHP costs](specs/dense-store.md), actual DRC and LVS, all corners, equivalence and functional replay | Done · [E0119](../evidence/E0119-dense-route/README.md) |
| G48-BYTE | Compile any 256-entry decision into the SPI service | [Byte contract](specs/byte-reply.md), space bounds, serialized byte sweep, interruption, timing probes and gate replay | Done · [E0120](../evidence/E0120-byte-reply/README.md) and [gates](../evidence/E0119-dense-route/gates.json) |
| G49-CHOICE | Sample only at a specified instant | [Timed choice](specs/timed-choice.md), nine-bit table bound, noisy stream proofs, pulse sweep, arbitrary pauses, nonserial use and faults | Done · [E0121](../evidence/E0121-timed-choice/README.md) |
| G50-COST | Price timed choice against A2 | Matched layout, full electrical checks, equivalence and gate-level comparison | Done · [E0122](../evidence/E0122-choice-route/README.md) |
| G51-CENTER | Revisit A2 delay placement | [Center layout](specs/center-layout.md), price layer-specific sampling, construct a fitting witness and preserve the capacity failure | Done · [E0123](../evidence/E0123-center-layout/README.md) |
| G52-ROWS | Check a 50-bit timed table | [B1 contract](specs/timed-rows.md), all field encodings, public loader, symbolic transition and memory proofs | Done · [E0124](../evidence/E0124-timed-rows/README.md) |
| G53-REUSE | Challenge B1 with timing-critical programs | Independent byte and nine-bit decisions, multi-pin detector, UART training, interrupted and last-tick SPI | Done · [E0125](../evidence/E0125-rows-standalone/README.md) and [E0128](../evidence/E0128-rows-bridge/README.md) |
| G54-LAYOUT | Price B1 physically | Matched routing, quality, equivalent gates and public comparison | Done · [E0126](../evidence/E0126-rows-route/README.md) |
| G55-BUS | Test B1 on open drain | Complete I²C transaction types and error boundaries on identical programs per transaction | Done · [E0127](../evidence/E0127-rows-i2c/README.md) |
| G56-SHARE | Fit a combined transaction into 128 rows | Preserve live operands, check every loop exit and replay against an independent bus target | Done · [E0129](../evidence/E0129-compact-i2c/README.md) |
| G57-PAIR | Bound the information needed for a conditional retry | Distinguish arbitrary request and response pairs after a fixed release, count all observable storage and test omitted channels | Done · [E0130](../evidence/E0130-payload-bound/README.md) |
| G58-STAGE | Forward two live bytes on the chip | Experimental B2, full pin replay, timed retry and acceptance, no per-payload assembly, compare with B1 | Done · [E0131](../evidence/E0131-staged-rows/README.md) and [E0132](../evidence/E0132-payload-exchange/README.md) |
| G59-COST | Price the data connection | Matched functional and physical checks including both positive and negative controls | First layout had one slew violation and was not kept. Layout, proof and gate replay open |
| G60-SKEW | Challenge serial alignment | Exact clock and sample bounds, working extremes and first failing clock ratios on live firmware | Parked. Not started |
| G61-SIZE | Test a smaller outline | Compare pinned digital pin templates and SRAM fit, check route, power connections, timing, equivalence and gates | Parked. [Specified](specs/rows-size.md), no layout |
| G62-REGISTER | Run an autonomous register reader | Live UART index, repeated START, independent received byte and fault recovery | Next after G59. [Specified](specs/live-i2c.md), no firmware |

## Post-`v1.0.0` Programmability Research Programme (`v0.2`, [D86](decisions/0086-adopt-programmability-research-programme-v0.2.md))

Runbook & DAG: [`docs/programme/README.md`](programme/README.md) · Coordinator CLI: [`tools/programme_goals.py`](../tools/programme_goals.py). Wave 1 tasks (`G7`–`G9`) own strictly disjoint file sets and may execute simultaneously across three separate sessions without editing shared index files (`docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`); `G10` chains after all three Wave 1 handoffs pass, and `G11` chains after `G10` to perform the single shared-index rollup.

| ID | Task | Acceptance | Status |
| --- | --- | --- | --- |
| G7-INV-T01 | **Wave 1A (parallel):** Versioned `v1.0.0` capability inventory & immutability audit ([spec](specs/g7-v1-capability-inventory.md)) | Classify all 12 protocol/waveform families, `E0070` event fixtures, and unsupported classes under R1/R4 in `docs/research/v1-capability-inventory.{md,json}`, pass `audit_v1_inventory.py` + negative controls (`E0084` / `D87`), pass `verify_v1_release.py`, and emit verified `docs/programme/handoffs/G7-status.json` | **DONE 2026-12-07 ([D87](decisions/0087-g7-v1-capability-inventory.md), [E0084](../evidence/E0084-v1-capability-inventory/README.md)).** `PASS_G7_V1_CAPABILITY_INVENTORY`: `21` workloads (`11/3/6/1`), `27` re-assembled binaries (`<= 126w`, `0` RTL delta), `20/20` locked inputs, `42` manifests & tags verified (`8/8` pytest, `G7-status.json` verified). |
| G8-ASTRO-T01 | **Wave 1B (parallel):** Offline astronomy timestamp verifier, dual-reader portability & `v1.0.0` trigger boundary ([spec](specs/g8-astronomy-timestamp-demo.md)) | Implement `astro-ts-v1` synthetic fixtures (`CONSISTENT`/`FIXED_OFFSET`/`DRIFT_DETECTED`/`MISSING_FRAME`/`UNRELIABLE_REFERENCE`/`INSUFFICIENT_DATA`), Python reference + clean-room Node.js reader (R3 + mismatch control), conventional baseline diff, Track 2 `v1.0.0` optical-witness trigger boundary (`E0085` / `D88`), and emit verified `docs/programme/handoffs/G8-status.json` | **DONE 2026-12-07 ([D88](decisions/0088-g8-astronomy-timestamp-demo.md), [E0085](../evidence/E0085-astronomy-timestamp-demo/README.md)).** `PASS_G8_ASTRONOMY_TIMESTAMP_DEMO`: Track 1 `6/6` verdicts (`0.0` Py↔JS R3 delta, `2/2` R2 CSV parity, baseline misses documented, `7` fail-closed negative controls); Track 2 `25/128w` optical witness bit-exact (`4/4` scenarios, `22/22` pytest, `G8-status.json` verified). **Requalified 2026-12-09 (PR #21):** Unicode and compact-UTF-8 parity fixes; 43/43 astronomy tests; fresh G8 result and handoff, with the original E0085 run archived unchanged ([record](../evidence/E0085-astronomy-timestamp-demo/requalification-2026-12-09.md)). Merge sync with `main` (`038dfd2`): both maintenance notes preserved, 78 focused tests pass; inherited G10 hash mismatch recorded in `state.md`. Resynced with `main` (`2c68046`, PRs #18/#19); status notes retained below upstream maintenance notes. Lone-surrogate follow-up: escaped adapter values preserved with byte limits intact; 47/47 astronomy tests and fresh G8 demo pass. **Requalified 2026-12-24:** Linux piped-input repair ([record](../evidence/E0085-astronomy-timestamp-demo/requalification-2026-12-24.md)). |
| G9-COMP-T01 | **Wave 1C (parallel):** Comparative programmable-I/O study (PIO, FlexIO, Sail) & executable ISA reference spec ([spec](specs/g9-comparative-programmable-io.md)) | Pin comparative sources in `docs/research/comparative-source-lock.json` (preserving locked `source-lock.json`), publish 4-axis study, author `docs/specs/od128-isa-reference-v1.json`, prove conformance across `assembler.py`, `od128_sim.py`, and `od128_engine.mjs` + mutant control (`E0086` / `D89`), and emit verified `docs/programme/handoffs/G9-status.json` | **DONE 2026-12-07 ([D89](decisions/0089-g9-comparative-programmable-io.md), [E0086](../evidence/E0086-comparative-programmable-io/README.md)).** `PASS_G9_COMPARATIVE_AND_ISA_SPEC`: `6`-source lock, 4-axis PIO/FlexIO/Sail study (`E0055` cited), `9`-op ISA spec (`18/18` encodings, `196` Py↔JS edges, `0` mismatches, `415` checkpoints, `7/7` pytest, `G9-status.json` verified). |
| G10-WORK-T01 | **Wave 2 (chained on G7+G8+G9):** Multi-domain scientific/educational workloads & R5 `v2` evolution RFC ([spec](specs/g10-scientific-workloads-and-v2-rfc.md)) | Evaluate >= 2 additional distinct benign scientific/educational workloads under R1/R2, catalog recurring `v1.0.0` boundary failures, author R5 `docs/research/v2-evolution-rfc.md` (`E0087` / `D90`), pass `verify_v1_release.py`, and emit verified `docs/programme/handoffs/G10-status.json` | **DONE 2026-12-07 ([D90](decisions/0090-g10-scientific-workloads-and-v2-rfc.md), [E0087](../evidence/E0087-scientific-workloads-and-v2-rfc/README.md)).** `PASS_G10_WORKLOADS_AND_V2_RFC`: `3` distinct benign domains (`34w` edu bench, `24w` CASPER sync+host log, continuous ring-stamper boundary probe) bit-exact on `0x22`; R5 RFC adopts `PROPOSE_BOUNDED_V2_BRANCH` post-18-Jan-2027 (`9/9` pytest, `G10-status.json` verified). |
| G11-REP-T01 | **Wave 3 (chained on G10):** Version-specific research report, programme verifier & shared-index rollup ([spec](specs/g11-programmability-research-report.md)) | Publish `docs/reports/programmability-research-v0.2-report.md` (with negative results & collaboration gate), ship `tools/verify_research_programme.py` (`E0088` / `D91`), perform the single rollup into `state.md`/`goals.md`/`backlog.md`/`research-ledger.md`/`evidence/README.md`, and emit verified `docs/programme/handoffs/G11-status.json` | **DONE 2026-12-07 ([D91](decisions/0091-g11-programmability-research-report.md), [E0088](../evidence/E0088-programmability-research-report/README.md)).** `PASS_G11_PROGRAMMABILITY_RESEARCH_REPORT`: `v0.2` report published, `tools/verify_research_programme.py` + fail-closed tamper tests passing, `verify_v1_release.py` green, shared-index rollup complete (`ALL_GOALS_COMPLETE`, `G11-status.json` verified). 2026-12-09 follow-up covers consistent Git hashes and verbose failure reports without Git metadata. |
| V2-REARM-PREP | Compare autonomous rearm against the measured [resident v1 host-service baseline](../experiments/event_program/warm-rearm-baseline.md), not continuous cold reload. | **Baseline verified in simulation.** After submission, implement/test the rearm-only ablation before a FIFO or timestamp counter. |

## Technical review and next engineer-day

| ID | Task | Acceptance | Status |
| --- | --- | --- | --- |
| SEC-PR19 | Close alternate-codec decompression bypass in the protocol-pack netlist reader | Reject unsupported codecs before opening a member; preserve stored/DEFLATE bytes and the qualified netlist digest | **LOCALLY VERIFIED 2026-12-09.** BZIP2/LZMA 9 MiB expansion controls rejected before decompressor creation; eight oracle tests pass on Python 3.9.6 and 3.14.10, including unknown codecs and understated metadata. Pinned Linux workbench rerun remains unavailable on this host. |
| V1-PROTO-T01 | Decide `v1.0.0` silicon continuity & expand zero-RTL proof to 12 families (`I²S` stereo audio + `DMX512-A`) | Retain frozen `v0.1.0` (`20/20` locked inputs), qualify `i2s_stereo_tx.asm` (30w, 1 MHz BCLK, Philips 1-BCLK offset) and `dmx512_tx.asm` (18w, 92 µs BREAK, 12 µs MAB, 250 kbaud 8N2) with byte-identical traces across Icarus RTL, Verilator RTL, and submitted `v0.1.0` netlist, plus live React 19 Studio peers | **DONE 2026-12-07 ([D84](decisions/0084-qualify-i2s-dmx512-and-freeze-v1-silicon.md), [E0082](../evidence/E0082-v1-audio-lighting-protocols/README.md)).** `16/16` cases byte-identical across Icarus (`9.83 s`), Verilator (`23.93 s`), and `v0.1.0` netlist (`22.76 s`); live I²S DAC VU-meter & DMX512 dimmer peers verified in Playwright. |
| V1-REL-T01 | Ship one-command `v1.0.0` judge verifier, release notes, and synchronized front-door submission/Pages docs | Add `tools/verify_v1_release.py` auditing all 20 locked inputs, 16 evidence manifests (`E0045`–`E0082`), Studio/Atlas parity, and tests; write `docs/releases/v1.0.0.md` and sync `README.md`, `docs/submission.md`, `docs/info.md`, `docs/ai-use.md`, and `site/index.html` | **DONE 2026-12-07 ([D85](decisions/0085-adopt-v1-release-readiness-verifier.md), [E0083](../evidence/E0083-v1-release-readiness-audit/README.md)).** `PASS_V1_RELEASE_READINESS_AUDIT` (`11/11` gates + `16/16` manifests in 15 s); all front-door docs & Pages showcase synchronized. 2026-12-23 follow-up: setup documented in `README.md`; missing prerequisites are named and still fail. |
| SIGNOFF-PDN-T01 | Audit final tapeout ODB 144-bridge SRAM PDN, run 5-scenario OpenROAD PDNSim stress + severed-bridge ablation, and bound DC EM | Verify `104/104` SRAM supply pins & `144` bridges in final post-route/post-fill ODB (`0` shorts), map `~93k` voltage nodes/rail, stress under `Fmax` & `100%` toggle surge, causally ablate `75%` of bridges in scratch ODB, and compute distributed AlCu DC EM margin | **DONE 2026-12-06 ([D81](decisions/0081-audit-final-odb-pdn-ir-drop-ablation-and-em.md), [E0079](../evidence/E0079-pdn-ir-drop-and-em-signoff/README.md)).** `104/104` SRAM pins, `144` bridges, `0.3 µm` min M4 spacing, `1.499 mV` (`0.139%`) combined `100%` surge sag, **`+24.7%` penalty** when 75% bridges severed (`1.869 mV`), `16.7×` surge / `33.5×` nominal DC EM margin. |
| SIGNOFF-CTS-T01 | Extract physical CTS clock-tree graph, 3-corner skew, industrial OCV failure cliffs, SI slews & antenna repair signoff | Walk final ODB CTS graph (`clk`→buffers→sinks), measure 3-corner OpenSTA FF+SRAM arrivals, sweep symmetric OCV `±0%..±45%` to find exact Setup & Hold zero-crossings, audit worst signal slews & pre/post diode antenna violations | **DONE 2026-12-06 ([D82](decisions/0082-audit-physical-cts-ocv-cliffs-and-si-antenna.md), [E0080](../evidence/E0080-cts-ocv-si-antenna-signoff/README.md)).** `76` CTS buffers + `28` dummies → `354` sinks (`186.1/121.8/81.3 ps` Slow/Typ/Fast skew), **Hold OCV cliff `±13.08%` (`2.6×`)**, Setup OCV cliff `±42.24%` (`8.4×`), worst slew `1.668 ns` (`0` DRV), antenna `7 → 0` violations (`15` diodes). |
| SIGNOFF-FND-T01 | Run KLayout 2D local CMP density, 3-chip official IHP KLayout DRC, pure clock-launched critpath SDF, and upgrade React 19 Studio with die overlays + 5th signoff tab | Compute `18×8` `100 µm` + `800 µm` CMP windows (`0` overfill), verify `0` violations across `327` `ihp-sg13cmos5l.drc` rules on all 3 routed chips, measure pure clock-launched `_7498_/D` SDF arrival & breakdown, and pass Playwright across all 5 Studio tabs + die overlays | **DONE 2026-12-06 ([D83](decisions/0083-audit-local-cmp-density-critpath-sdf-and-klayout-drc.md), [E0081](../evidence/E0081-cmp-density-critpath-sdf-drc/README.md)).** `0` CMP overfill, `3/3` chips `0` KLayout DRC across `327` rule categories, pure clock-launched `_7498_/D` = `12.20 / 7.24 / 4.52 ns` (Slow fails `100 MHz`, Typ `166.7 MHz`), 5-tab React 19 Studio + PDN/CTS/CMP overlays verified. |
| LOWER-EQY-T01 | Formally prove RTL↔placed-and-routed CMOS5L equivalence across all 3 routed chips + single-gate mutant | Generate Liberty-derived formal Verilog for all 50 used SG13CMOS5L stdcells, evert `RM_IHPSG13_1P_256x32` SRAM boundary pins, prove `0` unproven `$equiv` cells on `v0.1.0`, `od128-min`, and `council 2'b11`, and catch a single-gate mutant negative control | **DONE 2026-12-06 ([D79](decisions/0079-prove-formal-rtl-to-routed-cmos5l-equivalence.md), [E0077](../evidence/E0077-formal-rtl-to-routed-eqy/README.md)).** Closes E0047's skipped `Yosys.EQY` step: `v0.1.0` (`532/532`), `od128-min` (`516/516`), and `council 2'b11` (`532/532`) all `PROVEN_EQUIVALENT` (`0` unproven); single-gate mutant (`_3780_` `inv_1→buf_1`) caught (`388` unproven). |
| LOWER-PHYS-T01 | Audit GDSII lithography masks, Magic SPICE MOSFETs, SPEF RC, DEF Metal2–4 tracks, 3-corner SDF timed sim, and rebuild Silicon Studio in React 19 + TS 7 | Run KLayout 0.30.12 GDS audit on all 3 chips, Magic SPICE + PDK CDL transistor inventory, SPEF top-10 RC nets, DEF Metal2–4 track extraction, 3-corner Icarus `-gspecify` SDF timed sweep (`0` SDF errors), and ship strict TypeScript 7 React 19 Studio passing Playwright across all 4 tabs | **DONE 2026-12-06 ([D80](decisions/0080-audit-gds-spice-spef-and-sdf-timed-postroute.md), [E0078](../evidence/E0078-gds-spice-spef-sdf-audit/README.md)).** `265,850` MOSFETs (`560.39 mm` gate width), `38.76 pF` / `737.39 kΩ` SPEF, `10` GDS mask layers, 3-corner SDF (`4,233` cells / `13,788` IOPATHs, Slow breakdown `125 MHz`, Typ `200 MHz`), React 19 Studio passes `tsc --noEmit` + Vite 8 + Playwright (0 errors). |
| SILICON-T01 | Post-route 3-corner OpenSTA `Fmax`/power/hold-cliff & DEF die extraction (`v0.1.0`) | Reproduce E0047 signoff slacks exactly in OpenSTA 2.7.0 on 6.28 MB SPEF, measure full-chip & R2R `Fmax`, hold uncertainty cliff, 3-corner power sweep, RTL critical-path endpoint, and extract all 4,680 placed cells from routed DEF | PR #22 adds a [Tcl path regression](../test/test_routed_pareto_security.py). **DONE 2026-12-06 ([D76](decisions/0076-characterize-postroute-fmax-power-and-die-layout.md), [E0074](../evidence/E0074-postroute-silicon-characterization/README.md)).** Slow/Typ/Fast Full `Fmax` = `69.42 / 89.98 / 98.94 MHz` (R2R `69.42 / 112.16 / 172.88 MHz`); hold cliff `0.371 ns`; critical path `store.program_memory/A_DOUT[24]` (5.415 ns) → `store.read_present`; typ 50 MHz power `1.652 mW`. |
| ROUTED-PARETO-T01 | Close full-flow 130 nm CMOS5L LibreLane PnR & post-route GL sim for `od128-min` (7-op) and `council 2'b11` | Run exact `SramPortsClassic` 8×4 RTL-to-GDS flow + KLayout DRC + Netgen LVS + 3-corner OpenSTA + Icarus post-route GL sim on both variants under isolated `build/`; preserve all 20 locked `v0.1.0` production inputs | **DONE 2026-12-06 ([D77](decisions/0077-close-routed-cmos5l-pareto-and-spi-extension.md), [E0075](../evidence/E0075-routed-cmos5l-pareto/README.md)).** Both pass `0/0/0` Route/KLayout DRC/LVS + 3-corner STA + post-route GL sim (`7/7` & `6/6`). `od128-min` cuts routed stdcells `−5.75%`, wire `−12.22%`, boosts slow `Fmax` to `71.73 MHz` (routed `H3` falsification); `council 2'b11` flips sign after PnR (`+5.28%` stdcells, `63.82 MHz` slow `Fmax`, `+0` FFs). |
| Z3-COMP-T01 | Build Z3 SMT optimal temporal protocol compiler & interactive Silicon Studio (`site/studio/`) | Synthesize timing-certified programs across `12.5–89.98 MHz`, prove WS2812B min clock & 10BASE-T UNSAT bounds, verify 10/10 binaries on Icarus RTL, and ship bit-exact browser Silicon Studio verified against `od128_sim.py` and Playwright Chromium | **DONE 2026-12-06 ([D78](decisions/0078-qualify-z3-temporal-protocol-compiler.md), [E0076](../evidence/E0076-z3-temporal-compiler/README.md)).** WS2812B min clock = `5.0 MHz` (`12.5 MHz` FabricFox SAT); Manchester `H_min=5` (`5.00 / 6.94 Mbit/s`, 10BASE-T UNSAT < 100 MHz); 10/10 RTL match; `site/studio/` passes bit-exact JS engine cross-check and Playwright UI verification (0 console errors). |
| PARETO-T01 | Map complete 10-variant IHP 130 nm CMOS5L ISA Pareto frontier (`H3`) & verify frontier variants in RTL | Exact E0049 calibration match on pinned SG13CMOS5L PDK, 10 isolated complete-chip variants covering single-feature ablations, 7-op `od128-min`, 5-op GPIO floor, and 0-FF `WAIT_PIN[25:24]=2'b11` extension, plus Icarus functional proofs of `od128-min` and dynamic-`TX0` SPI target | **DONE 2026-12-06 ([D74](decisions/0074-measure-cmos5l-isa-pareto-frontier.md), [E0072](../evidence/E0072-isa-pareto-ablation/README.md)).** `H3` falsified: `od128-min` saves `−13.47%` logic / `−16` FFs (`10/10` families ≤ 128w); `WAIT_PIN[25:24]=2'b11` costs `+0` FFs / `−368.74 µm²` and enables 88w dynamic-`TX0` SPI target (100 ns CS release); `v0.1.0` remains frozen. |
| SIM-FORMAL-T01 | Build full-ISA `od128-sram-v1` host simulator + differential fuzzer + SymbiYosys Z3 control-flow proofs | Zero-dependency `tools/od128_sim.py` with VCD export passes 0-mismatch differential fuzzing on Icarus RTL, Verilator RTL, and submitted `v0.1.0` netlist; SymbiYosys + Z3 proves T1/T2/T3 by unbounded k-induction with covers and caught mutant | **DONE 2026-12-06 ([D75](decisions/0075-qualify-full-isa-simulator-and-formal-control-theorems.md), [E0073](../evidence/E0073-full-isa-sim-and-formal/README.md)).** 0 mismatches across 30,053 RTL edges (Icarus & Verilator identical) and 9,087 submitted-netlist edges; Z3 prove/cover/mutant all pass; 15/15 Chromium Playwright Atlas checks pass. |
| MANCH-T01 | Qualify zero-RTL self-clocking Manchester TX + per-bit CDR RX and fix Atlas `SET` decode swap | Arbitrary `TX0` 0-skew Manchester TX, single-wire per-bit CDR RX (+19%/−14% drift), end-to-end TX→RX loopback, and negative controls match byte for byte across Icarus RTL, Verilator RTL, and submitted `v0.1.0` netlist with zero hardware edits; fix `web/src/model.ts` `SET` `[15:8]`/`[7:0]` swap and lock tests to `tools/assembler.py` | **DONE 2026-12-06 ([D73](decisions/0073-qualify-self-clocking-manchester-and-fix-atlas-set-decode.md), [E0071](../evidence/E0071-manchester-cdr/README.md)).** `manchester_tx` (92w) and `manchester_rx` (65w) pass 24/24 cases identically on Icarus RTL, Verilator RTL, and submitted `v0.1.0` netlist (`2a0304ae...`); Atlas `SET` swap fixed and locked (24/24 tests). |
| CI-T01 | Separate verification and packaging in TeamCity | Each result has a named job and downstream firmware consumes the published SRAM report. Verify G10 and G11 receive producer digests on the next pipeline run. | [Job graph, responsibilities and handoff](teamcity.md) |
| EVENT-T01 | Compile bounded input-dependent GPIO programs | Distinct deployments, finite deadlines, byte readback and independent edge checks | **Done, digital.** Ten cases on each of three backends. [E0070](../evidence/E0070-event-program/README.md) |
| SPI-SELECT-T01 | Evaluate a 20-test SPI timing shortlist | Hold out each command, compare against random and nearest-edge selection, and reproduce the observed peaks | **Done.** The tree missed the worst case in all four held-out comparisons. Three peak schedules reproduced in Icarus RTL, Verilator RTL and the submitted gate-level netlist. [E0069](../evidence/E0069-spi-test-selection/README.md) |
| REV-T01 | Three-hour multidisciplinary review of the released chip | Preserve original inputs, independently assess nine disciplines, exchange challenges, test alternatives and commit a source-backed disposition with follow-up experiments | **DONE.** Findings, debate, validation and follow-up trials are filed in [E0049](../evidence/E0049-review-council/README.md) and the [council report](reports/2026-11-24-technical-review-council.md). |
| HOST-T01 | Add a cold transport for the continuously selected design | A caller can load and verify the exact image through named clock, pin-direction and peer-isolation operations. Wrong-byte, early-run and unsafe ownership cases fail. Attach the actual backend and its evidence level. | **DONE, digital.** The user command, four interlock controls and 55 G3 / twenty G5 cases passed under [D52](decisions/0052-engineering-first-powered-loader.md). [E0050 evidence](../evidence/E0050-powered-cold-loader/README.md) |
| BENCH-T01 | Measure one receiver-end handoff | Calibrate driven/released states, confirm peer isolation through readback, capture line release and decode one complete transaction on a named fixture. For UART, deliver two distinct bytes within the measured host-service bound. | **Partial, physical (analog branch deferred under [D69](decisions/0069-prioritize-submission-readiness-and-live-demo.md)).** Two remote boards delivered both bytes within the bound. Weak bias gave identical readings for driven high and commanded release. Deferred rather than purchasing scope instrumentation for an FPGA surrogate. [E0052](../evidence/E0052-remote-uart/README.md) · [Access check](../evidence/E0053-uart-baud-offsets/README.md#remote-instrument-access) |
| FPGA-T01 | Rehearse the UART bench on the FabricFox v2 breakout design | Strict route, equivalent program store, readback and two-frame delivery at decoded FPGA package pins, adverse controls and a repeatable configuration | **DONE, offline.** 50 MHz failed timing. The strict 12.5 MHz route, all 32 program bytes, two frames, adverse controls and clean bitstream reproduction passed. [E0051](../evidence/E0051-fabricfox-uart/README.md) · [D53](decisions/0053-rehearse-uart-on-fabricfox.md) |
| REMOTE-T01 | Run the UART receiver on a public FabricFox from Docker | Physical program readback, two delivered bytes, framing and corrupt-write controls, measured service intervals and a fresh cold start on a named board | **DONE.** Two physical boards passed, including a second payload pair and fresh cold starts. The original host missed its service bound. [D54](decisions/0054-run-uart-on-public-fabricfox.md) · [E0052](../evidence/E0052-remote-uart/README.md) |
| REMOTE-T02 | Verify physical two-byte delivery at programmed baud offsets | Capture the pad waveform at three rates and three launch delays, check bytes, faulty stops and the deadline for the actual rate | **DONE.** Across two boards 20 valid pairs passed, four malformed pairs were rejected, and the fast case's largest host bound was 112 µs against 340.32 µs. [D55](decisions/0055-measure-physical-uart-baud-offsets.md) · [E0053](../evidence/E0053-uart-baud-offsets/README.md) |
| REMOTE-T03 | Run the UART with independent physical oscillator roots | Verify the transmitter clock source, capture the FPGA receiver clock alongside the wire, report an untrimmed preset, two payloads, rate offsets, bad stops and the host deadline | **DONE.** Both boards passed the untrimmed preset. Across three sessions 15 valid pairs delivered and six malformed pairs were rejected. Loader and wiring failures are retained. [D56](decisions/0056-test-uart-with-independent-oscillators.md) · [E0054 evidence](../evidence/E0054-separate-oscillators/README.md) |
| SPI-TARGET-T01 | Compare VM and one-SM PIO firmware on the same external requester | Score full replies, quiet command phases, selected-clock timeouts and a fresh command after a 160 ns abort handoff | **Comparison complete.** In E0055 the revised VM passed 384/384 reselections and 0/32 selected-clock pauses. The original VM passed 0/384 and 32/32 respectively. PIO passed 28/28 normal replies and 0/384 reselections. The combined firmware follow-up is SPI-TARGET-T02. [D57](decisions/0057-compare-spi-target-firmware.md) · [E0055 and next criteria](../evidence/E0055-spi-target-comparison/README.md) |
| SPI-TARGET-T02 | Fit abort/reselect and selected-clock recovery in one released VM program | At most 128 words, the same six pins, all 736 E0055 schedules, stable released timeout by 2 µs, and a complete opposite command after a 160 ns abort handoff | **DONE, digital.** The 126-word image passed all 384 reselections and 32 pauses, plus 1,952 additional schedules. Worst release on the 960 edge-adjacent aborts was 140 ns. [D58](decisions/0058-combine-spi-abort-and-watchdog.md) · [E0056 traces and limitations](../evidence/E0056-spi-target-watchdog/README.md) |
| SPI-TARGET-T03 | Exercise aborts and selected-clock stalls on a remote FPGA | Physical cold load, simultaneous requester/MISO/enable/clock capture, original deadlines, clock-scaled controls and measured handoff sweep | **Board 4 digital capture complete.** 0/384 handoffs and 0/32 stalls passed the original timing at 12.5 MHz. At fourfold-slower timing all 384 later-abort handoffs, 32 stalls and 64 standalone fixed-clock aborts passed. [D59](decisions/0059-exercise-spi-recovery-on-fabricfox.md) · [E0057 raw captures and operating limits](../evidence/E0057-remote-spi/README.md) |
| SPI-TARGET-T04 | Measure physical MISO turnoff at the target branch | Use a calibrated drive-state discriminator and named requester/load. Capture CS, the enable witness and branch response. Require both previously driven polarities to clear the receiver's turnaround budget including measurement uncertainty. | **Deferred under [D69](decisions/0069-prioritize-submission-readiness-and-live-demo.md) (partial, physical).** GPIO20 and GPIO28 retained the old bit through 24/24 opposing-bias reselections. Measuring iCE40UP5K turnoff across scope probes characterizes the FPGA surrogate, not IHP 130 nm silicon; retained open as a documented electrical boundary. [E0065 controls and captures](../evidence/E0065-spi-branch-bias/README.md) · [E0067 probe loading](../evidence/E0067-probe-loading/README.md) |
| I2C-GUARD-T01 | Compare the 96-word release and 108-word timing guard | Match all 159 historical guard/control traces and the 172 image pairs across two RTL simulators and the submitted functional netlist. Score deadline failures and full program readback. | **Done, digital.** All three backends agreed on 347 cases each. The guard delayed commanded SDA by 480 ns in the original transaction without increasing transaction duration. [D60](decisions/0060-qualify-i2c-guard-and-measure-handoffs.md) · [E0058](../evidence/E0058-i2c-guard/README.md) |
| I2C-BENCH-T01 | Qualify the guard at the receiver | On a named load, record unfiltered SDA/SCL, drive commands, input thresholds and timing uncertainty. Check data validity, edge order and rise time for both images. | **Deferred under [D69](decisions/0069-prioritize-submission-readiness-and-live-demo.md) (partial, physical).** The FPGA commanded the correct clocks on 54 transfers; GPIO18/19 gave 12/12 raw decodes; 16 native stretched reads succeeded and 8 timeouts halted at 4.00016 ms. Keep the 96-word release selected; analog threshold sweep deferred. [First trial](../evidence/E0059-remote-i2c/README.md) · [Crossover](../evidence/E0060-i2c-receiver/README.md) · [Physical stretch](../evidence/E0064-i2c-target-stretch/README.md) |
| ONEWIRE-BENCH-T01 | Run the optional 17-slot DS18B20 power query | Capture reset/presence, `CC B4` and the seventeenth slot at the device. Expect one for external power and zero for parasite power. Retain absent-device and stuck-bus controls. | **Optional / ready for low-cost local demo.** The FPGA exchanged 17 slots with an RP2350 peer; standalone Pico reference verified both power modes and fault rejections. Optional ~R160–R200 physical DS18B20 + live demo capture remains available if desired under [D69](decisions/0069-prioritize-submission-readiness-and-live-demo.md). [Error controls](../evidence/E0061-onewire-board-controls/README.md) · [FPGA exchanges](../evidence/E0062-onewire-peer/README.md) · [Reference checks](../evidence/E0066-pico-sensor-reference/README.md) |
| BENCH-T02 | Qualify the proposed local receiver wiring for a board trial | Trace all 26 pins from the retained configurations through the published headers, run cold loads and positive/adverse traffic, prepare the real sensor identity check and acquisition. | **Done, schematic and simulation.** All three archived images passed on two executions. The standard Pico exposes every host signal and all four sensor jobs cross-compiled. [E0063 hookup and evidence](../evidence/E0063-local-breakout/README.md) |
| SHUTTLE-T01 | Audit custom SRAM physical flow against Tiny Tapeout CMOS5L policy and refresh front-door docs | Compare `SramPortsClassic`/`sram_magicrc.tcl` against official Tiny Tapeout CMOS5L SRAM example and live `ttihp27a`/`tt-support-tools`; restore Atlas CI; refresh `README.md`, `docs/info.md`, `docs/submission.md`, and owner defense walkthrough without breaking the 20 locked inputs | **DONE 2026-12-02.** Atlas CI fixed (`baf6cae`), [shuttle-policy audit](research/shuttle-policy-audit-2026-12-02.md) + [2026-12-02 rule recheck](research/rule-reviews/2026-12-02.json) recorded (`335cfe1`), front-door docs refreshed (`004e2d8`), [`od128-sram-defense.md`](learning/od128-sram-defense.md) added (`4e58309`), and active 8×4 `upstream-canary` + secondary docs/Atlas UI synced (`974780d`, `fb41eff`). |
| VERS-T01 | Qualify Path 1 firmware-only protocol versatility pack (WS2812B, JTAG TAP, PS/2 RX) on frozen `v0.1.0` | Assemble cleanly under 128 words with zero RTL or physical-lock edits; pass independent wire-level oracles, negative controls, both RTL simulators, and the submitted `v0.1.0` CMOS5L gate-level netlist with byte-identical traces; add CI workflow and compact evidence | **DONE 2026-12-02 ([D70](decisions/0070-qualify-firmware-protocol-versatility-pack.md), [E0068](../evidence/E0068-protocol-versatility-pack/README.md)).** `ws2812b_tx` (18 words), `jtag_tap_scan` (60 words), and `ps2_rx` (24 words) pass all 24 positive/negative cases with identical public-pin traces across Icarus RTL, Verilator RTL, and submitted `v0.1.0` gate-level netlist (`2a0304ae...`). |
| PAGES-T01 | Publish public GitHub Pages showcase and live Protocol Atlas | Deploy static project overview at `/` and unmodified Protocol Atlas at `/atlas/` via SHA-pinned Actions workflow; verify contrast, links, theme sync, and live HTTPS load without touching the 20 locked physical inputs | **DONE 2026-12-02 (`6491dbd`, run [46951263120](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/46951263120)).** Live at [https://kg-khangelani.github.io/protocol-emulator-asic/](https://kg-khangelani.github.io/protocol-emulator-asic/) and [`/atlas/`](https://kg-khangelani.github.io/protocol-emulator-asic/atlas/); repo homepage updated; 23 Atlas unit tests, 15 Atlas Playwright checks, 3 Pages checks, and live Chromium HTTPS check pass. Added regression coverage for push-only publication and job permissions on 2026-12-09. |
| ENTRY-T01 | File the competition entry | Match the prepared repository, release and verification material to the final organizer form; confirm shuttle intake mode, 90-day Actions artifact expiry (~2027-03-26 for the official 0x24 build vs. March 2027 shuttle) and D46 `MAGICRC` disclosure; retain entry confirmation | Packet rewritten for 0x24 on 26 December (D136); the form opened 2026-12-24. The title is settled. `54b424a` (0x23) and `99596a8` (0x22) stay as fallbacks. Sending the entry is open. Recheck by 11 January 2027 and before filing. Published deadline is 18 January 2027. [Submission packet](submission.md) · [Shuttle audit](research/shuttle-policy-audit-2026-12-02.md) |

G6 and M0-T01 are deferred until the owner explicitly resumes them. A separate reader study can
test the public documentation. A compatible USB/FPGA/board fixture and a real
operator are prerequisites only for claims that depend on their measurements.

## Completed bounded experiment

| ID | Task | Acceptance | Status |
|---|---|---|---|
| G5-T01 | Triggered irregular waveform and one controlled timing fault using firmware alone | D50: frozen 20-word programs, literal oracle, 21 public cases in both simulators, clean reproduction and unchanged G3/physical inputs within two working days | DONE 2026-11-15: original CI43697229433, clean reproduction, G3 continuity and five rehashed evidence controls pass. Windows/Linux packages and standalone checks agree; all 22 v0.1.1 assets, publisher/image identity and ten tag workflows / 23 jobs pass. E0048 completion audit closes the frozen goal |

## Announcement review

| ID | Task | Acceptance | Status |
|---|---|---|---|
| DOC-T01 | Recheck the announced update and reconcile the submission packet | Compare a fresh S1 response with the retained G4 observation; record implications and preserve qualified inputs | DONE 2026-11-24: identical HTML digest despite changed response timestamps; no requirement change found. Dated comparison retained and completed G5 example added to the current packet. Final entry still awaits the form. |

Priority is set by [the six goals](goals.md), adopted in
[D32](decisions/0032-goals-to-submission-readiness.md) on 2026-11-12.
**G1 is complete.** D35 selects compact10's qualified
experimental physical pilot for the next integration step. At 29f4b73 it passes
GDS/routed metrics, all ten official prechecks and twelve real-netlist public
groups with 1,052 unchanged SPI records. P saves 13.1456% routed standard-cell
area but fails one fanout limit; its dependent jobs are skipped. E0031 retains
both original archives, matched configurations and earlier unsuccessful trials.
Alpha.5 publishes both candidates' evidence; all 28 release assets, exact image
identity and anonymous access are verified. All six tag workflows pass.

**G2 is complete as of 2026-11-13**, with verified steps committed throughout.
Current checkpoint: E0045's run43348171110 passes GDS, all ten prechecks and
all eighteen public-netlist groups. Windows/native replays verify 1,713 original
files and 55 producing inputs; all five corruption controls are rejected.
D48 adopts the exact source/physical inputs; 127 repository tests, style,
generic synthesis, exact regeneration and the 23-data/fifteen-browser atlas
checks pass. Clean actual-default-command run43361418837 at 75c1e7d passes
all eight stages; its 1,922 original files, 329 producing inputs and frozen
Linux replay pass audit. Alpha.6 and its public package are verified: 28
asset downloads, 1,369 committed bundle members, exact source/image/version
identity and all eight tag workflows pass. E0045/completion-audit.json closes
the nine-workload matrix and every G2 requirement. **G3 is complete on 2026-11-13:**
the assembler and public loading/examples pass clean-clone and Windows/Linux
CI qualification at `0297655`, with original records and 351 producing inputs
audited. Alpha.7's 23 public downloads, 73 bundle members and matching workbench
image are verified; all nine tag workflows / 22 jobs pass. E0046's completion
audit closes all four engineering checks. **G4 is complete on 2026-11-14**:
D49 freezes the unchanged core in E0047. Both clean official runs pass their
physical, ten-precheck and eighteen-group public-netlist gates. Original archives,
Windows/Linux replays, nine controls per run and complete reproduction pass;
current guides are ready. Stable v0.1.0, all 35 public assets, standalone
examples, platform-identical packages and the matching workbench image are
verified; all nine tag workflows pass. E0047/completion-audit.json closes
all five checks. No competition entry has been submitted.

### Retained historical checkpoints

The following records preserve earlier results and their then-open gates;
the checkpoint above describes current production.

D36/E0032 freezes/tests the independent I2C oracle: 19 groups, 3,902 observations
and 53 retained witnesses. E0033 measures unchanged compact10: ten identical
records per simulator, ten-word bounded cleanup, expected held-SDA faults and
122-word literal write footprint versus a real ten-word store.
E0034 confirms existing SHIFT_STEP receive reuse: nine words,
268 identical records per simulator, all bytes and four rejected controls;
98,619.329 Hz, no full I2C framing or cleanup qualification.
D37/E0035 now advances od128: both simulators agree on 1,160 complete I2C records
and pass twelve public kernel/UART/SPI groups with 1,052 unchanged SPI records.
Current boundary checks, scoped instruction proofs and cleanup equivalence pass.
The 96-word combined image uses a real 128-word store, versus 211/255 literal
words. E0036 audits all three clean 31ebf82 G2 jobs and their downloaded
archives; both candidates now pass the full I2C matrix in both simulators.
Complete partitioned store induction now passes 652/1,287 assertions with
checked reset-reachable mutations. The exact eighteen-group selection passes
both simulators at e2ff52e. literal255 fails pinned 8x4 placement at 111.564%
adjusted utilization. od128 maps to 39,806 cells / 564,744.3984 square micrometres
but fails global routing with GRT-0228 congestion; dependent jobs are skipped.
E0036 retains original archive identities, runtime/configuration checks and
failure logs. All five clean
d3c340f CI gates and downloaded-evidence audits pass, including the complete
100-task store run. D38/E0037's explicit byte-lane store passes all 652 assertions
and both reset-reachable mutation controls. Both simulators pass all eighteen
public groups with exact reference records; retained replay and physical
staging preflight pass. All seven e5eef5b CI jobs pass and both new-candidate
archives are audited. Physical run43241097269 at 869ee34 fails global routing
with GRT-0228 congestion; precheck/netlist jobs are skipped. Verified archives
measure 40,242 mapped cells / 561,244.4208 square micrometres, only 0.620% less
mapped area than original od128. E0037 retains the failure and unchanged inputs.
A separate shared-read screen saves 37.64% generic cells from D38; both its
conditional store and reset-reachable complete-chip equivalence pass. Qualify
its public behavior before any separate physical trial. D39/E0038 freezes the
new candidate; its fresh complete-chip proof/reset base and all three public
mutation controls in both simulators pass. Both simulators now pass all eighteen
public groups with identical records. The 1,030-file retained replay, ten audit
corruption controls and physical staging preflight pass. All nine b774915 CI
jobs pass and both shared-candidate ZIPs are audited. Physical run43249867361
at 426cea1 maps to 34,683 cells / 477,788.2578 square micrometres, saving
15.3974% mapped area versus original od128, but fails global routing with
GRT-0228 congestion. E0038 retains the verified failure; dependent jobs are
skipped. D41/E0040's banked-read screen passes complete-store equivalence,
reset and both simulators' port/mutation checks, but adds 2.5113% generic
cells. Matched pinned mapping reproduces D39's original cost exactly and
shows 5.20216% more area for the banked candidate; set it aside without routing.
E0041 retains the first clock-spacing timeout at 1,200 seconds / iteration
40/50. The separately declared 2,400-second follow-up finishes with 159,781
overflow / 152.09% Metal3 usage. Stop the clock-spacing-only branch. Next,
declare and test synchronous SRAM loading/fetch semantics before a separate
candidate and physical-flow decision. Acceptance limits remain unchanged.
D42/E0042 now declares 0x22 clocked program reads and implements the real SRAM
candidate. Compositional engine/reset and arbitrary-word real-memory proofs
pass, with four coverage witnesses and a checked stale-lane fault. Both
simulators pass store-port checks and expose four actual faulty variants.
The historical 22-group suites and retained screen replay pass; both earlier
whole-chip timeouts remain visible. Both simulators now pass all 30 SRAM groups
and exact reference records plus the 44-byte bank control. The 994-file replay
passes. Matched mapping reproduces D39's reference exactly and measures
102,578.259 square micrometres including SRAM, 78.5306% lower. The actual
netlist has one macro and 353 flip-flops; the 144-file mapped replay passes.
The three SRAM CI jobs and their complete original-archive audit pass, retaining
1,359 original files and exact source/runtime bindings.
No production or routed/timing/precheck/actual-netlist acceptance is claimed.
D43/E0043 retains the native power-grid failure and its exact cause: 0.480
micrometre gaps leave all 104 supply rectangles unpowered. An isolated repair
adds 144 short outer-edge segments, preserving all placements and net/pin
assignments. Both fresh grids pass; the 260-file replay reconstructs the exact
database and repeats those checks. Two explicit added flow stages now pass a
fresh 31.625-second pilot and reproduce that exact database. All 80 original
stages remain in order. The first two full runs clear routing but fail the same
nine extracted SRAM-input slew limits; remaining checks were stopped and all
results retained. A stricter global diagnostic fails; a nine-buffer local
screen clears fresh typical estimated violations, preserves connectivity and
exposes both actual wiring faults. The 1,744-file replay passes. Finish and
audit the fresh buffered full run through the remaining manufacturing checks.
Its extracted electrical limits now pass at all three declared model sets with
positive setup/hold margins. Portable official staging reproduces the exact
power database; six corruption controls and the 742-file replay pass. Launch
and audit `gds-sram`; complete local netlist results are still pending. Physical
acceptance stays open. D44/E0044 adds the exact SRAM source/model profile to
normal commands. All eleven current formal stages, lint, synthesis, harness
smoke and 116 repository checks pass. The historical engine proof times out
at the unchanged 300-second limit; the complete aggregate remains incomplete.
The 2,154-file replay retains and rejects that timeout. Complete `sram-current`
CI at 13660ac/run43309369604 passes all eight stages, the historical baseline
and two fresh 116-check executions. Its original 1,928-file ZIP, 295 exact
inputs and producing runtime pass audit and retained Linux replay. Official
run43303867849 fails DRC and LVS; diagnosis finds actual public-pin/power
overlaps. Correct and qualify that geometry and the vendor SRAM import,
then repeat all physical gates and test the corrected submitted netlist.
The identical trial 03 netlist now passes all eighteen groups in both
simulators, with all records matched; its 1,145-file replay passes and keeps
the old layout's physical rejection explicit.
Production adoption and publication remain pending.
D45's original 961-file failure replay and 342-file diagnostic replay pass.
E0044 also fixes the current counterexample inspector's Windows newline rewrite;
real-witness checks preserve identical bytes and observations on both platforms.
The native core-bounded grid passes both supply checks and all 43 fixed pins;
the old database remains a detected 24-clearance/17-overlap negative control.
Finish the fresh guarded full run and repeat official qualification.
Portable guarded staging passes in 41.669 seconds; its exact database,
369-file archive, native replay and eight configuration controls pass. The
official workflow now uses this setup with the original acceptance limits.
The 60.813-second native LVS diagnostic and 137-file replay pass, with all
4,717 nets, 4,684 devices and 45 top-level pins matched. Routed pin geometry
also passes. The corrected GDS passes the complete KLayout rule-deck
diagnostic and both retained audits: 332 report categories, zero violations.
Official run43320295442 is rejected with 36 Magic contact findings; all its
other final physical conditions pass and dependent jobs are skipped. Its
1,027 original files and 42 producing inputs pass audit. Actual geometry
matches the isolated 32 contact locations and local trial 05 on all 28 layers.
Complete corrected Magic DRC and fresh official qualification remain open.
D46 explains all 32 isolated-macro contact findings and tests a precise
two-file rule correction against the pinned references. The complete macro,
48 boundary cases and 111-file native replay pass. The completed original-rule
official run now supplies the whole-chip reference; qualify the rehearsed
portable correction in a fresh official run while the local follow-ups finish.
The optional setup now passes a native 78.771-second pilot and its 396-file
replay, with twelve configuration and three changed-input controls. The two
initial whole-layout diagnostics and their one-hour follow-ups are incomplete;
the latter's 17-file replay preserves both actual timeout receipts. Do not
extend them while fresh official qualification is executing. Native full
trial 05 completes in 9,381.393 seconds with the same 36-finding report as the
official reference; its 927-file completion replay passes. Both simulators
now pass all eighteen corrected-netlist groups and every reference record
in 3,682.630/5,393.933 seconds under unchanged 10,800-second bounds. Its
1,246-file replay preserves 194 frozen inputs and the explicit reset-model probe.
Fresh official run43337581691 at clean 232ee20 passes the complete GDS build,
including zero Magic DRC/LVS and every required electrical/timing condition.
Independent precheck passes nine checks but rejects exported supply-port spans
with 148 LEF errors. Its 1,216 original files and 52 producing inputs pass both
retained replays; aggregate qualification rejects the run. Correct power-port
membership and repeat official qualification. The completed official netlist
job passes all eighteen groups and exact records; its additional 477 original
files replay on Windows/Linux while aggregate qualification remains rejected.
D47 now passes the bounded supply-port repair: 146 internal rectangles removed
from the port list, 54 existing full-height rectangles retained, all conductors
and 43 signal pins unchanged. Both fresh grids and the original pin checker
pass. Its 191-file report/native/pin replays, four native faults, two staging
controls and 118 repository tests pass. The official workflow enables this
additional stage; complete run43348171110 is active at clean 94a3082 before
production adoption. Both local corrected-netlist simulators pass.
E0044 separately preserves the physical baseline for future adoption: all nine
profiles keep exact source/configuration bytes, the 358-file replay passes,
and 118 repository tests pass including two archive/production-drift controls.
The retained default-integration probe has four obsolete expectation failures.
D40/E0039 adds the explicit current profile: all 30 groups pass in both
simulators with exact records; the original source still passes all 22 groups
in both. The initial current and complete historical formal runs pass, but a
normal-command proof rerun reaches its 300-second limit. Seven other stages
pass; the 1,717-file retained replay preserves both outcomes. An isolated
metadata-cache counterexample is fixed by running repository checks fresh;
all 114 checks pass. Current-command CI passes at 8488738/run43267588725;
the original 1,532-file ZIP, 250 exact inputs and all eight stages are audited.
Physical closure, adoption and publication remain required. Production is unchanged. A fresh-checkout
unit-test setup failure is fixed in 6ec83ae; replacement test CI passes.
Historical builders now use an explicit E0020 source archive; guarded
regeneration reproduces every prior candidate without reading production RTL.
This prepares integration without promoting an unqualified design.
G2 covers the shared-core protocol set, G3 the assembler, G4 final publication,
G5 bounded optional novelty, and G6 owner fluency. Production promotion still
requires combined regression and fresh physical evidence. Historical task
evidence below is preserved.
The [I2C acceptance contract](specs/p-i2c-controller-100k.md) is frozen without
an ISA change. Experimental public-loaded I2C and combined results are retained;
the complete-store and exact physical-selection gates pass locally and in CI.
Physical qualification and production promotion remain pending.

## M0-T01 — Establish RTL-to-GDS baseline (engineering complete, learning deferred)

Outcome: a reproducible, deterministic GPIO design hardened with the official
IHP CMOS5L Tiny Tapeout flow.

- [x] Import and identify the official template.
- [x] Set the documented 6x4 competition allocation.
- [x] Specify waveform, reset, enable and unused-pin behavior.
- [x] Implement baseline RTL and independent pin-level regression.
- [x] Prepare Codex instructions, CI and evidence collection.
- [x] Pass the audited public-release gate and enable repository security controls.
- [x] Build and validate the locked local doctor/lint/test/synthesis workbench.
- [x] Pass the full locked ladder from a fresh Windows clone without native EDA (E0009).
- [x] Run static repository checks.
- [x] Create GitHub remote.
- [x] Populate remote and pass CI (E0002).
- [x] Pass cycle-level simulation; FST/JUnit uploaded to CI artifact (E0002).
- [x] Archive CI artifact durably before 21 December 2026 (E0002).
- [x] Pass generic synthesis sanity check (E0002).
- [x] Complete official CMOS5L RTL-to-GDS build and precheck (E0003).
- [x] Pass and archive the corrected official GDS, gate-level, and precheck run (E0006).
- [x] Add Verilator as a second simulator in the locked workbench.
- [x] Prove the M0 reset/count/wrap/hold/output/input-independence contract locally.
- [x] Pass and archive remote fast CI with Icarus, Verilator, formal, and synthesis (E0007).
- [x] Record mapped area, post-route timing/slack, violations, utilization and GDS hash (E0003).
- [x] Record resolved action/tool/PDK versions and environment (E0003).
- [x] Pin direct workflow actions and the qualified physical-flow inputs.
- [x] Add and remotely validate the non-gating upstream drift canary (E0008).
- [x] Clean repository-pinned rerun reproduces the functional and physical result (E0010).
- [x] Provide a runnable, source-backed M0 evidence walkthrough.
- [x] Provide and remotely qualify a beginner-readable M0 waveform walkthrough (E0012).
- [x] Expose and remotely qualify conservative fluency status without automatic promotion (E0013).
- [x] Qualify Node 24 Docker CI actions and remove the Node 20 runtime warning (E0011).
- [x] Qualify Docker-independent `LearnStatus` and `LearnM0 RTL` on clean Windows CI (E0014).
- [x] Qualify the complete locked local ladder with Docker Desktop opened (E0015).
- [ ] Complete and record the M0 owner fluency teach-back.

Reference: `docs/specs/m0-gpio.md`; evidence index: `evidence/README.md`.
Do not substitute a static syntax check or generic synthesis for physical fit.

## R0-T01 — Pre-M1 architecture research (active supporting work)

Outcome: compare credible programmable substrates with one evidence contract,
without choosing an ISA by reputation or importing unverified external claims.

- [x] Map fixed RTL, PIO-style, temporal-sequencer and tiny-CPU families.
- [x] Lock exact established and contemporary source identities.
- [x] Separate upstream self-reports from project measurements.
- [x] Define shared workloads, accounting boundaries, metrics and statuses.
- [x] Define falsification gates and the decision process for M1 experiments.

References: `research/architecture-landscape.md` and
`research/evaluation-contract.md`. This research is complete. D8 now allows
engineering to proceed independently while M0 owner fluency remains pending.

## Follow-on tasks

Supporting documentation may advance independently of app design approval and
owner learning. Publishing a proposal does not satisfy an implementation gate.

| ID | Work | Exit gate | State |
|---|---|---|---|
| UI-T01 | Source-backed compact Protocol atlas and relationship tracing | Functional/source/edge/accessibility/browser verification in light/dark | Integrated via PR9 at `ae13f6b` on 2026-10-14; all three post-merge workflows PASS, including 18 source/model and 15 Chromium cases. UI0001 retains earlier results/failures; exact integration record on PR9. No visualizer source/data change or fresh local browser claim in the November SPI slice. Broader platform/device coverage NOT EVALUATED; no chip/learning promotion; PR8 integration tracked under M2-T01 |
| M1-T01 | Define execution, PC, reset, I/O, WAIT and HALT semantics | Reviewable cycle tables and invalid-program behavior | Implemented candidate in `specs/m1-execution-contract.md`; encoding remains provisional |
| M1-T02 | Implement SET/WAIT/HALT and independent reference model | Exact timing regression plus reset/PC/wait properties | Implemented candidate; local dual-simulator/formal/generic synthesis pass |
| M1-T04 | Public-pin program load and readback | Program A/reset/program B public-pin trace; invalid image fail-closed | Qualified at `d502227`: exact-head CI passes P-RELOAD simulation and store proof |
| M1-T05 | Synchronize inputs and add bounded event wait | Two-stage latency, final-edge event priority, timeout and enable freeze checked | Qualified at `14a93b4`: exact-head dual-simulator/formal/generic synthesis CI pass |
| M1-T06 | Execute K-INPUT-WAIT as a public-pin-loaded kernel | Same image takes event/timeout paths and HALTs within declared bounds against independent traces | Qualified at `f383744`: exact-head CI passes complete locked ladder |
| M1-T07 | Execute K-BOUNDED-LOOP as a public-pin-loaded kernel | Counts 0, 1, 2 and 255 produce exact bounded traces and HALT | Qualified by exact-head CI and independent review; PR 2 merged at `b3b73e6` |
| M1-T08 | Preserve simulation waveform provenance | Full RTL and GL-shaped smoke FST/JUnit pairs retain distinct paths, stage labels and verified checksums | Qualified by exact-head CI and independent review; PR 3 merged at `2326022` |
| M1-T09 | Execute K-SHIFT-8 as a public-pin-loaded kernel | Both bit orders, exact ten-edge bound, RX readback, data-register and partial/error behavior match independent expectations | Qualified at `d1ddc8a`; exact-head CI/re-review passed and PR 4 merged at `081a8b1` |
| M1-T03 | Add GET and BRANCH only as needed; bounded LOOP was evaluated by M1-T07 | Bounded behavior; cost delta recorded | D37/E0035 evaluates general WAIT_PIN failure branching with full-width destination and partial-operation cleanup; scoped induction, public boundaries and complete I2C programs pass. E0036 closes the actual-store proof; literal255 fails fixed-footprint placement and the original register-based od128 fails routing. D48 adopts the E0045-qualified SRAM implementation with the same general operations; clean default CI and alpha.6 publication are verified; G2 is complete. No GET opcode needed |
| M2-T01 | UART waveform oracle and VM transmit/receive | Randomized payloads, framing/error cases and timing checks | G2 repeats the bounded UART contracts on the qualified SRAM source; E0045 and alpha.6 are verified. Historical checkpoints: TX PR5 merged at `80975ed` (E0016); RX semantic PR6 merged at `3797c5a` (E0017); bounded last-byte PR7 merged at `155e130` (E0018); D19 host-serviced pair H+L<=10P and unsafe-overwrite counterexample pass local/clean CI and independent review at `9379d68` (E0019), PR8 merged at `7b2f746` after complete corrected-head PR CI at `996b967`; historical E0019 results preserved; no RTL/storage delta; continuous/autonomous delivery open |
| M3-T01 | SPI and I2C on shared core | Direction, sampling, stretching and contention cases | D48 adopts the E0045-qualified SRAM core with shared UART/SPI/I2C programs; clean default CI and alpha.6 publication are verified; G2 is complete. Historical checkpoints: D22/E0021 cost/legacy limits, D23/E0022 core rules, D24/E0023 actual integration safety and D25/E0024 pin simulation retained. D26/E0025: actual public-loaded eight-word written-program induction PASS at step9 with configured depth12/180s; complete loading/per-loop state facts are proved assertions, original driver/assumptions unchanged. Four finite preflights PASS; initial generated-declaration failure retained. E0024 direct444-step timeouts remain INCONCLUSIVE, not overwritten. D27/E0026: baseline induction and two checked formal negatives qualified; six public cases per simulator PASS with identical records; clean implementation0eaa54c sensitivity CI PASS with verified artifact/source hashes. Terminal covers inconclusive (timeout/interruption); initial harness failures retained. D28/E0027: four-mode contract/oracle and6,176 reference positives pass; delayed SAMPLE saves one word under input hold, yielding8-word modes0/2 and10-word phase1 references. Both simulators pass36 scoped public cases each with identical records; clean a3bfcea expanded SPI CI PASS, artifact/source hashes verified. D29/E0028: actual held mode0/2 program induction PASS at step9 with symbolic bytes/order/CPOL;12 finite preflights and2 checked reachable negative controls pass. D30/E0029: bounded6,920-schedule screen finds nine-word mode1 and ten-word mode3 references, with3,072 model positives; both simulators reject108 shortened images plus four oversized commits with identical records. Clean c54a795 SPI CI passes with verified source/trace identity; alpha.3 assets and public image verified. No eight-word fit in this family; no ISA minimum. D31/E0030: P fits both phase1 modes in8words, uses3,146cells/412bits versus matched compact10 3,589/477, and passes instruction/compact-refinement/actual-program proofs. Each simulator agrees on1,052 transfers per P/F/compact10. Clean19265ff CI qualifies both and selects P; all source/trace/cost identities verified. Alpha.4 assets/public package and full tag regression verified. F local timeouts and old encoding rejections retained. D34 official routed P saves 13.1456% standard-cell area but fails one fanout limit; compact10 clears GDS/routed metrics and passes 12 real-netlist groups with 1,052 unchanged records. All ten official prechecks pass; D35 selects compact10 as the experimental physical pilot. No combined production protocol qualification is claimed. Candidate/production unchanged; PR11 merged at `1383158`; PR8 merged at `7b2f746`; compiler deferred; those earlier experimental records retain their original scope, superseded for current production by D48/E0045 |
| M3-T02 | Compare architecture and instruction ablations | Program bytes, cycles, mapped area and verification cost | E0021 measures encodings, store/loader capacity and complete-chip generic cost. E0031 now records matched P/compact10 mapped and routed cost, timing and actual storage; P fails fanout; compact10 passes all required physical gates and is selected by D35. Broader architecture comparisons remain queued |
| M4-T01 | Assembler, load/readback workflow and timing listing; temporal IR only as needed | Deterministic output, diagnostics, capacity/timing checks and clean-clone protocol examples | **DONE (G3, 2026-11-13).** E0046 verifies 13 byte-compatible examples, 55 public cases per simulator, 15 expected rejections, 53 identical Windows/Linux/clean-clone artifacts and 147 repository tests. Original archives and 351 inputs audited; alpha.7's 23 downloads, 73 bundle members, matching public image and all nine tag workflows verified. Qualified hardware unchanged |
| M5-T01 | Official physical closure, real netlist tests and reproducible final release | Same-revision GDS/precheck/timing/protocol evidence, clean rerun and verified release/package | **G4 COMPLETE (2026-11-14).** Both D49/E0047 official runs pass physical checks, ten prechecks and eighteen public-netlist groups. Original archives, Windows/Linux replay, nine controls each and complete geometry/netlist/metric/record reproduction pass. Current guides, stable v0.1.0, 35 public downloads, platform-identical packages, standalone examples and matching image are verified; all nine tag workflows pass. No entry submitted. G1-G3 history preserved |
| FU-T01 | USB and Ethernet chip 0x23 ([spec](specs/frame-unit.md)) | The commit with 0x23 in `src/` has its own passing build | **DONE (2026-12-26).** [Build of `54b424a`](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51965859795) passed. The owner then chose 0x24; 0x23 is the fallback |
| TC-T01 | Two-channel chip 0x24 ([spec](specs/two-channel.md)) | The commit with 0x24 in `src/` has its own passing build | Owner chose the switch on 26 December ([D136](decisions/0136-switch-the-entry-to-0x24.md)). Commit `17ed050` passed its [official build](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51992275810). Commit `f3eec70`, with the updated pages and no change to the chip, [passed too](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/52106984369), with the same layout. DONE 2026-12-27: merged to main in PR 37. Sending the form is ENTRY-T01 |
| TC-T02 | Run one channel of 0x24 on a public FPGA board | 374 of 374 tests on a board nobody else uses | Bench and image are ready ([E0134](../evidence/E0134-two-channel-board/README.md)); no board was idle on 26 December |

Do not preallocate a program-memory size or promise a protocol bitrate before
measurement establishes feasibility.
