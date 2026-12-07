# Comparative Programmable-I/O Study: `od128-sram-v1`, Raspberry Pi PIO, NXP FlexIO, and Sail-Style Executable ISA Decoupling

- **Goal:** `G9` (Wave 1C — Programmability Research Programme v0.2, [D86](../decisions/0086-adopt-programmability-research-programme-v0.2.md), [G9 spec](../specs/g9-comparative-programmable-io.md))
- **Date:** 2026-12-07
- **Frozen Hardware Baseline:** `od128-sram-v1`, runtime interface `0x22`, silicon commit `45c55f7cd95db2a883b0ffb5e864decd62d53601` (`v1.0.0`, 20/20 locked IHP 130 nm SG13CMOS5L physical inputs intact)
- **Pinned Comparative Sources:** [`comparative-source-lock.json`](comparative-source-lock.json) (cross-referencing `S9` in [`source-lock.json`](source-lock.json))
- **Executable Reference Spec & Conformance Audit:** [`docs/specs/od128-isa-reference-v1.json`](../specs/od128-isa-reference-v1.json) · [`tools/check_isa_spec_conformance.py`](../../tools/check_isa_spec_conformance.py) · [`evidence/E0086-comparative-programmable-io/`](../../evidence/E0086-comparative-programmable-io/README.md)

## Provenance Hygiene & Claim Boundaries

Following [`docs/research/evaluation-contract.md`](evaluation-contract.md), every number and claim in this study is explicitly tagged with its provenance and status:

- **`MEASURED`**: Produced inside this repository by a retained command, tool identity, and cryptographically hashed artifact (`E0045`–`E0083`, `E0086`).
- **`DERIVED`**: Calculated directly from `MEASURED` inputs using an explicit formula.
- **`UPSTREAM_OTHER_TECH`**: Reported by a pinned external datasheet, application note, or upstream repository under different silicon processes, SoC environments, or test conditions (`CMP-PIO-1`, `CMP-FLEXIO-1`, `CMP-SAIL-1`, `CMP-SHOC-1`, `CMP-SEXTA-1`, `CMP-CASPER-1`). Context only — never imported as a `CHIP_COMPLETE` IHP CMOS5L area, power, or timing comparison.
- **`NOT_EVALUATED`**: No qualifying measurement exists in this repository (e.g., fabricated 130 nm IHP silicon for `od128-sram-v1`, multi-SM or CPU-assisted RP2040 PIO SPI-target firmware, and any NXP FlexIO simulation or silicon synthesis under `CHIP_COMPLETE`).

No blanket architectural superiority claim is made here. `od128-sram-v1`, Raspberry Pi PIO, and NXP FlexIO solve different system-level design points: `od128-sram-v1` is a standalone, single-engine Tiny Tapeout 8×4 macro with zero embedded CPU, whereas PIO and FlexIO are rich SoC peripherals embedded alongside ARM cores, DMA engines, and kilobytes of system RAM.

---

## Axis 1 — Capabilities & Resource Boundaries

### Architectural Resource Comparison

