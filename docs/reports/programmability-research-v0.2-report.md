# Programmability as a Research Substrate — `v0.2` Programme Report on Frozen `v1.0.0` (`od128-sram-v1`)

- **Report Scope:** Stage D / Wave 3 Closure (`G11`) of the [Programmability Research Programme v0.2](../programme/README.md) (`D86`, `G7`–`G11`)
- **Date:** 2026-12-07
- **Adopting Decision:** [`D91`](../decisions/0091-g11-programmability-research-report.md) · **Evidence Bundle:** [`E0088`](../../evidence/E0088-programmability-research-report/README.md)
- **Frozen Hardware Baseline (`v1.0.0`):** `od128-sram-v1`, runtime interface `0x22`, `8×4` Tiny Tapeout IHP 130 nm `SG13CMOS5L`, physical silicon commit `45c55f7cd95db2a883b0ffb5e864decd62d53601`, annotated tag `v1.0.0` (`d4c6f101...` → commit `9ed293ed...`), `20/20` locked physical inputs (`tools/production-profile.json`, run `43348171110`, netlist SHA-256 `2a0304aebbb2c9a287cc16ac0e61221116c4f2001420baa7df9c0ab1f035cd2e`), 50 MHz flow target, Jane Street submission deadline **18 January 2027**
- **One-Command Verifier:** [`tools/verify_research_programme.py`](../../tools/verify_research_programme.py)

---

## 1. Executive Summary & Requirement Satisfaction Matrix (`R1`–`R5`)

This report synthesizes the complete three-wave **Programmability Research Programme (`v0.2`)** executed against the unchanged, cryptographically locked `v1.0.0` silicon candidate (`od128-sram-v1`, interface `0x22`, zero RTL edits). Across five non-overlapping and chained goals (`G7`–`G11`, evidence `E0084`–`E0088`, decisions `D87`–`D91`), the programme tests how far a minimal 9-opcode, 128-word standalone SRAM temporal sequencer (`817` Verilog lines, `353` flip-flops, `61,294.1 µm²` routed stdcells + one `RM_IHPSG13_1P_256x32` macro) can stretch across communication protocols, scientific timing boundaries, and educational benches—and documents precisely where it breaks.

**Headline findings:**

1. **Frozen `v1.0.0` Immutability & Capability Inventory (`G7` / `E0084`):** All `20/20` locked physical inputs, git tags (`v0.1.0`, `v0.1.1`, `v1.0.0`), `42` pinned evidence manifests (`E0045`–`E0083`), and `27` re-assembled/re-compiled program binaries (`<= 126/128` words, `0` RTL delta) verify bit-exact. Across `21` cataloged `v1.0.0` workload entries (zero double-counting), `11` are `REPRESENTABLE_ON_V1`, `3` are `REPRESENTABLE_WITH_HOST_ADAPTER`, `6` are `UNSUPPORTED_BY_V1_ISA`, and `1` is `INCONCLUSIVE`.
2. **Offline Astronomy Timestamp Verification & `v1.0.0` Trigger Boundary (`G8` / `E0085`):**
   - **Track 1 (`OFFLINE_SYNTHETIC_FIXTURE`):** Clean-room Python (`ref_verifier.py`) and Node.js (`independent_reader.mjs`) readers sharing only the frozen `astro-ts-v1` schema agree with **`0.0` max numeric delta** across all `6/6` diagnostic verdicts (`CONSISTENT`, `FIXED_OFFSET`, `DRIFT_DETECTED`, `MISSING_FRAME`, `UNRELIABLE_REFERENCE`, `INSUFFICIENT_DATA`), `2/2` R2 CSV/JSON adapter parity checks, and `7` fail-closed negative controls (including injected reader disagreement). A plain mean-threshold baseline missed `4` fault datasets as `OK` and conflated monotonic drift with fixed offset.
   - **Track 2 (`MODEL_SIMULATION`):** `optical_witness_trigger.asm` (`25/128` words, `0` RTL edits) executes bounded GPS-1PPS + shutter-gated optical LED witness bursts, differentiated timeout alarms, and runtime-reprogrammable `TX0` witness tags bit-exact across Python (`tools/od128_sim.py`) and Node.js (`web/src/studio/od128_engine.mjs`) on frozen `0x22`, while exposing hard `UNSUPPORTED_BY_V1_ISA` boundaries for multi-second UTC timekeeping and continuous rearming.
