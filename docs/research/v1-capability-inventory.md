# `v1.0.0` Capability Inventory & Immutability Audit (`G7` / Stage A)

- **Machine-readable source of truth:** [`v1-capability-inventory.json`](v1-capability-inventory.json) (`schema: "v1-capability-inventory-v1"`)
- **Programme:** [Programmability Research Programme v0.2](../programme/README.md) · [G7 Spec](../specs/g7-v1-capability-inventory.md) · [D86](../decisions/0086-adopt-programmability-research-programme-v0.2.md) · [D87](../decisions/0087-g7-v1-capability-inventory.md)
- **Automated verifier:** [`tools/audit_v1_inventory.py`](../../tools/audit_v1_inventory.py) · **Evidence:** [`evidence/E0084-v1-capability-inventory/`](../../evidence/E0084-v1-capability-inventory/README.md)

## 1. Frozen `v1.0.0` Hardware Identity & Immutability Baseline

`v1.0.0` freezes the unchanged twice-reproduced `v0.1.0` physical silicon candidate (`od128-sram-v1`, runtime interface ID `0x22`) in an `8×4` Tiny Tapeout IHP 130 nm `SG13CMOS5L` footprint at a 50 MHz flow target:

| Property | Verified Frozen Value |
|---|---|
| Release tag (`git rev-parse v1.0.0`) | `d4c6f101c38001aecdbaaf76b741616693570f0f` (annotated tag) → commit `9ed293edfa8f4121d50b93b861c76d496788db1b` |
| Prior immutable tags | `v0.1.0` (`6a17158d...` → `5bdc0e6b...`), `v0.1.1` (`91a731ca...` → `02283414...`) |
| Physical silicon producer commit (`E0047`) | `45c55f7cd95db2a883b0ffb5e864decd62d53601` |
| G2 SRAM qualification commit / run (`E0045`) | `94a30825c633778b8fb1b8374b79d1a419d3fc96` / GitHub Actions run `43348171110` |
| Submitted CMOS5L gate-level netlist SHA-256 | `2a0304aebbb2c9a287cc16ac0e61221116c4f2001420baa7df9c0ab1f035cd2e` |
| Locked physical inputs (`tools/production-profile.json`) | `20/20` files verified via `tools/production_sram.py` (`profile_sha256: 85b0c962...`, `metadata_sha256: 81bacf39...`) |
| Instruction store & ISA | `128 × 32`-bit SRAM words (one 256×32 macro, 16 banks of 32 bytes), **9 opcodes**: `SET`, `WAIT`, `HALT`, `WAIT_PIN`, `LOOP`, `SHIFT_STEP`, `SHIFT_BURST`, `DRIVE`, `SAMPLE` |
| Datapath & state limits | `2` TX payload bytes (`TX0`, `TX1`), `1` raw RX byte register, `0` hardware FIFO/DMA, `0` general-purpose ALU registers, `0` monotonic wall-clock counters, 16-bit max wait (`65,535` cycles = `1.31 ms` @ 50 MHz) |

## 2. R1 Workload Classification Taxonomy (Zero Double-Counting)

Every workload is assigned exactly one of four disjoint **R1** labels:

- **`REPRESENTABLE_ON_V1`**: Fits `<= 128` words on frozen `v1.0.0` (`0` RTL changes) and completes its bounded protocol/event contract on-chip without host-side protocol computation during the run.
- **`REPRESENTABLE_WITH_HOST_ADAPTER`**: Runs `<= 128` words on frozen `v1.0.0` (`0` RTL changes) only when paired with a documented external host adapter (e.g., D19 UART RX polling, PS/2 odd-parity validation on `uio[4]`, or pre-normalized feed signals).
- **`UNSUPPORTED_BY_V1_ISA`**: Cannot be expressed on frozen `v1.0.0` due to proved timing/clock floors, missing hardware units (ALU, CRC, FIFO, monotonic counter), or formal ISA control-flow obstructions (`E0073` Theorem T3).
- **`INCONCLUSIVE`**: Digital model or partial surrogate evidence exists, but required physical/analog measurements remain missing.

Parameter-tweaked, clock-retimed, mode-enumerated, or historical-iteration files are **grouped inside their parent workload** rather than counted as new families.

### 2.1 Qualified `v1.0.0` Protocol & Waveform Families (`W01`–`W12`, `0` RTL Delta)