| Dimension | `od128-sram-v1` (`v1.0.0`, `0x22`) | Raspberry Pi PIO (RP2040) | NXP FlexIO (S32K / Kinetis) |
|---|---|---|---|
| **Provenance** | **`MEASURED`** (`src/`, `E0045`, `E0074`, `E0083`) | **`UPSTREAM_OTHER_TECH`** (`S9`, `CMP-PIO-1`) | **`UPSTREAM_OTHER_TECH`** (`CMP-FLEXIO-1`, `AN12174`) |
| **Execution paradigm** | Single-engine deterministic temporal sequencer (instruction fetch) | Instruction-fetch programmable I/O state machines (`JMP/WAIT/IN/OUT/PUSH/PULL/MOV/IRQ/SET`) | Register-configured hardware shifters + timers + programmable trigger crossbar (no instruction fetch) |
| **Concurrency** | **1 engine** (1 PC, 1 active loop, 1 active shift context) | **2 PIO blocks × 4 SMs = 8 concurrent SMs** with inter-SM `IRQ` flags | **Multiple independent shifter/timer channels** (typically 4–8 shifters & 4–8 timers per FlexIO block) |
| **Program storage** | **128 logical × 32-bit words** (4,096 bits) in 1× `RM_IHPSG13_1P_256x32_c2_bm_bist` macro (8,192 physical bits) | **32 × 16-bit shared words** (512 bits) per PIO block (shared across 4 SMs) | None (behavior encoded in memory-mapped `SHIFTCTL`/`SHIFTCFG`/`TIMCTL`/`TIMCFG`/`TIMCMP` registers) |
| **Instruction / control richness** | **9 instructions**: `SET`, `WAIT`, `HALT`, `WAIT_PIN`, `LOOP`, `SHIFT_STEP`, `SHIFT_BURST`, `DRIVE`, `SAMPLE`; no ALU, no stack, no interrupts | **9 major opcodes** + 5-bit delay/side-set per instruction, `X`/`Y` 32-bit scratch registers, `autopush`/`autopull`, conditional `JMP` | 32-bit shifters (TX, RX, data-match), dual 8-bit baud/bit timers, 16-bit timers, parallel 1/4/8/16-bit pin modes |
| **Data buffers & FIFOs** | **2 TX bytes (`TX0`, `TX1`) + 1 RX byte (`rx_result`, `rx_valid`)**; no hardware FIFO | **4 × 32-bit TX FIFO + 4 × 32-bit RX FIFO per SM** (joinable into 8 × 32-bit single-direction FIFO) | **Double-buffered 32-bit `SHIFTBUF` registers** per shifter (TX/RX overlap without underrun) |
| **DMA & host coupling** | **Standalone**: zero embedded CPU, zero DMA; public-pin banked loader (`ui_in[7]=1`) resets engine on entry; non-intrusive runtime readback on `uo_out` (`0x60\|addr`) | **SoC-coupled**: AHB/APB MMIO control + hardware `DREQ` pacing into RP2040 DMA channels and Cortex-M0+ CPU interrupts | **SoC-coupled**: peripheral bus MMIO + `SHIFTSTAT` hardware DMA requests and interrupts into host MCU eDMA/CPU |
| **Timing & clock generation** | Integer core cycles (`16-bit` counts in `WAIT`, `WAIT_PIN`, `SHIFT_BURST`, `SAMPLE`); 50 MHz target (20 ns tick); no fractional divider | Independent **16-bit integer + 8-bit fractional clock divider** per SM + per-instruction delay field | Dedicated **16-bit / dual 8-bit hardware baud & bit-count timers** with external/internal trigger, reset, and stop rules |
| **Input synchronizer** | Always-on **2-stage flip-flop synchronizer** (`m1_input_sync.v`) on all 8 `uio_in` pins; cannot be bypassed; keeps clocking during `ena=0` | **2-stage flip-flop synchronizer** per GPIO with per-pin **`INPUT_SYNC_BYPASS`** register for synchronous interfaces | SoC pad/peripheral synchronization governed by MCU FlexIO clock domain (device-specific reference manual) |
| **Pin ownership & open-drain** | **8 bidirectional `uio[7:0]` pins** with atomic masked `(value, oe)` updates (`SET`) and per-step `push_pull`/`open_drain` (`SHIFT_STEP`, `DRIVE`) | Up to 30 GPIOs mapped via configurable `OUT`/`SET`/`IN`/`SIDESET` pin bases + `PINDIRS` control | Dynamic per-pin input, output, open-drain, and bidirectional routing across FlexIO pins |
| **Failure semantics** | Explicit **fail-closed `FAULTED` state** on invalid fetch, reserved encoding, illegal shift sequencing, or `WAIT_PIN` timeout (`on_timeout=fault`) | No architectural `FAULT` state; PC wraps modulo `wrap_top`/`wrap_bottom`; FIFO stall/underflow flags reported via `FDEBUG` | Shifter error flags (`SHIFTERR` over/underrun) reported to host CPU/interrupts; no instruction fault state |
| **Silicon / area / timing status** | **`MEASURED` (post-route 130 nm SG13CMOS5L, `E0074`):** `61,294.1 µm²` stdcell + `49,488.5 µm²` SRAM = `110,782.6 µm²` active (`1,225,260 µm²` 8×4 die), `353` FFs, `4,680` active cells, Slow/Typ/Fast OpenSTA `69.42 / 89.98 / 98.94 MHz`, Typ `1.652 mW` @ 50 MHz. **Fabricated silicon: `NOT_EVALUATED`** | **`UPSTREAM_OTHER_TECH`** (commercial 40 nm TSMC RP2040 SoC, shipping silicon; `CHIP_COMPLETE` on IHP 130 nm: `NOT_EVALUATED`) | **`UPSTREAM_OTHER_TECH`** (commercial NXP S32K/Kinetis MCU SoCs, shipping silicon; `CHIP_COMPLETE` on IHP 130 nm: `NOT_EVALUATED`) |