3. **Comparative Programmable-I/O Study & Sail-Style Executable ISA Spec (`G9` / `E0086`):** Four-axis comparison situates `od128-sram-v1` against Raspberry Pi RP2040 PIO (`S9`, `CMP-PIO-1`) and NXP FlexIO (`CMP-FLEXIO-1`, `AN12174`) without superiority claims, explicitly crediting PIO/FlexIO advantages in FIFOs, DMA, concurrency, fractional dividers, and shipping silicon. The Sail-inspired [`od128-isa-reference-v1.json`](../specs/od128-isa-reference-v1.json) locks exact `[31:0]` bitfield partitions for all `9` production opcodes with `18/18` 3-way encoding parity and `196` Py↔JS conformance edges (`0` mismatches, `415` checkpoints, mutant/illegal-opcode negative controls passing).
4. **Multi-Domain Scientific/Educational Workloads & R5 `v2` Evolution RFC (`G10` / `E0087`):** Three additional genuinely distinct benign domains run bit-exact on frozen `0x22` via an R2 pluggable registry: an educational pulse-delay & stimulus-response bench (`34/128` words, `REPRESENTABLE_ON_V1`), a CASPER-style sync-pulse & host epoch-log adapter (`24/128` words, `REPRESENTABLE_WITH_HOST_ADAPTER`), and a continuous monotonic ring-stamper boundary probe (`UNSUPPORTED_BY_V1_ISA`, `4/4` spec obstructions + `3` live probes). Based on `G7`–`G10` and `E0075` routed silicon headroom, [`docs/research/v2-evolution-rfc.md`](../research/v2-evolution-rfc.md) adopts **`PROPOSE_BOUNDED_V2_BRANCH`** (`0x23`) strictly **after** the 18 January 2027 submission, keeping `v1.0.0` (`0x22`) 100% frozen.

### Requirement Satisfaction Matrix (`R1`–`R5`)

| Req | Programme Requirement | Goals / Decisions | Primary Artifacts | Evidence Record & SHA-256 (`result.json` prefix) | Verification Command |
|---|---|---|---|---|---|
| **R1** | **Programmability taxonomy & zero double-counting** (`REPRESENTABLE_ON_V1`, `REPRESENTABLE_WITH_HOST_ADAPTER`, `UNSUPPORTED_BY_V1_ISA`, `INCONCLUSIVE`) | `G7` (`D87`), `G8` (`D88`), `G9` (`D89`), `G10` (`D90`), `G11` (`D91`) | [`v1-capability-inventory.{md,json}`](../research/v1-capability-inventory.md), [`optical_witness_trigger.asm`](../../experiments/astronomy_timestamp/optical_witness_trigger.asm), [`experiments/scientific_workloads/`](../../experiments/scientific_workloads/README.md) | [`E0084`](../../evidence/E0084-v1-capability-inventory/result.json) (`81ee9ac091f25430...`) · [`E0085`](../../evidence/E0085-astronomy-timestamp-demo/result.json) (`fa57158b7861ec40...`) · [`E0087`](../../evidence/E0087-scientific-workloads-and-v2-rfc/result.json) (`797e1e24c85935c4...`) | `python tools/audit_v1_inventory.py` · `python experiments/scientific_workloads/run_suite.py` |
| **R2** | **Pluggable adapter extensibility** (new data formats / benign workloads without modifying core verifier or RTL) | `G8` (`D88`), `G10` (`D90`) | [`experiments/astronomy_timestamp/adapters/`](../../experiments/astronomy_timestamp/adapters/README.md) (`astro-ts-v1-json`, `shoc-csv-v1`), [`experiments/scientific_workloads/registry.py`](../../experiments/scientific_workloads/registry.py) | [`E0085`](../../evidence/E0085-astronomy-timestamp-demo/result.json) (`2/2` CSV/JSON parity) · [`E0087`](../../evidence/E0087-scientific-workloads-and-v2-rfc/result.json) (`3/3` pluggable domain adapters) | `python -m pytest -q test/test_astronomy_timestamp.py test/test_scientific_workloads.py` |
| **R3** | **Clean-room dual-implementation portability** (independent Python & Node.js readers/simulators + fail-closed mismatch controls) | `G8` (`D88`), `G9` (`D89`), `G10` (`D90`) | [`ref_verifier.py`](../../experiments/astronomy_timestamp/ref_verifier.py) vs [`independent_reader.mjs`](../../experiments/astronomy_timestamp/independent_reader.mjs); [`od128-isa-reference-v1.json`](../specs/od128-isa-reference-v1.json) across `od128_sim.py` vs `od128_engine.mjs` | [`E0085`](../../evidence/E0085-astronomy-timestamp-demo/result.json) (`0.0` delta, mismatch caught) · [`E0086`](../../evidence/E0086-comparative-programmable-io/result.json) (`6e48fdd57fa7d287...`, `196/196` edges, `0` mismatches) | `python experiments/astronomy_timestamp/run_demo.py` · `python tools/check_isa_spec_conformance.py` |
| **R4** | **Evidence integrity, cryptographic immutability & strict provenance separation** | `G7`–`G11` (`D86`–`D91`) | [`tools/programme_goals.py`](../../tools/programme_goals.py), [`docs/programme/handoffs/G7`–`G11`](../programme/handoffs/), [`tools/verify_research_programme.py`](../../tools/verify_research_programme.py) | `E0084`–`E0087` + [`E0088`](../../evidence/E0088-programmability-research-report/result.json) (`PASS_G11_PROGRAMMABILITY_RESEARCH_REPORT`) + [`E0083`](../../evidence/E0083-v1-release-readiness-audit/result.json) (`6e54c9d511875331...`) | `python tools/verify_research_programme.py` · `python tools/verify_v1_release.py` |
| **R5** | **Evidence-driven architectural evolution RFC with hard routed `CHIP_COMPLETE` rejection gates** | `G10` (`D90`), `G11` (`D91`) | [`docs/research/v2-evolution-rfc.md`](../research/v2-evolution-rfc.md) (`421b2bc60eac8ef0...`) | [`E0087`](../../evidence/E0087-scientific-workloads-and-v2-rfc/result.json) (`15/15` RFC markers, `PROPOSE_BOUNDED_V2_BRANCH` post-submission only) | `python experiments/scientific_workloads/run_suite.py` |