| ID | Family | R1 Label | Words (`<= 128`) | Grouped Variants (Not Double-Counted) | Primary Status / Provenance | Evidence |
|---|---|---|---:|---|---|---|
| `W01` | **UART 8N1 TX & Bounded 2-Frame RX** | `REPRESENTABLE_WITH_HOST_ADAPTER` | `8` (`uart_tx`, `uart_rx`) | E0049 manual 17w/18w; E0051–E0054 12.5 MHz FPGA; E0076 Z3 12.5/69.42 MHz 8w | `PASS` / `MODEL_SIMULATION` + `FPGA_SURROGATE` | `E0045`–`E0047`, `E0050`–`E0054`, `E0076` |
| `W02` | **SPI Host (All 4 Modes, MSB & LSB)** | `REPRESENTABLE_ON_V1` | `8–10` (8 files) | All 8 CPOL/CPHA/bit-order `.asm` files grouped (1,052 scored transfers) | `PASS` / `MODEL_SIMULATION` | `E0045`–`E0047`, `E0050` |
| `W03` | **SPI Externally-Clocked Target (Abort + Watchdog)** | `REPRESENTABLE_ON_V1` | `126` (`target.asm`) | Historical 59w (`E0049`), 120w (`E0055`), 123w (`E0056`) | `PASS` / `MODEL_SIMULATION` + `FPGA_SURROGATE` | `E0055`–`E0057`, `E0065`, `E0069` |
| `W04` | **Standard-Mode I²C Controller (100 kHz Open-Drain)** | `REPRESENTABLE_ON_V1` | `53–96` (`write`/`read`/`write_read`) | All 3 transaction `.asm` files + E0058/E0064 108w 24-clk SDA guard | `PASS` / `MODEL_SIMULATION` + `FPGA_SURROGATE` | `E0045`–`E0047`, `E0058`–`E0060`, `E0064` |
| `W05` | **1-Wire Master (DS18B20 Reset + `CC B4` + 17th Slot)** | `REPRESENTABLE_ON_V1` | `85` (`power_query`, `board`) | 50 MHz RTL (`power_query.asm`) & 12.5 MHz board (`board.asm`) | `PASS` / `MODEL_SIMULATION` + `FPGA_SURROGATE` | `E0049`, `E0061`, `E0062`, `E0066` |
| `W06` | **Triggered Fault-Injection / Waveform Replay** | `REPRESENTABLE_ON_V1` | `20` (`control`, `timing_fault`) | Nominal (`control.asm`) & +2-clk fault (`timing_fault.asm`) | `PASS` / `MODEL_SIMULATION` | `E0048` |
| `W07` | **WS2812B / NeoPixel Pulse-Width NZR TX (800 kHz)** | `REPRESENTABLE_ON_V1` | `18` (`ws2812b_tx.asm`) | E0076 Z3 18w retimings (5.00, 12.5, 50, 69.42, 89.98 MHz) | `PASS` / `MODEL_SIMULATION` | `E0068`, `E0076` |
| `W08` | **IEEE 1149.1 JTAG 4-Wire TAP Master (1 MHz)** | `REPRESENTABLE_ON_V1` | `60` (`jtag_tap_scan.asm`) | Single canonical 16-state `IR`+`DR` scan image | `PASS` / `MODEL_SIMULATION` | `E0068` |
| `W09` | **PS/2 Open-Drain Keyboard RX + Host Parity (12.5 kHz)** | `REPRESENTABLE_WITH_HOST_ADAPTER` | `24` (`ps2_rx.asm`) | E0075 25w 7-op `od128-min` ablation noted | `PASS` / `MODEL_SIMULATION` | `E0068` |
| `W10` | **Self-Clocking Manchester TX (0-Skew) & Per-Bit CDR RX** | `REPRESENTABLE_ON_V1` | `92` TX / `65` RX | E0076 Z3 5.00 & 6.942 Mbit/s 92w TX; E0075 73w 7-op RX | `PASS` / `MODEL_SIMULATION` | `E0071`, `E0073`, `E0076` |
| `W11` | **Philips I²S Stereo Digital Audio Master (1.000 MHz)** | `REPRESENTABLE_ON_V1` | `30` (`i2s_stereo_tx.asm`) | Single canonical Left `TX0` / Right `TX1` stereo frame | `PASS` / `MODEL_SIMULATION` | `E0082` |
| `W12` | **ANSI E1.11 DMX512-A Stage Lighting TX (250 kbaud 8N2)** | `REPRESENTABLE_ON_V1` | `18` (`dmx512_tx.asm`) | Single canonical BREAK + MAB + Slot 0 + `TX0`/`TX1` frame | `PASS` / `MODEL_SIMULATION` | `E0082` |

### 2.2 `E0070` Bounded JSON Event Profiles (`W13`–`W14`, `0` RTL Delta)