### Where Raspberry Pi PIO and NXP FlexIO Explicitly Outperform `od128-sram-v1`

An honest architectural comparison must credit every capability where PIO and FlexIO clearly surpass frozen `od128-sram-v1`:

1. **Streaming throughput via hardware FIFOs and DMA:** PIO provides 4×32-bit (or joined 8×32-bit) TX/RX FIFOs per state machine wired directly to system DMA, and FlexIO provides double-buffered 32-bit `SHIFTBUF` registers triggering hardware DMA requests (`AN12174`). By contrast, `od128-sram-v1` has only **2 TX bytes (`TX0`/`TX1`) and 1 RX byte (`rx_result`)** with no FIFO and no DMA. Any multi-byte continuous stream on `od128-sram-v1` is either bounded by `TX0`/`TX1` (e.g., 2-slot alternating DMX512/I²S/UART frames) or requires exiting execution to reload registers — which asserts `engine_rst_n = 0` (`src/project.v:57`).
2. **True multi-channel concurrency:** RP2040 PIO executes up to 8 independent state machines concurrently across 2 blocks (with hardware `IRQ` synchronization between them), and FlexIO runs independent TX/RX shifters and timers simultaneously (e.g., full-duplex asynchronous UART RX + TX at the same time). `od128-sram-v1` has **one single-threaded execution engine**; it cannot simultaneously run an asynchronous receiver and an independent transmitter without time-division interleaving inside one 128-word schedule.
3. **Fractional clock scaling & cycle efficiency:** PIO's 16.8 fractional clock divider per state machine and per-instruction side-set/delay bits let tiny 4–12 instruction programs hit arbitrary baud rates cleanly. FlexIO's dual 8-bit baud/bit-length timers decouple baud generation from bit framing completely. `od128-sram-v1` spends explicit `WAIT` / `SHIFT_BURST` / `SAMPLE` integer cycle counts at the raw 50 MHz system clock, and has no hardware fractional divider.
4. **Input synchronizer flexibility & parallel wide buses:** PIO lets synchronous protocols bypass the 2-FF input synchronizer via `INPUT_SYNC_BYPASS`, reducing round-trip latency by 2 clocks; FlexIO supports 4-, 8-, and 16-bit parallel shifting across pin groups. `od128-sram-v1` enforces an unconditional 2-clock synchronizer on all 8 pins and shifts 1 serial bit per step.
5. **Shipping physical silicon:** Both RP2040 PIO and NXP FlexIO are mass-produced commercial silicon peripherals with measured electrical pad characteristics; `od128-sram-v1` has post-route 130 nm signoff and iCE40UP5K FPGA surrogates, while fabricated IHP 130 nm silicon remains `NOT_EVALUATED`.

### Where `od128-sram-v1`'s Narrow Substrate Trade-Offs Are Intentional

Within the competition research question (*"smallest standalone computational substrate under hard temporal constraints"*), `od128-sram-v1` makes deliberate counter-trades:

- **Zero host CPU required at runtime:** Once loaded over public pins, `od128-sram-v1` executes standalone across 12 distinct protocol/waveform families (`E0045`–`E0082`) in **817 lines of synthesizable Verilog** (`353` flip-flops, `61,294.1 µm²` stdcells + 1 SRAM macro).
- **4× deeper single-engine instruction memory than one RP2040 PIO block:** `128 × 32-bit` logical words (`4,096` bits) allow multi-phase protocol machines (e.g., 126-word SPI abort+watchdog target in `E0056`, 92-word Manchester TX / 65-word CDR RX in `E0071`, 85-word 1-Wire master in `E0061`, 60-word JTAG TAP in `E0068`) that would overflow a single 32-instruction PIO block without host CPU intervention.
- **Native bounded timeouts and fail-closed safety:** `WAIT_PIN` integrates a 16-bit cycle watchdog directly into the wait instruction (absent from RP2040 PIO's unbounded `WAIT` opcode), and every reserved/malformed instruction or out-of-range fetch transitions deterministically into sticky `FAULTED` rather than silently wrapping or executing undefined bits.

---

## Axis 2 — Specification Clarity & Sail-Style Decoupling

### Prose/Header Specifications vs. Executable Reference Models

In both Raspberry Pi PIO (`S9`) and NXP FlexIO (`CMP-FLEXIO-1`), the architectural specification is distributed across human-readable PDF prose (RP2040 Datasheet Chapter 3; NXP `AN12174` + MCU Reference Manuals) and implementation-coupled C headers/SDK macros (`hardware/pio_instructions.h`, NXP S32K FlexIO drivers). When an independent simulator or emulator (such as `wokwi/rp2040js` pinned in `E0055`) is written from prose + headers, subtle edge-case divergences (delay interaction on stalled instructions, synchronizer pipeline depth, side-set priority) must be reconciled manually against silicon or prose errata.

**RISC-V Sail (`CMP-SAIL-1`, `riscv/sail-riscv` release `0.17`, commit `158417ba...`)** established the gold-standard alternative for instruction-set design: author a **single, declarative, machine-readable architectural specification** that sits *above* and *decoupled from* RTL, assemblers, and simulators, and use it as the authoritative oracle for conformance testing.

### Adapting the Sail Principle to `od128-sram-v1`

G9 introduces [`docs/specs/od128-isa-reference-v1.json`](../specs/od128-isa-reference-v1.json) (`schema: "od128-isa-reference-v1"`) as a **Sail-inspired declarative ISA reference contract** for frozen interface `0x22`, coupled to [`tools/check_isa_spec_conformance.py`](../../tools/check_isa_spec_conformance.py):

1. **Exact 32-bit bitfield partitions:** Every one of the 9 production instructions (`SET`, `WAIT`, `HALT`, `WAIT_PIN`, `LOOP`, `SHIFT_STEP`, `SHIFT_BURST`, `DRIVE`, `SAMPLE`) declares an exhaustive, non-overlapping `[msb:lsb]` partition of bits `31..0`, including fixed opcode bits, discriminator fields, operand ranges, enum maps, and `reserved_zero` masks.
2. **Concrete catch during G9 auditing:** Earlier prose drafts casually referred to the phased shift pair as `SHIFT_IN` / `SHIFT_OUT`. Direct verification against `tools/assembler.py` and `src/m1_engine.v` confirmed that frozen `0x22` silicon actually implements **`DRIVE`** (`phase_op=2'b01`, bits `[20:19]=01`, carrying auxiliary `mask`/`value` bits `[18:3]`) and **`SAMPLE`** (`phase_op=2'b10`, bits `[20:19]=10`, carrying 16-bit `delay` `[18:3]`). Pinning the machine-readable schema directly to RTL and assembler eliminates prose drift.
3. **Cross-implementation R3 conformance (`E0086`):** `tools/check_isa_spec_conformance.py` independently packs every encoding test vector *solely from the JSON bitfield schema* and asserts exact 32-bit word equality against `tools/assembler.py`, then executes all canonical conformance vectors (covering all 9 instructions, `WAIT 0/1/N`, `LOOP 0/1/2`, `WAIT_PIN` hit/final-edge-wins/fault/skip/abort-T3, `SHIFT_STEP`/`SHIFT_BURST`/`DRIVE`/`SAMPLE`, reset/enable priority, and illegal/reserved opcodes) on **both** `tools/od128_sim.py` (Python) and `web/src/studio/od128_engine.mjs` (Node.js ESM), asserting **zero cycle-by-cycle disagreements** across `(pc, state, uio_out, uio_oe, uo_out, rx_result, rx_valid)`.
4. **Falsifiability (mandatory negative controls in `test/test_isa_spec_conformance.py`):**
   - Mutating any bitfield `[msb:lsb]` offset in an in-memory copy of `od128-isa-reference-v1.json` immediately triggers a checker failure.
   - Injecting illegal/reserved 32-bit words (including `WAIT_PIN[25:24]=2'b11` and serial `phase_op=2'b11`) proves both Python and JS engines fail closed into `FAULTED`.

**Methodology claim boundary:** `od128-isa-reference-v1.json` is *Sail-inspired* (declarative JSON + stdlib Python/Node conformance verifier), **not** a Sail-compiler `.sail` source model and does **not** emit Isabelle, Rocq/Coq, or Lean proofs. Formal RTL-level proofs live separately in `E0073` (SymbiYosys k-induction) and `E0077` (Yosys EQY).

---

## Axis 3 — Evidence & Reproducibility Chain

Commercial programmable-I/O peripherals (RP2040 PIO, NXP FlexIO) provide strong real-world silicon assurance via vendor qualification and broad field deployment, but their internal RTL, synthesis scripts, formal proofs, and signoff reports are proprietary (`UPSTREAM_OTHER_TECH`). By contrast, `od128-sram-v1` exposes an end-to-end, cryptographically chained, publicly replayable open-source evidence ladder — with its remaining physical gap explicitly declared:

| Evidence Rung | `od128-sram-v1` (`v1.0.0`, `MEASURED`) | Raspberry Pi PIO / NXP FlexIO (`UPSTREAM_OTHER_TECH`) |
|---|---|---|
| **Source & input locks** | `tools/production-profile.json` locks all **20 physical inputs** by SHA-256 (`tools/production_sram.py`); `source-lock.json` + `comparative-source-lock.json` pin external references | Vendor datasheets/PDFs and public SDK headers (`S9`, `AN12174`); internal RTL/PDK closed |
| **Executable ISA conformance** | `E0086`: `od128-isa-reference-v1.json` checked verbatim against `tools/assembler.py`, `tools/od128_sim.py`, and `web/src/studio/od128_engine.mjs` + mutant negative controls | `pioasm` + SDK headers + third-party emulators (e.g., `wokwi/rp2040js`); no official Sail-style ISA conformance suite |
| **Differential sim & formal proofs** | `E0073`: **30,053** RTL edges (Icarus & Verilator, 0 mismatches) + **9,087** submitted-netlist edges (0 mismatches); SymbiYosys k-induction proofs for Theorems **T1, T2, T3** + mutant falsification | Proprietary vendor verification (not publicly inspectable) |
| **RTL ↔ post-route formal equivalence** | `E0077`: Yosys EQY proves **532/532** cells on submitted `v0.1.0`, **516/516** on `od128-min`, **532/532** on `council 2'b11` (`0` unproven); single-gate mutant `_3780_` (`inv_1→buf_1`) caught (`388` unproven) | Proprietary vendor equivalence checking |
| **Post-route 130 nm CMOS5L signoff** | `E0074`–`E0081`: 3-corner OpenSTA (`69.42 / 89.98 / 98.94 MHz`), routed Pareto closure (`E0075`), Magic SPICE/LVS (`265,850` MOSFETs, `0` LVS), `PDNSim` (`1.499 mV` surge, `+24.7%` bridge-ablation), CTS/OCV cliffs (`±13.08%` hold / `±42.24%` setup), **0/327** KLayout DRC rules, pure clock-launched SDF critical path | Proprietary vendor tape-out signoff on commercial nodes |
| **Clean replay & audit** | `E0083`: single-command `python tools/verify_v1_release.py` re-audits 20 physical inputs, 16 evidence manifests, Studio parity, and unit suites | SDK examples reproducible on commercial dev boards |
| **Fabricated silicon** | **`NOT_EVALUATED`** (iCE40UP5K FPGA surrogates + post-route signoff models only) | **Shipping commercial silicon** (advantage: PIO & FlexIO) |

---

## Axis 4 — Adaptation Cost on Matched Benign Workloads

### 1. Matched Externally-Timed SPI Target (`E0055` & `E0056`, `MEASURED`)

The strongest directly matched comparative experiment in this repository is [`evidence/E0055-spi-target-comparison/`](../../evidence/E0055-spi-target-comparison/README.md) (followed by [`E0056`](../../evidence/E0056-spi-target-watchdog/README.md)), where an identical, independent externally-timed SPI Mode-0 requester (`experiments/spi_target/requester.py`, 50 MHz core clock, 736 digital schedules) drove three zero-host-service implementations across the exact same six logical pins (`SCK`, `MOSI`, `CS`, `MISO`, plus two terminal markers):

1. **Original `od128-sram-v1` VM (`59` words = `236 B`, `498` cold-load clocks):** Timed single-pin `WAIT_PIN` waits with 2 µs watchdog.
2. **Revised `od128-sram-v1` VM (`120` words = `480 B`, `1,000` cold-load clocks):** Cooperative polling loop checking both `CS` and `SCK` with literal reply encoding.
3. **One-SM RP2040 PIO (`target.pio`, `32 × 16-bit` = `64 B`, `123` MMIO cold-setup accesses, 100% of one PIO block's 32-word bank):** Official `pioasm` + pinned `wokwi/rp2040js` (`cab5fae8...`) with matched 50 MHz synchronizer convention.
4. **Follow-up `E0056` Counted-Loop `od128-sram-v1` VM (`126` words = `504 B`, `1,050` cold-load clocks):** Combined cooperative `CS`/`SCK` polling inside a 32-iteration hardware `LOOP` watchdog.

| Matched Digital Requirement (`E0055` / `E0056`, `MEASURED`) | Original VM (`59w`) | Revised VM (`120w`) | One-SM PIO (`32w`, `E0055`) | `E0056` VM (`126w`) |
|---|---:|---:|---:|---:|
| Complete ordinary replies (incl. uneven periods) | `28/28` | `28/28` | `28/28` | `28/28` |
| Minimum setup / hold in ordinary replies | `131 / 311 ns` | `151 / 311 ns` | `91 / 391 ns` | `111 / 311 ns` |
| Normal MISO release after final SCK fall | `61–79 ns` | `81–99 ns` | `141–159 ns` | `61–79 ns` |
| Invalid opcodes kept quiet & returned error | `254/254` | `254/254` | `254/254` | `254/254` |
| Invalid opcodes reported by first-mismatch deadline | `254/254` | `254/254` | **`2/254`** | `254/254` |
| Held-clock aborts released by 160 ns deadline | `0/32` (`1,563–1,613 ns`) | `32/32` (`63–93 ns`) | **`0/32`** (no release in 2.6 µs) | `32/32` (`63–93 ns`) |
| Aborts + quiet reselection + valid fresh reply | `0/384` | `384/384` (`61–99 ns`) | **`0/384`** (`192` fresh bytes, all violated release/ownership) | `384/384` (`61–99 ns`) |
| Paused response clock (CS low), 2 µs timeout | `32/32` | **`0/32`** | **`0/32`** | `32/32` (`1,383–1,493 ns`) |
| Stuck CS after complete reply, 2 µs timeout | `2/2` | `2/2` | **`0/2`** | `2/2` |
| Resident program size / bank occupancy | `59/128w` (`46.1%`) | `120/128w` (`93.8%`) | `32/32w` (`100.0%` of 1 PIO block) | `126/128w` (`98.4%`) |

#### What `E0055` + `E0056` + `E0075` Actually Teach About Adaptation Cost

1. **Zero-host-service abort + watchdog exposes ISA bottlenecks on *both* architectures:**
   - **One-SM RP2040 PIO** had a compact 64-byte image and 123-access MMIO setup, and passed all `28/28` ordinary transfers cleanly. However, because RP2040 PIO's `WAIT` instruction blocks unconditionally without a cycle timeout and the single 32-word bank was already 100% full, it failed held-clock aborts (`0/32`), abort-and-reselect (`0/384`), paused-clock watchdogs (`0/32`), stuck-select timeouts (`0/2`), and early prefix rejection (`2/254`).
   - **`od128-sram-v1`** closed all 736 original schedules (and 1,952 additional stress schedules in `E0056`) with zero RTL edits — **but paid a steep adaptation cost in firmware complexity**: `126/128` words (`98.4%` capacity) with hard-coded literal reply bits instead of dynamic `TX0`/`TX1`, forced directly by **Theorem T3 (the Abort-Coupling Obstruction, proved in `E0073`)**, which clears active shift/phase state whenever `WAIT_PIN(on_timeout=label)` fires.
   - **Quantified architectural trade-off (`E0075`):** Relaxing T3 via the non-production experimental `council 2'b11` variant (`WAIT_PIN[25:24]=2'b11`) shrank a full-duplex dynamic-`TX0` SPI target from `126` literal words to `88` dynamic words (`−30.2%` instruction footprint), yet caused a **routed PnR sign-inversion** (`+5.28%` routed stdcell area, `+13.32%` wirelength, Slow `Fmax` `69.42 → 63.82 MHz`).
2. **Strict anti-superiority guard (`NOT_EVALUATED` alternatives):** `E0055` deliberately restricted PIO to **one state machine with zero host CPU/IRQ assistance**. On an actual RP2040 SoC, dedicating a second PIO SM to watch `CS` and assert an `IRQ` or DMA/CPU reset, or using NXP FlexIO's hardware timer-disable-on-CS-rise (`AN12174`), could solve CS abort + timeout differently. Neither multi-SM PIO nor NXP FlexIO has been executed against the `E0055` requester; both remain **`NOT_EVALUATED`**, so `E0055` must NOT be cited as proof that `od128-sram-v1` is generally superior to PIO or FlexIO.

### 2. Bounded Trigger / Waveform Replay (`E0048`) & Scientific Timing Context (`SHOC`, `SEXTA`, `CASPER`)

- **Low adaptation cost on bounded deterministic stimulus (`E0048`, `MEASURED`):** Implementing G5's triggered 3-line irregular fault-injection / arbitrary waveform replay (exact 2-clock shift on a selected edge with downstream compensation) required only **`20/128` words (`80` bytes)**, **0 RTL lines**, and passed all 21 public cases across both RTL simulators and the submitted gate netlist. Because the workload is bounded, single-shot, and integer-cycle timed, `od128-sram-v1` adapts with minimal friction.
- **High adaptation cost / hard structural boundary on continuous scientific instrumentation (`CMP-SHOC-1`, `CMP-SEXTA-1`, `CMP-CASPER-1`):**
  - High-speed optical astronomy cameras (**SAAO SHOC**, Coppejans et al. 2013 [`CMP-SHOC-1`]) and optical timestamping arrays (**SEXTA**, Barry et al. 2015 [`CMP-SEXTA-1`], 500-LED GPS 1-PPS sequential sweeps) rely on continuous UTC-synchronized 1-PPS phase alignment, monotonic multi-second timestamp counters, and host frame-header ingestion.
  - Radio-astronomy FPGA pipelines (**CASPER**, Hickish et al. 2016 [`CMP-CASPER-1`]) rely on continuous high-rate streaming DSP and wide host-reconfigurable memory buses.
  - On frozen `od128-sram-v1`, a **bounded optical-witness trigger or pulse-train window** (e.g., triggering on a synchronized 1-PPS edge and emitting/verifying a deterministic finite pulse cadence within 128 words) is representable without RTL changes (explored in `G8` and `G10`). However, **continuous multi-second un-reloaded streaming, hardware monotonic timestamp registers, and multi-byte FIFO/DMA telemetry** lie strictly outside `v1.0.0`'s architectural boundary — precisely the classes of workloads where PIO's FIFOs/DMA/multi-SMs, FlexIO's double-buffered shifters/DMA, or an FPGA/SoC excel, and where `G10` will evaluate whether any `v2` architectural delta is justified.

---

## Summary Verdict for Downstream Goals (`G10`, `G11`)

1. **Capabilities (Axis 1):** `od128-sram-v1` occupies a distinct, tiny standalone single-engine niche (`128` words, `817` Verilog lines, `0` host CPU required), while RP2040 PIO and NXP FlexIO clearly outperform it in streaming FIFOs, DMA integration, multi-channel concurrency, fractional clock scaling, and shipping silicon maturity.
2. **Specification decoupling (Axis 2):** `docs/specs/od128-isa-reference-v1.json` + `tools/check_isa_spec_conformance.py` operationalize Sail-style behavioral decoupling for all 9 frozen `0x22` opcodes (`SET`, `WAIT`, `HALT`, `WAIT_PIN`, `LOOP`, `SHIFT_STEP`, `SHIFT_BURST`, `DRIVE`, `SAMPLE`) with zero cross-implementation drift (`E0086`).
3. **Evidence chain (Axis 3):** `od128-sram-v1` provides end-to-end open formal/PnR/replay provenance (`E0045`–`E0083`, `E0086`) while keeping fabricated silicon honestly `NOT_EVALUATED`.
4. **Adaptation cost (Axis 4):** `E0055`/`E0056` and `E0048` show that bounded single-shot stimulus/protocol tasks adapt cheaply (`18–92` words, `0` RTL changes), whereas dual-condition externally-clocked aborts + watchdogs approach the `128`-word ceiling (`126/128` words due to Theorem T3), and continuous scientific streaming/timestamping workloads motivate clean host adapters or carefully bounded R5 `v2` analysis in `G10`.