---

## 2. Consolidated Workload Classification & Provenance Matrix (`G7` + `G8` + `G10`)

Every workload evaluated across `G7`, `G8`, and `G10` carries exactly one disjoint **R1** label and explicitly separates its **execution status** from its **R4 provenance tier**. Parameter/clock/mode variants are grouped within parent families (zero double-counting).

### 2.1 Consolidated Workload Table (`25` Distinct Workloads / Tracks Across `G7`, `G8`, `G10`)

| Source | ID / Workload | Domain | R1 Classification | Words (`<= 128`) | RTL Delta | Exec Status | Provenance Tier | Evidence |
|---|---|---|---|---:|---:|---|---|---|
| `G7` | `W01` UART 8N1 TX & Bounded 2-Frame RX | Serial comm | `REPRESENTABLE_WITH_HOST_ADAPTER` | `8` | `0` | `PASS` | `MODEL_SIMULATION` + `FPGA_SURROGATE` | `E0045`–`E0047`, `E0050`–`E0054`, `E0076`, `E0084` |
| `G7` | `W02` SPI Host (4 Modes, MSB & LSB) | Serial comm | `REPRESENTABLE_ON_V1` | `8–10` | `0` | `PASS` | `MODEL_SIMULATION` | `E0045`–`E0047`, `E0050`, `E0084` |
| `G7` | `W03` SPI Externally-Clocked Target (Abort + Watchdog) | Serial comm | `REPRESENTABLE_ON_V1` | `126` | `0` | `PASS` | `MODEL_SIMULATION` + `FPGA_SURROGATE` | `E0055`–`E0057`, `E0065`, `E0069`, `E0084` |
| `G7` | `W04` I²C Controller (100 kHz Open-Drain) | Serial comm | `REPRESENTABLE_ON_V1` | `53–96` | `0` | `PASS` | `MODEL_SIMULATION` + `FPGA_SURROGATE` | `E0045`–`E0047`, `E0058`–`E0060`, `E0064`, `E0084` |
| `G7` | `W05` 1-Wire Master (`CC B4` + 17th Slot) | Sensor bus | `REPRESENTABLE_ON_V1` | `85` | `0` | `PASS` | `MODEL_SIMULATION` + `FPGA_SURROGATE` | `E0049`, `E0061`, `E0062`, `E0066`, `E0084` |
| `G7` | `W06` Triggered Fault-Injection / Waveform Replay | Test stimulus | `REPRESENTABLE_ON_V1` | `20` | `0` | `PASS` | `MODEL_SIMULATION` | `E0048`, `E0084` |
| `G7` | `W07` WS2812B Pulse-Width NZR TX (800 kHz) | Timed NZR | `REPRESENTABLE_ON_V1` | `18` | `0` | `PASS` | `MODEL_SIMULATION` | `E0068`, `E0076`, `E0084` |
| `G7` | `W08` IEEE 1149.1 JTAG 4-Wire TAP Master | Debug bus | `REPRESENTABLE_ON_V1` | `60` | `0` | `PASS` | `MODEL_SIMULATION` | `E0068`, `E0084` |
| `G7` | `W09` PS/2 Open-Drain RX + Host Parity | Legacy input | `REPRESENTABLE_WITH_HOST_ADAPTER` | `24` | `0` | `PASS` | `MODEL_SIMULATION` | `E0068`, `E0084` |
| `G7` | `W10` Self-Clocking Manchester TX & Per-Bit CDR RX | Self-clocked | `REPRESENTABLE_ON_V1` | `92` / `65` | `0` | `PASS` | `MODEL_SIMULATION` | `E0071`, `E0073`, `E0076`, `E0084` |
| `G7` | `W11` Philips I²S Stereo Digital Audio Master | Audio bus | `REPRESENTABLE_ON_V1` | `30` | `0` | `PASS` | `MODEL_SIMULATION` | `E0082`, `E0084` |
| `G7` | `W12` ANSI E1.11 DMX512-A Stage Lighting TX | Lighting bus | `REPRESENTABLE_ON_V1` | `18` | `0` | `PASS` | `MODEL_SIMULATION` | `E0082`, `E0084` |
| `G7` | `W13` `E0070` Detector Control Handshake | Event control | `REPRESENTABLE_ON_V1` | `14` | `0` | `PASS` | `MODEL_SIMULATION` | `E0070`, `E0084` |
| `G7` | `W14` `E0070` Redundant Feed Arbitration | Event control | `REPRESENTABLE_WITH_HOST_ADAPTER` | `13` | `0` | `PASS` | `MODEL_SIMULATION` | `E0070`, `E0084` |
| `G7` | `W15` 10BASE-T Ethernet (`< 100 MHz` clock) | High-speed LAN | `UNSUPPORTED_BY_V1_ISA` | — | — | `FAIL` | `MODEL_SIMULATION` + `POST_ROUTE_SIGNOFF` | `E0071`, `E0074`, `E0076`, `E0084` |
| `G7` | `W16` CAN 2.0 / USB-LS Bit-Stuffing & Online CRC | Framed PHY | `UNSUPPORTED_BY_V1_ISA` | — | — | `NOT_APPLICABLE` | `MODEL_SIMULATION` | `E0045`, `E0072`, `E0073`, `E0084` |
| `G7` | `W17` Continuous Autonomous Rearming & Streaming | Streaming I/O | `UNSUPPORTED_BY_V1_ISA` | — | — | `FAIL` | `MODEL_SIMULATION` | `E0045`, `E0047`, `E0070`, `E0082`, `E0084` |
| `G7` | `W18` Monotonic Wall-Clock UTC Timestamping | Timekeeping | `UNSUPPORTED_BY_V1_ISA` | — | — | `NOT_APPLICABLE` | `MODEL_SIMULATION` | `E0070`, `E0073`, `E0084` |
| `G7` | `W19` FITS Header Parsing & Offline Analytics | Science software | `UNSUPPORTED_BY_V1_ISA` | — | — | `NOT_APPLICABLE` | `OFFLINE_SYNTHETIC_FIXTURE` | `E0070`, `E0083`, `E0084` |
| `G7` | `W20` Dynamic-`TX0` SPI Target Abort (no `2'b11`) | Serial comm | `UNSUPPORTED_BY_V1_ISA` | — | — | `FAIL` | `MODEL_SIMULATION` | `E0056`, `E0072`, `E0073`, `E0075`, `E0084` |
| `G7` | `W21` Direct Physical DS18B20 & Calibrated Analog Bus | Analog/sensor | `INCONCLUSIVE` | — | — | `NOT_EVALUATED` | `FPGA_SURROGATE` | `E0061`, `E0062`, `E0065`–`E0067`, `E0084` |
| `G8` | Track 1 `astro-ts-v1` Offline Verifier (6 verdicts, R2/R3) | Optical astronomy (host) | `UNSUPPORTED_BY_V1_ISA` *(host software track)* | — | `0` | `PASS` | `OFFLINE_SYNTHETIC_FIXTURE` | `E0085` |
| `G8` | Track 2 `optical_witness_trigger.asm` (1PPS + shutter LED) | Optical astronomy (trigger) | `REPRESENTABLE_ON_V1` *(single-shot)* / `REPRESENTABLE_WITH_HOST_ADAPTER` *(multi-exposure)* | `25` | `0` | `PASS` | `MODEL_SIMULATION` | `E0085` |
| `G10` | `WL_EDU_PULSE_DELAY_BENCH` (`edu_pulse_delay_bench.asm`) | Educational lab timing | `REPRESENTABLE_ON_V1` | `34` | `0` | `PASS` | `MODEL_SIMULATION` | `E0087` |
| `G10` | `WL_SCI_CASPER_SYNC_ADAPTER` (`casper_sync_frame.asm` + host log) | Radio/sensor sync | `REPRESENTABLE_WITH_HOST_ADAPTER` | `24` | `0` | `PASS` | `MODEL_SIMULATION` + `OFFLINE_SYNTHETIC_FIXTURE` | `E0087` |
| `G10` | `WL_BOUNDARY_CONTINUOUS_RING_STAMPER` (4 obstructions, 3 probes) | Continuous timestamping | `UNSUPPORTED_BY_V1_ISA` | — | — | `FAIL` | `MODEL_SIMULATION` | `E0087` |

