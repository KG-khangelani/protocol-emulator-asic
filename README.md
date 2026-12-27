<!-- Modified from the Tiny Tapeout template README, 2026-09-22. -->
# Protocol Emulator ASIC

**What is the smallest computational substrate that can efficiently express useful digital communication protocols under hard temporal constraints?**

An open-source, reprogrammable protocol emulator ASIC for the [Jane Street Protocol Emulator ASIC Competition](https://blog.janestreet.com/protocol-emulator-asic-competition/) (**deadline: 18 January 2027**). The chip in `src/` is interface `0x24`: **two equal programmable channels that run two protocols at the same time**. Each has a timing engine, a program memory, a configurable serial unit and 64-byte queues. Programs make them a **USB device beside full-duplex 10 Mbit/s Ethernet**, a **CAN** node, a debug probe for **SWD** and **JTAG**, and more, and all earlier programs keep their exact timing in clock cycles. The earlier chip, interface `0x22`, ran 12 protocol families on one small timing engine. It is kept [below](#the-earlier-chip-interface-0x22) with its evidence.

## The chip: interface 0x24

**Start here (reviewers and judges):**

- **What it does:** [programs, results and limits](experiments/two_channel/README.md) · [the two channels, registers and new instructions](docs/specs/two-channel.md) · [the serial unit](docs/specs/frame-unit.md) · [Tiny Tapeout project page](docs/info.md)
- **Official build:** [run 52106984369](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/52106984369): layout, netlist runs and both Tiny Tapeout prechecks passed. The tests, proofs and planted faults of the same version passed in [run 52106960737](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/52106960737). The chip files have not changed since ([all builds of `main`](https://github.com/KG-khangelani/protocol-emulator-asic/actions/workflows/gds.yaml?query=branch%3Amain))
- **Release:** [2.0.0](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/2.0.0) holds the layout files of that build and the reports of both prechecks
- **Competition:** [each requirement and where it is met](docs/submission.md#requirement-check) · [how AI was used](docs/ai-use.md) · [current state](docs/state.md)

| | |
|---|---|
| Two channels | Each has 255 program words, one instruction per clock, a [serial unit](docs/specs/frame-unit.md) and a 64-byte queue in each direction. A host can load one while the other runs ([what is new](docs/specs/two-channel.md)) |
| Serial unit | NRZI, Manchester or CAN bit rules, clock recovery, bit stuffing, two CRCs, arbitration. The program decides what a frame means |
| Programs | [More than twenty](experiments/two_channel/README.md#programs): USB device, keyboard and host port, Ethernet, CAN, SWD, JTAG, UART, SPI and I²C as controller and target, PS/2, I²S, 1-Wire, quad SPI flash, displays, LEDs, infrared |
| Layout at 60 MHz | +0.837 ns setup, +0.064 ns hold, no electrical or layout violations ([results](experiments/two_channel/README.md#official-build)) |
| Verified | 514 tests, 15 proofs, 310 planted faults, a second simulator and the gate-level netlist. OpenCores designs, usb_hid_host, Arm's CMSIS-DAP and sigrok also judge CAN, the USB keyboard, SWD, JTAG and the serial programs |
| On FPGA | The one-channel version 0x23 [ran on two public boards](evidence/E0133-frame-board/README.md), 263 of 263 tests on each. An image with one of the two 0x24 channels is ready but [has run in simulation only](evidence/E0134-two-channel-board/README.md) |
| Not done | Silicon, real USB, Ethernet or CAN equipment, compliance testing |

```sh
python -m pip install PyYAML
python test/test_entry.py                       # chip files are complete and match their sources
python -m experiments.two_channel.both          # USB and Ethernet at once; needs Verilator
python test/test_two_channel_usb.py             # one of the 16 test files; "make test" runs all
```

`make test` runs all 16 test files and `make formal` runs the 15 proofs. They need Verilator, and
Yosys with SymbiYosys and Bitwuzla. [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) has all of them.

### Download less

A full checkout is about 1 GB, because `evidence/` holds original build archives (about 918 MB). The part you
need to read, test and program the chip is about 20 MB:

```sh
git clone --depth 1 --filter=blob:none --sparse https://github.com/KG-khangelani/protocol-emulator-asic
cd protocol-emulator-asic
git sparse-checkout set src test tools experiments reference programs docs formal librelane_plugin_two_channel .github evidence/E0042-sram-prefetch-screen/feasibility/verilog evidence/E0061-onewire-board-controls
```

The 0x22 copy and the judge audit below need the full checkout.

## Repository map

| Path | Contents |
|---|---|
| [`src/`](src/) | The 0x24 chip: Verilog (8 files, 1,678 lines without blank ones), `config.json` and `signoff.sdc`, written by [`official.py`](experiments/two_channel/flow/official.py). Unchanged from 0x22: the SRAM header `.vh` and `sram-preparation.json` (SRAM power geometry), both still used, and `sram_pdn.tcl`, which 0x24 does not use. The 0x22 chip (5 files, 817 lines) is in [`reference/0x22/`](reference/0x22/README.md) |
| [`programs/od128-sram-v1/`](programs/od128-sram-v1/) | For 0x22: versioned assembly sources and catalog for UART, 4-mode SPI, and I²C. The 0x24 programs are in `experiments/two_channel/`, and its USB device and Ethernet programs in `experiments/frame_unit/` (`usb.py`, `ethernet.py`) |
| [`tools/`](tools/) | `use_0x22.py`, which makes the 0x22 copy. For 0x22: text assembler (`assembler.py`), consistency and lock audits, workbench wrappers. New 0x24 programs use the assembler in [`chip.py`](experiments/two_channel/chip.py) |
| [`test/`](test/) & [`formal/`](formal/) | Tests of the 0x24 chip (`test_two_channel*.py`); for 0x22: cocotb RTL/gate-level testbenches, independent protocol oracles, SymbiYosys properties |
| [`docs/`](docs/) | Specs, [submission packet](docs/submission.md), [architecture](docs/architecture.md), [ISA](docs/isa.md), [decisions](docs/decisions/), [state](docs/state.md), [backlog](docs/backlog.md), [research ledger](docs/research-ledger.md) |
| [`experiments/`](experiments/) | Sources, programs, proofs and planted faults of the 0x24 chip ([`two_channel/`](experiments/two_channel/README.md)), the 0x23 version, whose USB device and Ethernet programs 0x24 also runs (`frame_unit/`), and earlier architecture comparisons, SRAM staging and FPGA harnesses |
| [`evidence/`](evidence/) | Curated experiment records (`E0001`–`E0135`, `UI0001`–`UI0002`) and retained CI archives |
| [`site/`](site/) & [`web/`](web/) | The [website](https://kg-khangelani.github.io/protocol-emulator-asic/): project overview (`site/`), and two tools that show the 0x22 chip, the Protocol Atlas (`web/`, `/atlas/`) and the Silicon Studio (`web/src/studio/` → `site/studio/`, `/studio/`) |
| [`.github/workflows/`](.github/workflows/) | Tests, proofs and planted faults of the chip (`checks.yaml`), its layout, prechecks and netlist runs (`gds.yaml`), checks of the 0x22 chip (`test.yaml` and others), docs, atlas, GitHub Pages (`pages.yaml`), releases |

## The earlier chip: interface 0x22

**This section describes the 0x22 chip (`od128-sram-v1`), not the entry.** It is one 817-line Verilog timing
engine that runs **12 distinct protocol and modulation families** purely through publicly loaded programs, with zero dedicated protocol controllers in RTL: UART, four-mode SPI host, externally clocked SPI target, Standard-mode I²C, 1-Wire, triggered fault-injection waveforms, WS2812B pulse-width NZR, IEEE 1149.1 JTAG TAP, PS/2 open-drain RX, self-clocking Manchester TX & per-bit CDR RX, Philips I²S stereo digital audio, and ANSI E1.11 DMX512-A stage lighting.

Its files are in [`reference/0x22`](reference/0x22/README.md). Its commands stop on this version of the
repository and work in the copy made by `python tools/use_0x22.py --out build/0x22`.

- **Explore it in the browser:** [Protocol Atlas](https://kg-khangelani.github.io/protocol-emulator-asic/atlas/) | [Silicon Studio](https://kg-khangelani.github.io/protocol-emulator-asic/studio/)
- **One-command audit of its release:** `python tools/verify_v1_release.py` ([E0083](evidence/E0083-v1-release-readiness-audit/README.md)), after the [setup commands](#run-the-judge-audit)
- **Guides:** [Architecture](docs/architecture.md) · [Instruction set (`od128-sram-v1`)](docs/isa.md) · [Programming guide](docs/programming.md) · [Protocol versatility pack (`WS2812B`/`JTAG`/`PS/2`)](docs/protocol-pack.md) · [Verification account](docs/verification.md)
- **Releases:** [v1.0.0](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v1.0.0) ([notes](docs/releases/v1.0.0.md)) | [v0.1.1](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v0.1.1), a **245 KB** starter | [v0.1.0](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v0.1.0), a **14.9 MB** bundle. All of them hold the 0x22 chip. The 0x24 chip is in [2.0.0](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/2.0.0)
- **Background:** [Tiny Tapeout CMOS5L shuttle-policy audit](docs/research/shuttle-policy-audit-2026-12-02.md) · [Owner defense walkthrough](docs/learning/od128-sram-defense.md) · [Research report v0.2](docs/reports/programmability-research-v0.2-report.md) · [Research programme](docs/programme/README.md) · [TeamCity job graph](docs/teamcity.md)

### Run the judge audit

This audit checks the 0x22 release, v1.0.0. The entry has its own checks [above](#the-chip-interface-0x24). You need a full checkout (about 1 GB), Python 3.10 or newer and Node.js 24 with npm. Docker is not needed. From the repository root, on Linux or macOS:

```sh
python3 tools/use_0x22.py --out build/0x22 && cd build/0x22   # the chip this audit checks
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-judge.txt   # pytest, PyYAML and the Z3 solver
npm --prefix web ci --ignore-scripts                        # locked website dependencies
npm --prefix web run build                                  # builds web/dist, which the Pages check reads
.venv/bin/python tools/verify_v1_release.py
```

On Windows, create the environment with `python -m venv .venv` and use `.venv\Scripts\python.exe` in place of `.venv/bin/python`. All 10 checks should print `PASS`, ending with `PASS_V1_RELEASE_READINESS_AUDIT`. If a prerequisite is absent, the audit fails, names it on a `MISSING:` line and gives the command that installs it.

Monitor firmware checks and downloads in the [TeamCity job graph and artifact guide](docs/teamcity.md).

Build your own input-dependent firmware with the [event program compiler and examples](experiments/event_program/README.md). The detector and redundant-feed fixtures exercise deadlines, pulse generation and recovery on the same chip.

### Physical baseline and subsequent verification evidence

| Property | Measured value | Source |
|---|---|---|
| 0x22 RTL | 817 lines across 5 Verilog files (`tt_um_khangelani_protocol_emulator`) | [`reference/0x22/src/`](reference/0x22/src/) |
| Program storage | 128 logical 32-bit words in one `RM_IHPSG13_1P_256x32_c2_bm_bist` IHP SRAM macro + 353 register bits | [`m1_program_store.v`](reference/0x22/src/m1_program_store.v), [E0045](evidence/E0045-g2-sram-qualification/README.md) |
| Physical footprint (IHP CMOS5L 8×4) | 61,294.1 µm² routed stdcells (4,679 cells) + 49,488.5 µm² SRAM = **110,782.6 µm²** (~9.17% of core) | [E0047](evidence/E0047-g4-submission-candidate/README.md) |
| Static timing & 3-corner OpenSTA (`6.28 MB` SPEF) | **+5.596 ns** slow setup / **+0.121 ns** fast hold @ 50 MHz; modeled `Fmax` **69.42 MHz** slow / **89.98 MHz** typ / **98.94 MHz** fast; typ 50 MHz power **1.652 mW** | [E0047](evidence/E0047-g4-submission-candidate/README.md), [E0074](evidence/E0074-postroute-silicon-characterization/README.md) |
| Formal equivalence & physical signoff (`E0077`–`E0081`) | **3/3 routed chips formally proven** (`Yosys` `532/532` + mutant caught); **265,850 MOSFETs** (`560.39 mm` gate width); **0 KLayout DRC** across 327 rules on 3/3 chips; **1.499 mV** (`0.139%`) 100%-surge IR sag (`+24.7%` if 75% of 144 SRAM bridges severed); OCV cliffs **±13.08% Hold** / **±42.24% Setup**; adversarial `_7498_/D` SDF `12.20 ns` slow | [E0077](evidence/E0077-formal-rtl-to-routed-eqy/README.md)–[E0081](evidence/E0081-cmp-density-critpath-sdf-drc/README.md) |
| Routed 130 nm Pareto ablations & Z3 SMT compiler | Full-flow routed `od128-min` (7-op: `−5.75%` stdcells, `−12.22%` wire, `71.73 MHz` slow `Fmax`) & `council 2'b11` (`+5.28%` PnR sign-inversion); Z3 proofs of `5.00 MHz` WS2812B min clock & a 100 MHz minimum for 10 Mbit/s Manchester with the modeled one-pin program (other program forms not covered) | [E0075](evidence/E0075-routed-cmos5l-pareto/README.md), [E0076](evidence/E0076-z3-temporal-compiler/README.md) |
| Physical closure & reproduction | Two clean official GDS runs with **identical layout geometry** (995,697 records; only timestamps differ), 10/10 prechecks (0 KLayout CMOS5L DRC violations), 18/18 public gate-level netlist groups | [E0047](evidence/E0047-g4-submission-candidate/README.md), [Shuttle audit](docs/research/shuttle-policy-audit-2026-12-02.md) |
| Physical FPGA surrogates | UART (shared & independent oscillators), 126-word SPI target recovery, I²C controller + target clock stretch, and 1-Wire 17-slot exchanges exercised on public Welland FabricFox iCE40UP5K + RP2350 boards (12.5 MHz) | [E0052](evidence/E0052-remote-uart/README.md)–[E0066](evidence/E0066-pico-sensor-reference/README.md) |

### Architecture at a glance

```mermaid
flowchart LR
    Host["External host (ui_in / uio)"] --> Decode["Public interface decoder (0x22)"]
    Decode --> Store["Program store: 128x32 in 256x32 SRAM + word_zero shadow"]
    Decode --> Data["TX0, TX1, RX result + raw-valid"]
    Store -->|"instruction + valid"| Engine["Temporal engine (m1_engine.v)"]
    Engine -->|"combinational prefetch_pc"| Store
    Data --> Engine
    Engine -->|"completed RX byte"| Data
    Engine --> Pins["8 shared pins (uio_out / uio_oe)"]
    Pins --> Sync["2-FF input synchronizer"]
    Sync --> Engine
    Engine --> Status["Status & runtime readback (uo_out)"]
    Data --> Status
```

- **Zero protocol-specific RTL:** The engine executes 32-bit instructions for masked GPIO updates (`SET`), counted delays (`WAIT`), bounded synchronized input waits with timeout skip/branch (`WAIT_PIN`), non-nested counted loops (`LOOP`), push-pull or open-drain serial shifting (`SHIFT_STEP`, `SHIFT_BURST`, `DRIVE`, `SAMPLE`), and `HALT`.
- **Zero-bubble synchronous SRAM fetch:** Combinational next-PC prefetch clocks the single-port IHP SRAM a cycle ahead while a 32-bit `word_zero` shadow avoids startup bubbles and a 128-bit `word_valid` mask handles reset semantics for the non-resettable macro.
- **Public load & verification:** Programs load over `ui_in` + `uio_in` in 16 eight-word banks and read back synchronously before length commit; runtime status and `TX0`/`TX1`/`RX`/`PC`/`0x22` read out on `uo_out` without disturbing GPIO ownership.

### Demonstrated workloads

Every workload below runs on the **exact same unchanged `v0.1.0` RTL** of the 0x22 chip:

| Workload | Program size | 50 MHz digital & gate-level netlist | 12.5 MHz physical FPGA (FabricFox) | Key boundaries |
|---|---:|---|---|---|
| **UART TX & bounded RX** (8N1) | 8 words each | 115.2 kbaud (434 edges/bit); 2-frame TX & RX, framing-fault controls, powered cold-load ([E0045](evidence/E0045-g2-sram-qualification/README.md), [E0050](evidence/E0050-powered-cold-loader/README.md)) | Passed on 2 boards at exact rate, ±2% baud offsets, and independent HFOSC/crystal clocks ([E0052](evidence/E0052-remote-uart/README.md)–[E0054](evidence/E0054-separate-oscillators/README.md)) | Bounded 2-frame RX batch; requires external host polling (`H + L <= 10P`), no FIFO |
| **SPI host** (modes 0–3, MSB & LSB) | 8–10 words | 1 MHz (25-edge half-period); 1,052 scored transfers across all 4 modes & both orders ([E0045](evidence/E0045-g2-sram-qualification/README.md), [E0046](evidence/E0046-program-toolchain/README.md)) | Mode-0/header bench rehearsal passed in decoded-pin simulation ([E0063](evidence/E0063-local-breakout/README.md)) | Requires declared MISO hold envelope; edge-only inputs are expected negative controls |
| **I²C controller** (100 kHz Standard-mode) | 53–96 words | 1,160 cases (write, read, repeated START, ACK/NACK, clock stretching, timeout cleanup) ([E0045](evidence/E0045-g2-sram-qualification/README.md), [E0058](evidence/E0058-i2c-guard/README.md)) | Native RP2350B target reads, missing-address NACK, clock stretch & 4.00016 ms timeout HALT ([E0060](evidence/E0060-i2c-receiver/README.md), [E0064](evidence/E0064-i2c-target-stretch/README.md)) | Open-drain with external pull-ups; single controller, analog rise/threshold margins remain bench-specific |
| **SPI target** (mode 0, external SCK) | 126 words | 2,688 schedules: 384/384 abort+reselect (61–140 ns release) & 32/32 stalled-clock timeouts ([E0056](evidence/E0056-spi-target-watchdog/README.md)) | 384/384 scaled reselections & 32/32 stalls at 12.5 MHz; missed 50 MHz deadlines as expected ([E0057](evidence/E0057-remote-spi/README.md)) | Two hardcoded literal command/reply pairs (`A4→3C`, `A5→A7`); physical pad turnoff current uncalibrated |
| **1-Wire master** (DS18B20 power query) | 85 words | Reset/presence, `CC B4` + 17th read slot across modeled pull-ups ([E0049](evidence/E0049-review-council/onewire/rise/README.md), [E0061](evidence/E0061-onewire-board-controls/README.md)) | 12/12 physical 17-slot exchanges with RP2350 PIO peer + absent/stuck controls ([E0061](evidence/E0061-onewire-board-controls/README.md), [E0062](evidence/E0062-onewire-peer/README.md)) | Wired physical DS18B20 sensor trial prepared ([E0066](evidence/E0066-pico-sensor-reference/README.md)), not yet executed on real sensors |
| **WS2812B / NeoPixel TX** (pulse-width NZR, 800 kHz) | 18 words | 7 cases (5 arbitrary `TX0`/`TX1` pairs + 2 timing faults) passing Icarus, Verilator & submitted `v0.1.0` netlist ([E0068](evidence/E0068-protocol-versatility-pack/README.md)) | Digital + submitted netlist | 16 bits (`TX0`/`TX1`) per run + >50 µs reset latch; no TX FIFO |
| **JTAG TAP master** (IEEE 1149.1, 1 MHz) | 60 words | 6 cases (`IDCODE`, persistent `SCRATCH` write+readback, `BYPASS`, TMS-setup & missing-exit faults) passing Icarus, Verilator & submitted `v0.1.0` netlist ([E0068](evidence/E0068-protocol-versatility-pack/README.md)) | Digital + submitted netlist | 8-bit `IR` (`TX0`) + 8-bit `DR` (`TX1` → `rx_result`) per scan |
| **PS/2 RX** (externally clocked open-drain, 12.5 kHz) | 24 words | 11 cases (real-time 12.5 kHz & fast scancodes + bad parity/start/stop/clock-stall/corrupt-load) passing Icarus, Verilator & submitted `v0.1.0` netlist ([E0068](evidence/E0068-protocol-versatility-pack/README.md)) | Digital + submitted netlist | Arbitrary 8-bit scancode; host checks odd parity via `PARITY_BIT` pin (`uio[4]`) |
| **Triggered fault-injection waveform** (G5) | 20 words | Irregular 3-line stimulus with exact 2-clock single-edge delay & downstream compensation; 21 cases/sim ([E0048](evidence/E0048-waveform-replay/README.md)) | Digital simulation only | Demonstrates firmware reuse beyond communication protocols with zero RTL changes |
| **Manchester TX & single-wire CDR RX** (1 Mbit/s) | 92w / 65w | 24 cases: 0-skew arbitrary-`TX0` G.E. Thomas TX, Hi-Z per-bit CDR RX (+19%/−14% drift), TX→RX loopback, coding faults on Icarus, Verilator & `v0.1.0` netlist ([E0071](evidence/E0071-manchester-cdr/README.md)) | Digital + submitted netlist | Baseband 1 Mbit/s; 10 Mbit/s needs 100 MHz with this one-pin program form; 10BASE-T is not supported ([E0076](evidence/E0076-z3-temporal-compiler/README.md)) |
| **Philips I²S stereo digital audio TX** (1 MHz BCLK) | 30 words | 8 cases (5 arbitrary Left `TX0` / Right `TX1` PCM pairs + 3 negative controls); exact `25/25`-clk BCLK (`0` jitter) & Philips 1-BCLK WS offset on Icarus, Verilator & `v0.1.0` netlist ([E0082](evidence/E0082-v1-audio-lighting-protocols/README.md)) | Digital + submitted netlist | Single stereo frame (8-bit L + 8-bit R) per run; continuous streaming needs FIFO/reload |
| **ANSI E1.11 DMX512-A stage lighting** (250 kbaud) | 18 words | 8 cases (5 arbitrary dimmer pairs + short-BREAK / 8N1 / corrupt-load faults); exact `92.0 µs` BREAK, `12.0 µs` MAB, `250.0 kbaud` `8N2`, Null Start Code `0x00` on Icarus, Verilator & `v0.1.0` netlist ([E0082](evidence/E0082-v1-audio-lighting-protocols/README.md)) | Digital + submitted netlist | Slot 0 + 2 arbitrary dimmer channels (`TX0`/`TX1`) per run; external RS-485 transceiver required |

### Honest boundaries and tradeoffs

These are the limits of the 0x22 chip. The entry's limits are listed [with its results](experiments/two_channel/README.md#limits).

- **Single-stream deterministic sequencer, not a general CPU:** `od128-sram-v1` has no arithmetic registers, subroutines, data-dependent branches, or streaming FIFOs (`TX0`/`TX1` are two bytes; `RX` is one byte). Complex protocols unroll inline (96 words for combined I²C write+read; 126 words for two-command SPI target), and only 128 of the SRAM macro's 256 physical words are exposed. Freezing `v0.1.0` prioritized verified, twice-reproduced physical closure over expanding the ISA or adding queues.
- **What timing and FPGA evidence do (and do not) prove:** 50 MHz (20 ns) is the closed CMOS5L STA flow target, not measured silicon Fmax. Gate-level netlist tests are zero-delay functional checks paired with separate three-corner STA. FabricFox trials validate real-world clocked hardware execution on an iCE40UP5K surrogate, not IHP 130 nm ASIC pad electricals.
- **Engineering vs. owner fluency:** Milestones **G1–G5** are complete; **G6** (independent owner teach-back checkpoints in [`docs/learning/checkpoints.md`](docs/learning/checkpoints.md)) is tracked separately and remains pending — green CI never promotes human fluency.
- **Rejected designs stay visible:** Earlier register-backed stores (failed placement/GRT-0228 routing) and G1's lower-area timed-GPIO `P` candidate (failed fanout) remain archived in `evidence/` alongside the passing SRAM flow ([D35](docs/decisions/0035-select-compact10-physical-pilot.md), [E0036](evidence/E0036-g2-store-and-ci/README.md), [E0042](evidence/E0042-sram-prefetch-screen/README.md)).

### Quickstart

Make the 0x22 copy first and work in it:

```sh
python tools/use_0x22.py --out build/0x22
cd build/0x22
```

#### 1. Assemble and verify all 13 protocol examples (Docker workbench)

The locked Linux/amd64 workbench (`ghcr.io/kg-khangelani/protocol-emulator-asic-workbench`) runs Icarus, Verilator, Yosys, SymbiYosys, Verible, and cocotb identically on Windows and Linux:

```powershell
# Windows (PowerShell + Docker Desktop) — Linux/WSL uses ./tools/workbench.sh
.\tools\workbench.ps1 Setup
.\tools\workbench.ps1 Programs      # assemble all 13 examples under programs/od128-sram-v1/
.\tools\workbench.ps1 ProgramTest   # run 55 public-pin cases in Icarus + Verilator against oracles
.\tools\workbench.ps1 All           # consistency checks, lint, 30-group dual-sim RTL, formal, synth
```

To run the powered cold-load sequence on a continuously selected chip in simulation, see [Cold-load in simulation](docs/programming.md#cold-load-the-selected-chip-in-simulation).

#### 2. Inspect the interactive Protocol Atlas locally (no Docker needed)

```powershell
cd web
npm ci --ignore-scripts
npm test
npm run build
npm run dev   # serves http://127.0.0.1:5179 (loopback only)
```

#### 3. Read-only owner learning status (host Python, no Docker needed)

```powershell
.\tools\workbench.ps1 LearnStatus
.\tools\workbench.ps1 LearnM0
```

## Provenance and license

Based on `TinyTapeout/ttihp-verilog-template` (`cmos5l`, commit `b86a2a781484bcab7ba522dc5de540086695a430`; verified in [`docs/upstream-template.json`](docs/upstream-template.json)). Licensed under **Apache-2.0** ([`LICENSE`](LICENSE), [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)). See [`docs/releases.md`](docs/releases.md) for container and release provenance.
