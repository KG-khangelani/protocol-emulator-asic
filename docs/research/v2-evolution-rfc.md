# R5 Architectural Evolution RFC: Evaluating a Bounded Post-Submission `od128-sram-v2` Substrate (`0x23`) vs. Frozen `v1.0.0` (`0x22`)

- **Document ID:** `RFC-V2-EVOLUTION` (`G10`, Stage C / Wave 2)
- **Programme:** [Programmability Research Programme v0.2](../programme/README.md) · [G10 Spec](../specs/g10-scientific-workloads-and-v2-rfc.md) · [D86](../decisions/0086-adopt-programmability-research-programme-v0.2.md) · [D90](../decisions/0090-g10-scientific-workloads-and-v2-rfc.md)
- **Date:** 2026-12-07
- **Status:** Proposal for post-submission research only (**ZERO edits to frozen `v1.0.0` / `src/` / `tools/production-profile.json`**)
- **Frozen Baseline (`v1.0.0`):** `od128-sram-v1`, runtime `INTERFACE_ID = 0x22`, silicon commit `45c55f7cd95db2a883b0ffb5e864decd62d53601`, `20/20` locked IHP 130 nm `SG13CMOS5L` physical inputs intact, Jane Street submission deadline **18 January 2027**
- **Upstream Evidence Synthesized:** `E0045`–`E0083`, `E0084` (`G7` Capability Inventory), `E0085` (`G8` Astronomy Timestamp Verifier & Track 2 Trigger Boundary), `E0086` (`G9` Comparative PIO/FlexIO/Sail Study & ISA Spec), `E0087` (`G10` Multi-Domain Scientific/Educational Workloads)

---

## 1. Executive R5 Recommendation

> **Formal R5 Recommendation:** **`PROPOSE_BOUNDED_V2_BRANCH`** *(strictly post-submission, isolated experimental branch `od128-sram-v2` / `INTERFACE_ID = 0x23`; **`v1.0.0` (`0x22`) MUST remain 100% frozen through the 18 January 2027 competition deadline**, with `v1.0.0 + host adapter` as the immediately deployable multi-epoch scientific workflow).*

### Why This Recommendation Over the Other Two R5 Options

| R5 Option | Scientific Assessment | Verdict |
|---|---|---|
| `DEFER_V2` | Protects `v1.0.0`, but leaves `E0075`'s verified `od128-min` 7-op routed silicon headroom (`−3,527.2 µm²`, `−16` FFs, `−12.22%` wirelength, `+463 ps` Slow slack) unexploited and leaves the `W17`/`W18`/`W20` scientific timing boundaries untested by any falsifiable hardware hypothesis. | Rejected |
| `KEEP_V1_PLUS_HOST_ADAPTER` | **Valid and immediately operational today** for multi-epoch scientific verification (`G8` Track 1/2, `G10` Workload B `WL_SCI_CASPER_SYNC_ADAPTER`) and bounded lab benches (`G10` Workload A `WL_EDU_PULSE_DELAY_BENCH`). Serves as the **automatic fallback target** if any `v2` candidate fails routed `CHIP_COMPLETE` gates — but cannot eliminate `load_mode`'s `engine_rst_n=0` wipe (`118–126`-edge reload) or provide on-chip monotonic arrival timestamps without RTL change. | **Active `v1.0.0` Operating Model & Automatic Fallback** |
| **`PROPOSE_BOUNDED_V2_BRANCH`** | Keeps `v1.0.0` (`0x22`) **100% untouched** for the 18 Jan 2027 submission, while specifying an exact, minimal, area-neutral post-submission experiment: reclaim silicon budget via the already-routed `od128-min` 7-op core (`E0075`), evaluate at most three narrowly scoped primitives (`V2-A` warm-rearm/ping-pong, `V2-B` 32-bit monotonic cycle-counter capture, `V2-C` `council 2'b11` atop 7-op), and enforce hard routed `CHIP_COMPLETE` rejection gates. | **ADOPTED (`D90`)** |

---

## 2. Complete Measured `v1.0.0` Boundary Failure Catalog (`G7` + `G8` + `G9` + `G10`)