### 2.2 Strict Provenance Tier Separation (`R4`)

| Provenance Tier | Execution Status | Scope Covered in `v1.0.0` + `v0.2` Programme | Explicit Non-Claim Boundary |
|---|---|---|---|
| `OFFLINE_SYNTHETIC_FIXTURE` | `PASS` | `E0083` judge verifier, `E0084` inventory audit, `E0085` Track 1 (`astro-ts-v1` 7 primary + 2 CSV + 6 negative fixtures, 0 live observatory links), `E0087` CASPER host sensor logs, `E0088` programme verifier | Synthetic offline records only; proves software logic and portability, not live instrument accuracy |
| `MODEL_SIMULATION` | `PASS` *(and `FAIL` on unsupported probes)* | `E0045`–`E0082` RTL/GL protocol traces, `E0073` 30,053-edge diff fuzzer & Z3 k-induction (`T1`–`T3`), `E0076` Z3 temporal compiler, `E0085` Track 2, `E0086` 196-edge Py↔JS ISA conformance, `E0087` 3 benign workloads | Zero-delay functional RTL/netlist or cycle-exact simulator models at 50 MHz flow target |
| `FPGA_SURROGATE` | `PASS` *(digital)* / `INCONCLUSIVE` *(analog)* | `E0051`–`E0054`, `E0057`, `E0059`–`E0064` iCE40UP5K FabricFox board captures at 12.5 MHz | FPGA surrogate digital captures only; never substituted for 130 nm IHP CMOS5L pad electricals |
| `POST_ROUTE_SIGNOFF` | `PASS` | `E0045`, `E0047`, `E0074`–`E0081`: 3-corner OpenSTA (`69.42 / 89.98 / 98.94 MHz`), 3-chip routed Pareto (`E0075`), Yosys EQY (`532/532`, `516/516`, `532/532`), Magic SPICE/LVS (`265,850` MOSFETs, `0` LVS), `PDNSim` (`1.499 mV` surge, `+24.7%` bridge ablation), CTS/OCV (`±13.08%` hold / `±42.24%` setup), `0/327` KLayout DRC, crit-path SDF | Foundry PDK static/extracted signoff models only (`v0.1.0` frozen; `od128-min` and `council 2'b11` excluded from `v1.0.0`) |
| `UPSTREAM_OTHER_TECH` | `NOT_APPLICABLE` | `docs/research/source-lock.json` (`S9`–`S13`, `C1`–`C3`) and `docs/research/comparative-source-lock.json` (`CMP-PIO-1`, `CMP-FLEXIO-1`, `CMP-SAIL-1`, `CMP-SHOC-1`, `CMP-SEXTA-1`, `CMP-CASPER-1`) | External literature and commercial-node datasheets; never imported as matched IHP 130 nm `CHIP_COMPLETE` comparisons |
| **`FABRICATED_SILICON`** | **`NOT_EVALUATED`** | Fabricated 130 nm IHP `SG13CMOS5L` silicon (`C10`), flight qualification (`C11`), radiation tolerance (`C12`), field/live-telescope timing accuracy (`C13`), proposed `v2` (`0x23`) hardware | **No silicon has been fabricated, packaged, or physically tested** |
| `OFFLINE_SYNTHETIC_FIXTURE` (`G6`) | **`NOT_EVALUATED`** (`PENDING`) | Owner teach-back & fluency milestone `G6` (`C14`, `docs/learning/progress.json`) | Tracked independently; never promoted by automated engineering passes |