| ID | Profile | R1 Label | Words / Max Edges / Cold-Load | Key Boundary | Primary Status / Provenance | Evidence |
|---|---|---|---:|---|---|---|
| `W13` | **Detector Control Handshake (`detector.json`)** | `REPRESENTABLE_ON_V1` | `14w` / `28` edges / `126` load | Single-shot digital handshake; no readout, timestamping, or continuous rearming | `PASS` / `MODEL_SIMULATION` | `E0070` |
| `W14` | **Redundant Feed Arbitration (`feed_fixture.json`)** | `REPRESENTABLE_WITH_HOST_ADAPTER` | `13w` / `15` edges / `118` load | Consumes externally normalized valid flags; no feed parsing or continuous rearming | `PASS` / `MODEL_SIMULATION` | `E0070` |

### 2.3 Explicit Unsupported & Inconclusive Workload Classes (`W15`–`W21`)

| ID | Workload Class | R1 Label | Root Architectural / Evidentiary Obstruction | Status / Provenance | Evidence |
|---|---|---|---|---|---|
| `W15` | **10BASE-T Ethernet 10 Mbit/s (`< 100 MHz`)** | `UNSUPPORTED_BY_V1_ISA` | Z3 formally proved `H_min = 5` clocks/half-bit (max 5.00 Mbit/s @ 50 MHz, 6.942 Mbit/s @ 69.42 MHz slow `Fmax`; **UNSAT `< 100.0 MHz`**); no differential PHY or CRC-32. | `FAIL` / `MODEL_SIMULATION` & `POST_ROUTE_SIGNOFF` | `E0071`, `E0074`, `E0076` |
| `W16` | **Dynamic Bit-Stuffing & Online CRC (CAN 2.0, USB-LS)** | `UNSUPPORTED_BY_V1_ISA` | No ALU, no run-length counter register, no CRC/LFSR hardware, no branch-on-arithmetic, no differential NRZI transceiver. | `NOT_APPLICABLE` / `MODEL_SIMULATION` | `E0045`, `E0072`, `E0073` |
| `W17` | **Continuous Autonomous Rearming & Streaming Without Host Reload** | `UNSUPPORTED_BY_V1_ISA` | Only 2 TX bytes (`TX0`/`TX1`), 1 raw RX register, zero FIFO/DMA; cold reload (118–126 edges) exceeds single-shot event execution (15–28 edges). Covers continuous UART RX, event rearming, I²S streams, and 512-slot DMX. | `FAIL` / `MODEL_SIMULATION` | `E0045`, `E0047`, `E0070`, `E0082` |
| `W18` | **Monotonic Wall-Clock UTC Timestamping** | `UNSUPPORTED_BY_V1_ISA` | No free-running monotonic counter register, no 1PPS epoch register, no capture buffer; single wait capped at 16 bits (`65,535` cycles = `1.31 ms` @ 50 MHz). | `NOT_APPLICABLE` / `MODEL_SIMULATION` | `E0070`, `E0073` |
| `W19` | **FITS Header Parsing & Offline Analytics** | `UNSUPPORTED_BY_V1_ISA` | Structured file parsing and floating-point statistical regression belong in offline host software (`G8` Track 1), outside a 128-word zero-ALU GPIO engine. | `NOT_APPLICABLE` / `OFFLINE_SYNTHETIC_FIXTURE` | `E0070`, `E0083` |
| `W20` | **Dynamic-`TX0` SPI Target Abort Without `council 2'b11`** | `UNSUPPORTED_BY_V1_ISA` | Formally proved obstructed on frozen `v1.0.0` by `E0073` Theorem T3a/T3b (*Abort-Coupling Obstruction*: `WAIT_PIN(on_timeout=label)` clears `loop_active` and `shift_active`). Experimental `council 2'b11` RTL (`E0075`, `+5.28%` PnR area, `63.82 MHz`) is excluded from `v1.0.0`. | `FAIL` / `MODEL_SIMULATION` | `E0056`, `E0072`, `E0073`, `E0075` |
| `W21` | **Direct Physical DS18B20 Parasite-Power & Calibrated Analog Bus Interop** | `INCONCLUSIVE` | `E0062` used an RP2350 digital peer and `E0066` used a Pico alone; `E0065`/`E0067` documented uncharacterized SPI branch bias and probe loading. Direct physical sensor/analog oscilloscope traces remain open. | `NOT_EVALUATED` / `FPGA_SURROGATE` | `E0061`, `E0062`, `E0065`–`E0067` |

## 3. R4 Execution Status & Provenance Tier Matrix

Every project claim keeps **execution status** (`PASS`, `FAIL`, `BLOCKED`, `NOT_EVALUATED`, `NOT_APPLICABLE`) strictly separated from **provenance tier**:

| Claim ID | Domain | Execution Status | Provenance Tier | Evidence / Tracking Artifact | Explicit Boundary |
|---|---|---|---|---|---|
| `C01` | Digital RTL & functional gate-level netlist parity (12 families + 2 event fixtures) | `PASS` | `MODEL_SIMULATION` | `E0045`–`E0048`, `E0050`, `E0056`, `E0058`, `E0068`, `E0070`, `E0071`, `E0082` | Zero-delay functional simulation at 50 MHz flow target |
| `C02` | Formal ISA k-induction theorems (`T1`–`T3`) & 30,053-edge differential fuzzer | `PASS` | `MODEL_SIMULATION` | `E0073` | Behavioral RTL/netlist equivalence only |
| `C03` | Z3 SMT temporal compilation theorems (`WS2812B >= 5 MHz`, `Manchester H_min = 5`, `10BASE-T UNSAT < 100 MHz`) | `PASS` | `MODEL_SIMULATION` | `E0076` | Ideal cycle-count feasibility proofs |
| `C04` | Formal RTL↔routed-netlist EQY (`532/532`, `516/516`, `532/532` + mutant caught) | `PASS` | `POST_ROUTE_SIGNOFF` | `E0077` | Blackboxes foundry SRAM macro interface |
| `C05` | IHP 130 nm CMOS5L post-route STA (`69.42/89.98/98.94 MHz`), SPICE/LVS (`265,850` MOSFETs), PDN/IR/EM, CTS/OCV/SI/Antenna, CMP, 327-rule KLayout DRC (`0` errors), crit-path SDF | `PASS` | `POST_ROUTE_SIGNOFF` | `E0045`, `E0047`, `E0074`, `E0078`–`E0081` | Foundry PDK static/extracted signoff models only |
| `C06` | Routed CMOS5L ISA Pareto ablations (`od128-min` 7-op, `council 2'b11`) | `PASS` | `POST_ROUTE_SIGNOFF` | `E0072`, `E0075` | Experimental comparative chips; excluded from `v1.0.0` |
| `C07` | Live iCE40UP5K FabricFox FPGA surrogate runs at 12.5 MHz | `PASS` | `FPGA_SURROGATE` | `E0051`–`E0054`, `E0057`, `E0059`–`E0064` | FPGA surrogate digital pin captures; not 130 nm silicon |
| `C08` | One-command judge verifier & Studio/Atlas parity (`E0083`) | `PASS` | `OFFLINE_SYNTHETIC_FIXTURE` | `E0083` | Host software and evidence-integrity verification only |
| `C09` | Pinned upstream references (`S9`–`S13`, `C1`–`C3`) | `NOT_APPLICABLE` | `UPSTREAM_OTHER_TECH` | `docs/research/source-lock.json` | Context pins only; reproduces no upstream hardware claim |
| `C10` | **Fabricated 130 nm IHP SG13CMOS5L silicon** | **`NOT_EVALUATED`** | `FABRICATED_SILICON` | *(none)* | No silicon fabricated or measured |
| `C11` | **Flight / space-environment qualification** | **`NOT_EVALUATED`** | `FABRICATED_SILICON` | *(none)* | No flight qualification performed |
| `C12` | **Radiation tolerance (TID / SEE / latch-up)** | **`NOT_EVALUATED`** | `FABRICATED_SILICON` | *(none)* | No radiation characterization performed |
| `C13` | **Field / observatory timing accuracy** | **`NOT_EVALUATED`** | `FABRICATED_SILICON` | *(none)* | No live-instrument or field measurements performed |
| `C14` | **Owner teach-back & fluency milestone (`G6`)** | **`NOT_EVALUATED`** | `OFFLINE_SYNTHETIC_FIXTURE` | `docs/learning/progress.json` | Explicitly `PENDING` / `NOT_DEMONSTRATED` |

## 4. Immutability Verification & Reproduction

Run the standalone audit and its positive + negative control suite from the repository root:

```powershell
.venv\Scripts\python.exe tools\audit_v1_inventory.py --write-evidence
.venv\Scripts\python.exe -m pytest -q test\test_v1_inventory.py
```

`tools/audit_v1_inventory.py` enforces:
1. Exact git tag and commit identities for `v0.1.0`, `v0.1.1`, and `v1.0.0`.
2. All `20/20` locked physical production inputs via `tools/production_sram.py` (`PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM`).
3. Cryptographic SHA-256 verification of all `42` pinned evidence manifests across `E0045`–`E0083` (including full parity with `E0083`'s 16 headline records) plus `6` pinned release/governance files.
4. Live re-assembly/re-compilation of every `.asm` and `event-program-v1` `.json` workload through `tools/assembler.py` and `tools/event_program.py`, confirming `word_count <= 128`, `rtl_delta_lines == 0`, and exact `binary_sha256` match.
5. Fail-closed R1/R4 invariants rejecting over-capacity (`> 128` words) or unbacked `REPRESENTABLE_ON_V1` claims, rejecting any promotion of `FABRICATED_SILICON` out of `NOT_EVALUATED`, and rejecting any tampered manifest SHA-256 digest.