Across 21 cataloged `v1.0.0` workloads (`G7`), the SAAO SHOC / SEXTA astronomy demonstrator (`G8`), the four-axis Raspberry Pi PIO / NXP FlexIO / Sail comparative study (`G9`), and three new multi-domain scientific/educational workloads (`G10`), **every verified architectural boundary on frozen `od128-sram-v1` (`0x22`) reduces to six concrete, evidence-pinned mechanisms**:

### Boundary B1 — Single-Shot Execution & `load_mode` State-Reset Wipe
- **Observed Failures:** `G7:W17` (continuous autonomous UART RX / I²S audio / 512-slot DMX / event rearming), `E0070` (`detector.json` cold load `126` edges > `28`-edge execution; `feed_fixture.json` cold load `118` edges > `15`-edge execution), `G8` Track 2 (`optical_witness_trigger.asm` requires host reload between exposures), `G10` Workload B (`WL_SCI_CASPER_SYNC_ADAPTER` requires host epoch stepping), and `G10` Workload C (`PROBE_C3_STICKY_HALT_AND_LOAD_MODE_RESET_WIPE`).
- **Measured Root Cause (`od128-isa-reference-v1.json`, `src/project.v:57`):**
  - `HALT` enters a sticky terminal state until reset; `LOOP` is bounded to `count <= 255` and cannot nest or branch back on external command without falling into unbounded timeout warnings.
  - Entering public-pin loader mode (`ui_in[7] == 1`) — even for a single 1-cycle `TX0` register write (`ui_in = 0xE1`, proved bit-exact in `G10` Probe C3 across `od128_sim.py` and `od128_engine.mjs`) — synchronously forces `engine_rst_n = 0`, wiping `pc`, `gpio_value`, `gpio_oe`, `loop_*`, and `shift_*`, and clearing `rx_valid = 0`.
- **Impact:** Prevents glitch-free continuous multi-event rearming and prevents updating `TX0`/`TX1` while holding live GPIO levels.

### Boundary B2 — No Monotonic Hardware Timestamp / Cycle Counter & 16-Bit Wait Ceiling
- **Observed Failures:** `G7:W18` (UTC wall-clock timekeeping), `G8` Track 2 (multi-second SHOC/SEXTA exposure campaigns), `G10` Workload B (`casper_nominal.json` spans `25,000,000` cycles = `500 ms` across 5 epochs @ 50 MHz), and `G10` Workload C (`OBST_NO_MONOTONIC_COUNTER`, `PROBE_C1_WAIT_16BIT_HORIZON_OVERFLOW`).
- **Measured Root Cause (`od128-isa-reference-v1.json`):**
  - `od128-sram-v1` has **`0` free-running monotonic counter registers** and **`0` edge-timestamp capture registers**.
  - Both `WAIT` and `WAIT_PIN` cap their countdown operand at **16 bits (`0..65,535` cycles = `1.31072 ms` max spacing @ 50 MHz)**, and `wait_left` is neither monotonic nor readable via runtime registers `0x60..0x67`. Attempting `WAIT cycles=100000` (2.0 ms @ 50 MHz) fails closed in `tools/assembler.py` (`AssemblyError`, proved in `G10` Probe C1).
- **Impact:** Any scientific timestamping workload longer than `1.31 ms` requires external host UTC/cycle bookkeeping (`REPRESENTABLE_WITH_HOST_ADAPTER` or `UNSUPPORTED_BY_V1_ISA`).

### Boundary B3 — Narrow Data Path (`2 TX + 1 RX` Bytes, `0` FIFO/DMA, Single-Engine Concurrency)
- **Observed Failures:** `G7:W01` (UART RX needs D19 host polling `H+L <= 10P` to avoid overwriting sole `rx_result`), `W07` (WS2812B limited to 2 arbitrary bytes/run), `W11` (single I²S stereo frame/run), `W12` (Null Start Code + 2 DMX dimmer slots/run), `W17` (streaming), and `G10` Workload C (`OBST_SINGLE_BYTE_RX_NO_FIFO`).
- **Comparative Contrast (`G9` Axis 1, `UPSTREAM_OTHER_TECH`):**
  - **Raspberry Pi RP2040 PIO (`CMP-PIO-1`):** `4 × 32`-bit TX FIFO + `4 × 32`-bit RX FIFO per state machine (joinable to `8 × 32`-bit) wired to SoC DMA (`DREQ`), across **8 concurrent SMs** (2 blocks × 4 SMs) with `16.8` fractional clock dividers.
  - **NXP FlexIO (`CMP-FLEXIO-1`, `AN12174`):** Double-buffered 32-bit `SHIFTBUF` registers per shifter with hardware DMA requests (`SHIFTSTAT`) and parallel 1/4/8/16-bit modes.
  - **`od128-sram-v1` (`MEASURED`):** `2` TX payload bytes (`TX0`, `TX1`), `1` raw RX byte (`rx_result`), `0` FIFO depth, `0` DMA, `1` execution engine. Every new 8-bit serial RX commit unconditionally overwrites `rx_result`.