---

## 3. Comparative Synthesis & Sail-Style ISA Conformance (`G9` / `E0086`)

[`docs/research/comparative-programmable-io.md`](../research/comparative-programmable-io.md) and [`docs/research/comparative-source-lock.json`](../research/comparative-source-lock.json) (`6` locked `UPSTREAM_OTHER_TECH` references observed `2026-12-07`) compare frozen `od128-sram-v1` (`0x22`) against **Raspberry Pi RP2040 PIO** (`S9`, `CMP-PIO-1`), **NXP FlexIO** (`CMP-FLEXIO-1`, `AN12174`), and **RISC-V Sail** (`CMP-SAIL-1`, `riscv/sail-riscv` `0.17`) across four axes:

1. **Axis 1 (Capabilities & Resource Boundaries):** `od128-sram-v1` targets a tiny standalone single-engine Tiny Tapeout niche (`128 × 32`-bit SRAM words, `817` Verilog lines, `0` embedded CPU, native 16-bit `WAIT_PIN` timeout, deterministic sticky `FAULTED`). By contrast, RP2040 PIO (`8` concurrent SMs, `4×32`-bit TX/RX FIFOs, DMA `DREQ`, `16.8` fractional clock dividers, `INPUT_SYNC_BYPASS`) and NXP FlexIO (`4–8` shifters/timers, double-buffered 32-bit `SHIFTBUF` + DMA, 1/4/8/16-bit parallel shifting) are full SoC peripherals embedded beside host CPUs and DMA controllers.
2. **Axis 2 (Sail-Style Specification Decoupling):** [`docs/specs/od128-isa-reference-v1.json`](../specs/od128-isa-reference-v1.json) specifies exhaustive, non-overlapping `[31:0]` bitfield partitions, architectural state, edge-priority semantics, and illegal-opcode fault rules for all `9` frozen `0x22` opcodes (`SET`, `WAIT`, `HALT`, `WAIT_PIN`, `LOOP`, `SHIFT_STEP`, `SHIFT_BURST`, `DRIVE`, `SAMPLE`). [`tools/check_isa_spec_conformance.py`](../../tools/check_isa_spec_conformance.py) confirms **`18/18` 3-way encoding parity** (`JSON spec == Python assembler == JS assembler`) and **`17` golden vectors / `196` cycle-by-cycle edges compared across `tools/od128_sim.py` and `web/src/studio/od128_engine.mjs` with `0` mismatches** (`415` checkpoints verified; `7/7` pytest including bitfield-mutation and `10/10` illegal-opcode negative controls). *(Methodology boundary: Sail-inspired declarative JSON + stdlib Python/Node checker, not a Sail-compiled Isabelle/Rocq/Lean theorem prover.)*
3. **Axis 3 (Evidence & Reproducibility Chain):** Commercial PIO/FlexIO enjoy mass-produced silicon maturity with closed internal RTL/signoff; `od128-sram-v1` provides a publicly replayable, cryptographically hashed formal + routed 130 nm CMOS5L signoff chain (`E0045`–`E0088`) while honestly marking fabricated silicon `NOT_EVALUATED`.
4. **Axis 4 (Matched Adaptation Cost):** On `E0055`/`E0056`'s matched 736-schedule externally-clocked SPI Mode-0 target (`50 MHz`, zero host CPU), one-SM RP2040 PIO (`32/32` words = `64 B`) passed `28/28` ordinary replies cleanly but failed held-clock aborts (`0/32`), abort-and-reselect (`0/384`), paused-clock watchdogs (`0/32`), and stuck-CS timeouts (`0/2`) due to blocking `WAIT` and full 32-word bank. `od128-sram-v1` passed all `736` (+ `1,952` stress) schedules with `0` RTL edits, but only by paying `126/128` words (`98.4%` SRAM) with hard-coded literal replies forced by Theorem T3. Bounded stimulus replay (`E0048`: `20` words, `G8` Track 2: `25` words, `G10` Workloads A/B: `34`/`24` words) adapted cheaply, whereas continuous scientific streaming/timestamping hit hard structural walls.