- **Impact:** Multi-event burst capture without host stalling and continuous high-duty streaming exceed `v1.0.0`'s register file by construction.

### Boundary B4 — `WAIT_PIN` Theorem T3 Abort-Coupling Obstruction & `council 2'b11` PnR Sign-Inversion
- **Observed Failures:** `G7:W03` (SPI Mode-0 target forced to `126/128` literal words in `E0056`), `G7:W20` (dynamic-`TX0` SPI target with CS-abort recovery is `UNSUPPORTED_BY_V1_ISA`), `G9` Axis 4, and `G10` Workload C (`OBST_T3_ABORT_COUPLING`, `PROBE_C2_WAIT_PIN_2B11_T3_OBSTRUCTION`).
- **Formal Proof (`E0073`, SymbiYosys + Z3 unbounded k-induction):**
  - **Theorem T3a & T3b:** On frozen `0x22`, `WAIT_PIN(on_timeout=label)` — both immediate (`timeout=0`) and waiting expiry (`timeout=1..65535`) — unconditionally clears `loop_active`, `shift_active`, `shift_bits_done`, and `shift_period`. Reserved encoding `WAIT_PIN[25:24] == 2'b11` (`0xC3000001`) deterministically enters `FAULTED` at `pc=0` (proved bit-exact in `G9` `V12a` and `G10` Probe C2).
- **Critical Physical Lesson — Pre-PnR vs. Routed Sign-Inversion (`E0072` vs. `E0075`):**
  - In `E0072` pre-PnR Yosys mapping, `council_non_abort_waitpin` (`WAIT_PIN[25:24]=2'b11`) unlocked an **88-word full-duplex dynamic-`TX0` SPI target** (shrinking `126w → 88w`, `−30.2%`) and looked **`−0.82%` smaller** (`44,349.1` vs `44,717.8 µm²`, `+0` FFs).
  - In `E0075` **actual placed-and-routed 130 nm `SG13CMOS5L` PnR**, the area delta **flipped sign** to **`+5.28%` routed stdcell area (`64,529.1` vs `61,294.1 µm²`)**, **`+13.32%` routed wirelength (`257.22` vs `226.97 mm`)**, **`+11.7%` typical power (`1.846` vs `1.652 mW`)**, and **Slow-corner `Fmax` fell `69.42 → 63.82 MHz`** (`+5.5959 → +4.3299 ns` slack at 50 MHz) as the critical path shifted onto `store.program_memory` (`A_ADDR`).
- **Methodological Law Derived for `v2`:** **Nominal pre-PnR mapping NEVER proves routed silicon cost or timing closure.** Every `v2` candidate delta MUST close full placed-and-routed `SG13CMOS5L` PnR before acceptance.

### Boundary B5 — Quantified Opcode-Minimization Headroom (`od128-min` 7-Op in `E0072` / `E0075` / `E0077`)
- **Measured Routed Silicon Evidence (`E0075` + `E0077`, `POST_ROUTE_SIGNOFF`):**

| Routed 130 nm CMOS5L Chip (`8×4` Tile, `1,225,260 µm²`) | FFs | Routed Stdcell Area (µm²) | Total Active w/ SRAM (µm²) | Routed Wire (mm) | Slow `Fmax` (50 MHz Slack) | Typ `Fmax` | Typ Power @ 50 MHz | DRC / LVS / EQY |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Frozen `v1.0.0` / `v0.1.0` (`0x22`, 9 ops) | `353` | `61,294.1` (`+0.00%`) | `110,782.6` (`+0.00%`) | `226.97` (`+0.00%`) | `69.42 MHz` (`+5.596 ns`) | `89.98 MHz` | `1.652 mW` | `0 / 0 / 532/532` |
| **Routed `od128-min` (7 ops, no `SHIFT_BURST`/`STEP`)** | **`337` (`−16`)** | **`57,766.9` (`−5.75%`)** | **`107,255.4` (`−3.18%`)** | **`199.24` (`−12.22%`)** | **`71.73 MHz` (`+6.059 ns`)** | **`95.99 MHz`** | **`1.594 mW` (`−3.5%`)** | **`0 / 0 / 516/516`** |
| Routed `council 2'b11` (9 ops + non-abort `WAIT_PIN`) | `353` (`+0`) | `64,529.1` (`+5.28%`) | `114,017.6` (`+2.92%`) | `257.22` (`+13.32%`) | `63.82 MHz` (`+4.330 ns`) | `96.51 MHz` | `1.846 mW` (`+11.7%`) | `0 / 0 / 532/532` |

- **Key Architectural Insight for R5:** Removing `SHIFT_BURST` and `SHIFT_STEP` (`od128-min`) preserved **all protocol families within 128 words** (UART TX `8w → 16w`, PS/2 RX `24w → 25w`, Manchester CDR RX `65w → 73w`, I²C `write_read` `96w → 97w`; `G8` `optical_witness_trigger.asm` and `G10` `casper_sync_frame.asm` trivially lower from `SHIFT_BURST` to `LOOP + DRIVE + SAMPLE` in `+4` words each) while reclaiming **`3,527.2 µm²` of routed stdcell area**, **`16` flip-flops**, **`27.73 mm` of routed wirelength**, and **`+463 ps` of Slow-corner setup slack**. This reclaimed headroom is the exact silicon budget that makes a **bounded, area-neutral `v2` evaluation** scientifically compelling!