---

## 4. Negative Results & Falsified Assumptions

A central requirement of `v0.2` (`R1`, `R4`, `G11`) is to foreground what **failed**, what was **falsified**, and where competing architectures or external boundaries beat frozen `od128-sram-v1`:

1. **Six+ `UNSUPPORTED_BY_V1_ISA` Workload Classes Proved Out of Scope:**
   - **Continuous autonomous rearming & streaming without host reload (`W17`, `G10` `WL_BOUNDARY_CONTINUOUS_RING_STAMPER`):** `HALT` is sticky terminal and entering public-pin loader mode (`ui_in[7]=1`, even for a single `TX0` write `ui_in=0xE1`, proved bit-exact in `G10` `PROBE_C3`) synchronously forces `engine_rst_n=0`, wiping `pc`, `gpio_value`, `gpio_oe`, `loop_*`, and `shift_*` (`E0070` cold reload = `118–126` edges > `15–28`-edge event runtime). Combined with `2 TX + 1 RX` bytes and `0` FIFO/DMA, multi-event ring buffering is impossible on-chip without host stalling.
   - **Monotonic UTC wall-clock timekeeping (`W18`, `G8` Track 2, `G10` `PROBE_C1`):** Zero free-running timestamp counter registers exist; `WAIT`/`WAIT_PIN` cap at 16 bits (`65,535` cycles = `1.311 ms` @ 50 MHz; `WAIT cycles=100000` fails closed with `AssemblyError`).
   - **FITS / CSV / JSON log parsing & floating-point OLS regression (`W19`, `G8` Track 1):** No ALU, memory indexing, or FP arithmetic; strictly host software.
   - **10BASE-T Ethernet 10 Mbit/s (`W15`, `E0076`):** Z3 SMT formally proved `H_min = 5` clocks/half-bit (max `5.00 Mbit/s` @ 50 MHz, `6.942 Mbit/s` @ 69.42 MHz Slow `Fmax`; **`UNSAT < 100.0 MHz`**), plus no differential PHY or CRC-32.
   - **Dynamic bit-stuffing & online CRC (`W16`: CAN 2.0, USB Low-Speed):** No ALU, run-length counter, LFSR/CRC hardware, or NRZI differential transceiver.
   - **Dynamic-`TX0` SPI target abort on `0x22` (`W20`, `E0073` Theorem T3, `G10` `PROBE_C2`):** SymbiYosys + Z3 unbounded k-induction proved **Theorem T3a/T3b (Abort-Coupling Obstruction)**: `WAIT_PIN(on_timeout=label)` unconditionally clears `loop_active` and `shift_active`, and reserved encoding `WAIT_PIN[25:24]=2'b11` (`0xC3000001`) traps fail-closed into `FAULTED` at `pc=0`.
2. **Where Raspberry Pi PIO and NXP FlexIO Explicitly Outperform `od128-sram-v1` (`G9` Axis 1 & Axis 4):**
   - PIO and FlexIO clearly surpass `od128-sram-v1` in **hardware TX/RX FIFOs and DMA streaming**, **true multi-channel concurrency** (8 PIO SMs / 4–8 FlexIO shifters vs. 1 engine), **fractional clock dividers & parallel wide shifting**, **optional input-synchronizer bypass** (`INPUT_SYNC_BYPASS`), and **shipping commercial silicon**.
   - **Anti-superiority guard:** `E0055` tested **one-SM PIO with zero CPU/IRQ service**; neither multi-SM/CPU-assisted RP2040 PIO nor NXP FlexIO has been benchmarked on the `E0055` requester (`NOT_EVALUATED`), so `E0055` must NOT be cited as blanket superiority over PIO or FlexIO.
3. **Physical Sign-Inversion Caught Only by Full Place-and-Route (`E0072` vs. `E0075`):**
   - Pre-PnR mapped synthesis (`E0072`) predicted that experimental `council 2'b11` (`WAIT_PIN[25:24]=2'b11`, unlocking an 88-word dynamic-`TX0` SPI target) was **`−0.82%` smaller** (`44,349.1` vs `44,717.8 µm²`, `+0` FFs).
   - Full 130 nm `SG13CMOS5L` placed-and-routed PnR (`E0075`) **inverted the sign completely**: **`+5.28%` routed stdcell area (`64,529.1` vs `61,294.1 µm²`)**, **`+13.32%` wirelength (`257.22` vs `226.97 mm`)**, **`+11.7%` typ power (`1.846` vs `1.652 mW`)**, and **Slow `Fmax` dropped `69.42 → 63.82 MHz`** as the critical path shifted onto SRAM `A_ADDR`. Pre-PnR mapping is therefore proved insufficient to justify RTL changes.
4. **Falsification of Minimal-ISA Hypothesis `H3` (`E0072` / `E0075`):**
   - Frozen `v1.0.0`'s 9-opcode ISA is **not** minimal: removing `SHIFT_BURST` and `SHIFT_STEP` (`od128-min`, 7 opcodes) preserved all protocol families within 128 words while cutting routed stdcell area **`−5.75%` (`−3,527.2 µm²`)**, flip-flops **`−16` (`337`)**, and wirelength **`−12.22%` (`199.24 mm`)**, and raising Slow `Fmax` to **`71.73 MHz`**.
5. **Conventional Software Baseline Blind Spots (`G8` / `E0085`):**
   - A naive `|mean(cam - ref)| <= tol` check produced **`4` false-negative `OK` verdicts** (`shoc-syn-drift-zero-mean-004` with `±9 ms` / `+200 ppm` excursion, `shoc-syn-missing-frame-005`, `shoc-syn-unreliable-ref-006`, `shoc-syn-insufficient-data-007`) and conflated one-sided drift (`shoc-syn-drift-003`) with `FIXED_OFFSET`.
6. **Specification Prose Drift Caught by Executable Schema Audit (`G9` / `E0086`):**
   - Informal prose aliases `SHIFT_IN` / `SHIFT_OUT` were falsified against `tools/assembler.py` and `src/m1_engine.v` and corrected to frozen `0x22`'s actual opcodes `DRIVE` (`phase_op=2'b01`) and `SAMPLE` (`phase_op=2'b10`).
7. **Retained Physical, Analog & Learning Gaps (`INCONCLUSIVE` / `NOT_EVALUATED`):**
   - Direct physical DS18B20 parasite-power & calibrated analog bus turnoff (`W21`, `E0065`/`E0067`) remain `INCONCLUSIVE`; fabricated 130 nm IHP silicon (`C10`), flight (`C11`), radiation (`C12`), live observatory timing accuracy (`C13`), owner teach-back `G6` (`C14` = `PENDING`), and proposed `v2` (`0x23`) RTL remain **`NOT_EVALUATED`**.

---

## 5. R5 `v2` Evolution RFC Summary (`PROPOSE_BOUNDED_V2_BRANCH`, Post-Submission Only)

Synthesizing `G7`–`G10` in [`docs/research/v2-evolution-rfc.md`](../research/v2-evolution-rfc.md) (`D90`), the formal **R5** decision is **`PROPOSE_BOUNDED_V2_BRANCH`** with two non-negotiable guardrails:

1. **Absolute `v1.0.0` (`0x22`) Freeze Through 18 January 2027:** Zero edits to `src/`, `info.yaml`, `tools/production-profile.json`, or `E0045`–`E0083` prior to competition submission. **`KEEP_V1_PLUS_HOST_ADAPTER`** is the immediately deployable operating model today (`G8` Track 1/2, `G10` Workloads A/B) and the automatic fallback if any `v2` hardware candidate fails routed signoff.
2. **Post-Submission Bounded Experiment (`od128-sram-v2`, `INTERFACE_ID = 0x23`):**
   - **Step `V2-0` (Budget Reclaim):** Start from `E0075`'s verified 7-op `od128-min` routed core (`−3,527.2 µm²`, `−16` FFs, `−12.22%` wire, `71.73 MHz` Slow `Fmax`), using deterministic source lowering for retired `SHIFT_BURST`/`SHIFT_STEP`.
   - **Individually Ablated Candidate Deltas:**
     - `V2-A`: Non-resetting warm-rearm + 2-slot RX ping-pong buffer (`RX0`/`RX1` + status on `0x6C`–`0x6D`) to eliminate `load_mode`'s `engine_rst_n=0` wipe (`118–126`-edge reload) and single-byte RX overwrites.
     - `V2-B`: Free-running 32-bit monotonic cycle counter (`85.899 s` wrap @ 50 MHz = `65,536×` `v1.0.0`'s `1.311 ms` limit) + `WAIT_PIN` edge-capture latch readable non-intrusively on unused runtime addresses `0x68..0x6B`.
     - `V2-C`: Conditional `council 2'b11` tested *strictly atop 7-op `od128-min`* (dropped immediately if `A_ADDR` routing congestion recurs).
   - **Hard `CHIP_COMPLETE` Auto-Rejection Gates (Gate 3):** Any `0x23` candidate MUST close full placed-and-routed `8×4` `SG13CMOS5L` PnR with `0` KLayout DRC (`327` rules), `0` Netgen LVS, `100%` Yosys EQY, **routed stdcell area `<= +5.0%` over `v1.0.0` (`<= 64,358.8 µm²`)**, and **Slow OpenSTA `Fmax >= 65.0 MHz`**, preventing a repeat of `E0075` `council 2'b11`'s sign-inversion.

---

## 6. Peer Critique & External Collaboration Readiness Gate (SAAO / CASPER)

Before sharing this work for external scientific critique or proposing any collaboration with ground-based observatory instrumentation groups (such as **SAAO** SHOC/SEXTA engineers or **CASPER** radio-astronomy FPGA developers), this report establishes an explicit **readiness gate**.

> **Explicit Non-Claim Boundary:** External collaborator interest, observatory adoption, integration costs, operational reliability, and suitability for SAAO or CASPER telescopes remain **`NOT_EVALUATED`**. Zero external outreach has been conducted; all citations (`CMP-SHOC-1`, `CMP-SEXTA-1`, `CMP-CASPER-1`) are publicly published literature and repositories pinned solely as `UPSTREAM_OTHER_TECH` context.

### 6.1 Concrete Technical Questions for Peer Critique

1. **Architectural niche vs. COTS alternatives:** For deterministic single-shot optical-witness triggers (`25` words) or educational lab timing benches (`34` words), what concrete pedagogical, reproducibility, or deterministic-latency value does a standalone 130 nm Tiny Tapeout ASIC offer over a \$4 RP2040 PIO board or low-cost FPGA—and where does the 128-word / 2-TX / 1-RX boundary become too restrictive even for teaching?
2. **Statistical realism of `astro-ts-v1` (`G8` Track 1):** Real SHOC/EMCCD camera shutters exhibit non-Gaussian latency tails, USB/PCIe driver jitter bursts, leap-second/NTP step jumps, and variable exposure cadences. Do `astro-ts-v1`'s OLS drift slope (`ppm`) and 1-sigma bounds remain well-calibrated on real archived FITS timing logs, or are robust estimators (Theil–Sen / Huber) and explicit cadence-change segments required?
3. **Host-adapter timing closure vs. `V2-B` hardware capture:** In real multi-epoch calibration campaigns, does a `V2-B` 32-bit raw cycle counter (`20 ns` ticks on an un-disciplined local crystal, `85.9 s` wrap) materially improve observatory diagnostics without on-chip 1PPS frequency-offset discipline, or is keeping timing analytics in `v1.0.0 + host adapter` strictly simpler?
4. **Formal ISA specification depth (`G9`):** Is JSON-schema + dual-simulator conformance (`od128-isa-reference-v1.json`) sufficient for external third-party clean-room tool authors, or does cross-organization adoption justify authoring a native `.sail` model linked directly to `E0073` SymbiYosys assertions?

### 6.2 Prerequisites Required *Before* Approaching SAAO / CASPER Collaborators

Every item below must transition from `OPEN` to verified evidence **before** initiating formal outreach:

| Gate Item | Required Independent Evidence Before Outreach | Current Status |
|---|---|---|
| **P1 — Public Real-Data Validation (`astro-ts-v1`)** | Run an open-data adapter (e.g., public FITS timing headers or openly archived laboratory GPS-1PPS + photodiode logs) through untouched `ref_verifier.py` and `independent_reader.mjs`, preserving `0.0` R3 parity and documenting any real-world failure modes | `OPEN` (`OFFLINE_SYNTHETIC_FIXTURE` only today) |
| **P2 — Bench-Level Optical/Electrical Measurement** | Reproduce `optical_witness_trigger.asm` and `casper_sync_frame.asm` on an actual physical surrogate (iCE40UP5K / RP2040 fixture) driving a real LED/photodiode + GPS-1PPS receiver with oscilloscope-measured jitter and turnaround latency | `OPEN` (`MODEL_SIMULATION` only today) |
| **P3 — Fabricated Silicon Status Disclosure** | Explicitly state up front whether fabricated IHP 130 nm shuttle silicon is in hand or still `NOT_EVALUATED`, and never pitch `v1.0.0` as flight-qualified, radiation-tested, or observatory-production hardware | `READY` (enforced in this report & `E0084`–`E0088`) |
| **P4 — Clean Self-Contained Reproduction Artifact** | Confirm an independent external reviewer on Linux or Windows can run `python tools/verify_research_programme.py` from a fresh clone with zero Docker or proprietary tools and inspect all SHA-256 receipts (`E0083`–`E0088`) | **`VERIFIED`** (`E0088`) |
| **P5 — Owner Fluency & Independent Technical Defense (`G6`)** | Complete owner teach-back checkpoints in `docs/learning/progress.json` so the project lead can independently defend RTL, physical signoff, and negative results during peer Q&A | `OPEN` (`PENDING` per `G6`) |

---

## 7. One-Command Reproduction Instructions

From a checkout of the repository root with `.venv` and Node.js available (zero Docker required):

```powershell
# 1. Full one-command research programme verifier (graph, G7-G10 handoffs & SHA-256s,
#    live read-only G7/G8/G9/G10 runners, programme pytest suite, report/rollup checks,
#    and full tools/verify_v1_release.py zero-regression audit)
.venv\Scripts\python.exe -B tools\verify_research_programme.py

# 2. Regenerate curated E0088 evidence (fails closed if any gate fails)
.venv\Scripts\python.exe -B tools\verify_research_programme.py --write-evidence

# 3. Run G11 positive tests and tamper/negative controls
.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider test\test_research_programme.py

# 4. Confirm frozen v1.0.0 zero-regression audit & programme DAG closure
.venv\Scripts\python.exe -B tools\verify_v1_release.py
.venv\Scripts\python.exe -B tools\programme_goals.py status
```

Expected terminal signals:
- `tools/verify_research_programme.py` → **`PASS_G11_PROGRAMMABILITY_RESEARCH_REPORT`**
- `tools/verify_v1_release.py` → **`PASS_V1_RELEASE_READINESS_AUDIT`**
- `tools/programme_goals.py status` → **`ALL_GOALS_COMPLETE`** (`G7`, `G8`, `G9`, `G10`, `G11` all `DONE`, `0` invalid handoffs).