### Boundary B6 — Explicitly Out-of-Scope Workloads (Rejected from `v2` Design Space)
To preserve the core research question (*"smallest computational substrate under hard temporal constraints"*), `v2` explicitly **refuses** to chase workloads belonging to general-purpose CPUs, high-speed PHYs, or SoC peripherals:
1. **`W15` (10BASE-T Ethernet `< 100 MHz`):** Z3 SMT (`E0076`) proved `H_min = 5` clocks/half-bit (`UNSAT < 100.0 MHz`, above `v1.0.0`'s `69.42 / 89.98 / 98.94 MHz` OpenSTA corners); Ethernet also requires differential drivers and online CRC-32.
2. **`W16` (CAN 2.0 / USB Low-Speed bit-stuffing & online CRC):** Requires ALU, run-length arithmetic counter, LFSR/CRC polynomial engine, and differential NRZI transceiver.
3. **`W19` (FITS/CSV/JSON log parsing & OLS floating-point analytics):** Strictly offline host software (`G8` Track 1, `G10` Workload B host adapter).
4. **General-purpose CPU / Multi-SM PIO / Wide DMA replication (`G9` Axis 1):** Adding 4–8 concurrent state machines, 32-bit FIFOs, or fractional dividers would abandon the ~800-line standalone single-engine niche.
5. **Unmeasured physical/analog claims (`W21`, `C10`–`C13`):** Fabricated 130 nm silicon, physical DS18B20 parasite power, observatory/flight qualification, and radiation tolerance remain **`NOT_EVALUATED`** until physical tape-out and laboratory testbench measurements exist.

---

## 3. Proposed Bounded `v2` Hardware Architecture (`od128-sram-v2`, `INTERFACE_ID = 0x23`)

All work below is authorized **only on an isolated post-submission experimental branch** (never touching `v1.0.0` `main` / `src/` before submission). Every candidate delta is evaluated **individually and incrementally atop `V2-0`** to prevent hidden area/timing regressions:

### Step V2-0 — Compact 7-Opcode Foundation (Proven Budget Reclaim)
- Adopt `E0075`'s verified `od128-min` 7-opcode core (`SET`, `WAIT`, `WAIT_PIN`, `LOOP`, `DRIVE`, `SAMPLE`, `HALT`), retiring `SHIFT_BURST` and `SHIFT_STEP`.
- **Verified baseline headroom before adding any new feature:** `337` FFs (`−16`), `57,766.9 µm²` routed stdcells (`−5.75%`), `199.24 mm` wirelength (`−12.22%`), `71.73 MHz` Slow `Fmax` (`+463 ps`).
- **Instruction space freed:** Bit `[21]` (`burst_mode=1`) and `phase_op=2'b00` in opcode group `2'b10` become clean, non-conflicting encoding slots for `0x23`.

### Candidate Delta V2-A — Non-Resetting Warm-Rearm & 2-Slot Event Buffer (Addresses B1 + B3)
- **Minimal hardware delta (~18–26 FFs estimated; exact cost MUST be measured in routed `SG13CMOS5L` PnR):**
  1. **Decouple register update from full engine reset:** Add a dedicated non-resetting `REARM` / live-shadow data-register write path (or single `REARM` opcode in vacated `2'b10` slot `burst_mode=1` that jumps to `pc=0` / target label when an external pin or host handshake bit pulses, *without* wiping `gpio_oe`/`gpio_value` or requiring the `118–126`-edge SRAM reload).
  2. **2-entry RX ping-pong buffer (`RX0`, `RX1` + 2-bit occupancy/overflow sticky flag on runtime readback addresses `0x08`–`0x09`):** Allows the engine to commit event/frame `N+1` while the host reads event `N` asynchronously without D19 single-byte overwrite hazards (`W01`, `G10` Workload C).
- **Direct workload payoff:** Eliminates the `E0070` `118–126`-edge cold-reload penalty, eliminates single-byte RX drop in continuous UART/sensor capture, and enables glitch-free multi-epoch stepping for `G8` Track 2 and `G10` Workload B.

### Candidate Delta V2-B — Free-Running 32-Bit Monotonic Cycle Counter + Edge-Latch Capture (Addresses B2)
- **Minimal hardware delta (~64 FFs: one 32-bit incrementer `cycle_cnt[31:0]` + one 32-bit capture latch `cap_ts[31:0]`, or 24-bit `48 FFs` if area-tight; zero ALU, zero instruction-word widening):**
  - Increments monotonically on every `rst_n=1` clock edge (32-bit @ 50 MHz wraps every **`85.899 s`**, extending `v1.0.0`'s `1.311 ms` limit by **`65,536×`** — enough for multi-epoch SHOC/SEXTA/CASPER synchronization windows!).
  - Latches `cap_ts <= cycle_cnt` atomically whenever `WAIT_PIN` matches its target pin level (or via an explicit 1-bit flag in `WAIT_PIN` / vacated `2'b10` `STAMP` op), readable non-intrusively byte-by-byte via runtime readback `ui_in = 0x68..0x6B` (`TS0..TS3`) without disturbing GPIO or execution!
- **Direct workload payoff:** Moves bounded event timestamp capture (`G8` Track 2, `G10` Workload B & Workload C) from `UNSUPPORTED_BY_V1_ISA` to on-chip deterministic hardware capture (`20 ns` resolution at 50 MHz flow target).

### Candidate Delta V2-C — Conditional `council 2'b11` Atop 7-Op `od128-min` (Addresses B4)
- **Experiment:** Test `WAIT_PIN[25:24]=2'b11` (`preserve_shift` on `abort_to`, `+0` FFs) **strictly atop `V2-0` (`od128-min` 7-op)** rather than atop the 9-op baseline.
- **Falsifiable hypothesis:** Removing `SHIFT_BURST`/`SHIFT_STEP` decode and mux trees first (`−12.22%` wirelength in `E0075`) may relieve the `store.program_memory` `A_ADDR` routing congestion that caused `council 2'b11`'s `+5.28%` / `63.82 MHz` sign-inversion in `E0075`. If `A_ADDR` congestion persists under routed PnR, **drop `V2-C` immediately** without holding up `V2-A`/`V2-B`.

### Proposed Ablation Matrix for Post-Submission `v2` Study
Every candidate MUST be routed independently on the exact `8×4` `SG13CMOS5L` flow so individual costs cannot hide behind a bundle:
1. `V2-0` (`od128-min` 7-op baseline — already routed in `E0075`)
2. `V2-0 + V2-A` (warm-rearm + 2-entry RX ping-pong)
3. `V2-0 + V2-B` (32-bit monotonic cycle counter + `WAIT_PIN` timestamp capture)
4. `V2-0 + V2-C` (7-op + shift-preserving `WAIT_PIN 2'b11`)
5. `V2-0 + V2-A + V2-B` (combined scientific timing & warm-rearm candidate; add `V2-C` only if it passes Gate 3 independently)

---

## 4. Mandatory `CHIP_COMPLETE` Evaluation Gates & Automatic Rejection Rules

No `v2` RTL may be promoted or claimed as an improvement over `v1.0.0` unless **all five gates** pass under [`docs/research/evaluation-contract.md`](evaluation-contract.md):

| Gate | Requirement | Quantitative Pass Criterion | Automatic Rejection / Falsification Trigger |
|---|---|---|---|
| **Gate 1 — Sail-Style Spec & Workload Closure** | Author `docs/specs/od128-isa-reference-v2.json` (`0x23`) + dual Python/Node simulator parity (`od128_sim` vs `od128_engine`) | `0` Py↔JS mismatches across all `0x23` conformance vectors; `100%` of `W01`–`W14` + `G8` Track 2 + `G10` Workloads A/B pass in `<= 128` words with `0` protocol-specific RTL; `G10` Workload C bounded timestamp/rearm benchmark flips from `UNSUPPORTED_BY_V1_ISA` to `REPRESENTABLE_ON_V2` | Any mandatory protocol (`UART`/`SPI`/`I2C`) regresses or overflows `128` words |
| **Gate 2 — Formal & Differential Verification** | SymbiYosys + Z3 k-induction + 3-backend fuzzer + Yosys EQY | All `0x23` safety/control-flow theorems proved unbounded + mutant caught; `>= 30,000` differential edges (`0` mismatches vs Icarus/Verilator/netlist); **`100%` Yosys EQY RTL↔routed-netlist proof** + mutant caught | Any unproven EQY cell or differential mismatch |
| **Gate 3 — Full-Flow Routed 130 nm `SG13CMOS5L` `CHIP_COMPLETE`** | Exact `SramPortsClassic` LibreLane flow on unchanged `8×4` die (`1,225,260 µm²`) with real `256×32` SRAM macro | **`0` KLayout DRC (`327` rules)**, **`0` Netgen LVS**, **`0` Route/Antenna DRC**, **Slow OpenSTA `Fmax >= 65.0 MHz`** (`>= +4.615 ns` setup slack @ 50 MHz), **Fast Hold slack `>= 0.30 ns`**, **routed stdcell area `<= 64,358.8 µm²` (`<= +5.0%` over `v1.0.0`'s `61,294.1 µm²`)** | **AUTO-REJECT** if routed stdcell area exceeds `+5.0%` over `v1.0.0` OR Slow `Fmax < 65.0 MHz` (prevents repeating `E0075` `council 2'b11`'s `63.82 MHz` / `+5.28%` sign-inversion!) |
| **Gate 4 — Post-Route Gate-Level & PDN/CTS Signoff** | Matched `E0078`–`E0081` signoff depth | Post-route gate-level protocol suite `100%` PASS; `PDNSim` worst sag `< 5 mV`; `0` CMP violations; `0` DRV/slew/cap violations across Slow/Typ/Fast corners | Any post-route GL mismatch or signoff violation |
| **Gate 5 — `v1.0.0` Zero-Regression & Automatic Fallback** | `python tools/verify_v1_release.py` | Frozen `v1.0.0` (`0x22`) tag, `20/20` locked physical inputs, and `E0045`–`E0087` remain `100%` intact | If all `v2` candidates fail Gate 3, formally close the branch as a negative architectural result and revert to **`KEEP_V1_PLUS_HOST_ADAPTER`** |

---

## 5. Compatibility, Versioning & Migration Rules (`0x22` → `0x23`)

1. **Immutable `v1.0.0` Runtime Identity (`0x22`):**
   - Frozen `v1.0.0` silicon ALWAYS reports `INTERFACE_ID = 0x22` on register `7` (`ui_in = 0x67` runtime readback). No RTL edit may reuse `0x22`.
2. **Mandatory `v2` Runtime Identity Bump (`0x23`):**
   - Any post-submission `od128-sram-v2` candidate MUST report **`INTERFACE_ID = 0x23`** on register `7` (`0x67`) and require `.target od128-sram-v2` in assembly sources.
   - Host loaders (`tools/assembler.py` load plan) check `identify (0x67) == expected_interface_id` at step 1, guaranteeing fail-closed rejection if a `0x22` binary is mistakenly sent to `0x23` hardware or vice versa.
3. **Explicit Non-Compatibility of Retired `SHIFT_BURST`/`SHIFT_STEP` Opcodes & Deterministic Source Lowering:**
   - Because `V2-0` adopts `od128-min` (7 ops), `0x23` is **deliberately source-migrated, not wire-binary-compatible** with legacy `0x22` programs using `SHIFT_BURST` or `SHIFT_STEP`.
   - Any legacy `SHIFT_BURST`/`SHIFT_STEP` encoding not reallocated in `0x23` MUST trap fail-closed into `FAULTED`.
   - Deterministic source-level lowering to `DRIVE` + `SAMPLE` is already proven in `E0072`/`E0075` across every affected `v1.0.0` family:
     - `uart_tx.asm`: `8w → 16w` (`+8w`, 12.5% of 128w)
     - `ps2_rx.asm`: `24w → 25w` (`+1w`, 19.5% of 128w)
     - `manchester_rx.asm`: `65w → 73w` (`+8w`, 57.0% of 128w)
     - `i2c_write_read.asm`: `96w → 97w` (`+1w`, 75.8% of 128w)
     - `G8` `optical_witness_trigger.asm` (`25w → ~29w`) and `G10` `casper_sync_frame.asm` (`24w → ~32w`) both retain `> 75%` free SRAM headroom.
4. **Non-Aliasing Runtime Register Map Extension (`0x00..0x07` Preserved):**
   - Legacy register addresses `0..7` (`program_length`, `TX0`, `RX`, `RX_VALID`, `TX1`, `program_bank`, `PC`, `INTERFACE_ID`) keep identical offsets and semantics on `0x23`.
   - New `0x23` runtime-readable status/timestamp registers MUST allocate strictly from unused addresses **`8..31` (`0x68..0x7F` runtime readback)**:
     - `0x08` (`0x68`): `TS_BYTE0` (`cap_ts[7:0]`)
     - `0x09` (`0x69`): `TS_BYTE1` (`cap_ts[15:8]`)
     - `0x0A` (`0x6A`): `TS_BYTE2` (`cap_ts[23:16]`)
     - `0x0B` (`0x6B`): `TS_BYTE3` (`cap_ts[31:24]`)
     - `0x0C` (`0x6C`): `RX1` (ping-pong secondary RX byte)
     - `0x0D` (`0x6D`): `BUF_STATUS` (`{5'd0, rx_overflow, rx_count[1:0]}`)
5. **Parallel Verification Preservation:**
   - `v1.0.0` (`0x22`) simulator, assembler target, capability inventory (`E0084`), ISA reference spec (`E0086`), and `tools/verify_v1_release.py` MUST remain runnable side-by-side without alteration.

---

## 6. Provenance & Honest Claim Boundaries (`R4`)

- **Frozen `v1.0.0` protection:** Zero files in `src/`, `info.yaml`, `tools/production-profile.json`, `docs/releases/v1.0.0.md`, or `evidence/E0045`–`E0086` were modified to produce this RFC.
- **What is `MEASURED` / `POST_ROUTE_SIGNOFF`:** All `v1.0.0`, `od128-min`, and `council 2'b11` area, wirelength, FF, OpenSTA `Fmax`, DRC, LVS, and EQY numbers cited above (`E0072`–`E0081`), plus all `G7`–`G10` behavioral simulation and boundary probe outcomes (`E0084`–`E0087`).
- **What is `NOT_EVALUATED`:** Every proposed `v2` delta (`V2-A`, `V2-B`, `V2-C` atop `od128-min`) has **NOT** yet been implemented in RTL, simulated, or routed in `SG13CMOS5L`; its FF estimates are architectural budgets only, subject to falsification under Gate 3. Fabricated 130 nm IHP silicon and live observatory/field deployments remain **`NOT_EVALUATED`**.
