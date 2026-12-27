# `od128-sram-v1` owner walkthrough and judge-defense guide

> **This guide describes the earlier 0x22 chip.** The entry is now interface `0x24`: [the two channels](../specs/two-channel.md) and [the serial unit](../specs/frame-unit.md). Its engine is an extension of the one explained here.

This guide prepares the owner to walk through the **earlier SRAM chip (`od128-sram-v1`, interface `0x22`)** end to end — from Verilog lines to protocol timing, physical closure, and tough technical Q&A — in roughly two focused hours.

> **Fluency-gate boundary:** Reading this guide does **not** promote any G6 fluency checkpoint in [`progress.json`](progress.json). Every milestone fluency gate stays conservative until the owner explains and defends the concepts in their own words ([`checkpoints.md`](checkpoints.md)).

---

## 1. The five RTL files in 15 minutes (`817` lines total)

Every runtime signal is traceable across five files under [`reference/0x22/src/`](../../reference/0x22/src/):

| File | Lines | Job | Key detail to explain cold |
|---|---:|---|---|
| [`project.v`](../../reference/0x22/src/project.v) | 163 | Top-level Tiny Tapeout wrapper & bus decoder | `engine_rst_n = rst_n && program_ready && !load_mode` (line 57): entering loader mode resets the engine on a rising edge without erasing the program store or payloads. `uio_out`/`uio_oe` switch cleanly between loader and runtime GPIO (lines 119–120). `uo_out` normally exposes `{state, program_ready, pc[4:0]}` and switches to combinational runtime register readback when `ui_in[7:5] == 3'b011` (`0x60..0x7F`). |
| [`m1_program_store.v`](../../reference/0x22/src/m1_program_store.v) | 98 | 128×32 program store over one 256×32 IHP SRAM macro | Solves three hardware constraints at once (see Section 2 below): synchronous 1-cycle SRAM fetch, zero-bubble `pc == 0` startup, and non-resettable SRAM contents. |
| [`m1_data_store.v`](../../reference/0x22/src/m1_data_store.v) | 49 | `TX0`, `TX1`, `rx_result`, `rx_valid` registers | `shift_result_write` latches `rx_result` and sets `rx_valid <= 1` on the 8th captured bit. Writing `TX0` (reg 1) or `TX1` (reg 4) clears `rx_valid` (lines 24–33) without erasing `rx_result`. `rx_valid` is **raw capture**, not frame acceptance. |
| [`m1_input_sync.v`](../../reference/0x22/src/m1_input_sync.v) | 18 | Two-stage input synchronizer on `uio_in[7:0]` | Execution on rising edge `n` sees pin levels sampled at edge `n-2`. An external change just after edge `B` first affects execution at `B+3`. Digital transport model only — not analog metastability MTBF. |
| [`m1_engine.v`](../../reference/0x22/src/m1_engine.v) | 515 | Single-stream temporal sequencer | Four-state FSM (`Run`, `Waiting`, `Halted`, `Faulted`), 16-bit wait counter, single non-nested `LOOP`, `WAIT_PIN` timeout skip/branch (`abort_to()`), and 8-bit serial shifter (`SHIFT_STEP`, `SHIFT_BURST`, `DRIVE`, `SAMPLE`). |

---

## 2. How synchronous SRAM runs with zero fetch bubbles

In [`m1_program_store.v`](../../reference/0x22/src/m1_program_store.v):

1. **Combinational next-PC prefetch (lines 22–23, 54):** The SRAM macro (`RM_IHPSG13_1P_256x32_c2_bm_bist`) is clocked synchronously on `posedge clk`. Instead of feeding the current `pc` (which would add a stall cycle on every step), `m1_engine.v` exports `prefetch_pc = pc_next` (combinational next-cycle PC). During execution, `memory_address = prefetch_pc`, so by the next rising edge when `pc <= pc_next`, the SRAM's `memory_data` already holds `program[pc]`.
2. **Fetch-tag safety check (lines 54, 91–95):** `read_address` records which address was clocked into the SRAM on the previous edge. `instruction_valid` requires `(pc == 8'd0) || (read_address == pc)` — any fetch mismatch fails closed into `Faulted`.
3. **Why `word_zero` exists (lines 15, 60–61, 89–90):** When exiting loader mode or resetting the engine, `pc` starts at `0`, before a runtime `prefetch_pc` read for address `0` has necessarily occurred. Shadowing word `0` in 32 flip-flops lets instruction `0` execute immediately on the first enabled edge with zero startup latency.
4. **Why `word_valid[127:0]` exists (lines 14, 26–28, 58–59):** Physical SRAM macros have no hardware reset pin; after power-up or `rst_n=0`, raw SRAM cells hold arbitrary values. Reset clears the 128-bit `word_valid` register. Unwritten words read as `32'd0`. On the **first** byte write to an unwritten word (`word_valid[addr] == 0`), `write_mask = 32'hffffffff` initializes the other three byte lanes to `0x00`; subsequent byte writes to that word mask only the targeted byte lane (`byte_mask`).

---

## 3. Tracing two real programs edge-by-edge

### A. 8-word UART RX ([`programs/od128-sram-v1/uart_rx.asm`](../../programs/od128-sram-v1/uart_rx.asm))

```text
entry:
    LOOP count=2 end=loop_end_0        ; repeat 2 frames (zero-overhead loop wrap)
    WAIT_PIN pin=1 level=0 timeout=868 ; wait for start-bit falling edge (<= 2 bit periods)
    WAIT cycles=215                    ; advance to mid-start-bit (434//2 - 2)
    WAIT_PIN pin=1 level=0 timeout=0   ; confirm still low at center (else FAULT)
    WAIT cycles=432                    ; advance to mid-bit-0 (434 - 2)
    SHIFT_BURST tx=0 rx=1 order=lsb period=434  ; capture 8 bits, 434 clocks apart
    WAIT_PIN pin=1 level=1 timeout=0   ; verify stop bit == 1 (else FAULT)
loop_end_0:
    HALT
```

- **Why the host must poll within `H + L <= 10P` (and `4,254` clocks at +2% baud):** There is only **one** `rx_result` register. Byte 1 is committed on the 8th bit of frame 1 and will be overwritten by byte 2's 8th bit ~10 bit periods later. Because `rx_valid` is only raw capture, the external host caches byte 1 tentatively and commits the pair only after `HALT` confirms frame 2's stop bit passed (terminal status `0xA7` = `Halted`, `ready=1`, `pc=7`).

### B. 96-word combined I²C write+read ([`programs/od128-sram-v1/i2c_write_read.asm`](../../programs/od128-sram-v1/i2c_write_read.asm))

- **Open-drain signalling:** `DRIVE ... drive=open_drain` drives `0` with `oe=1` for a `0` bit, and releases the pin (`oe=0`, `value=0`) for a `1` bit — relying on external pull-ups.
- **Clock stretching and bounded cleanup:** After releasing SCL (`SET mask=0x01 value=0x00 oe=0x00`), the program executes `WAIT_PIN pin=0 level=1 timeout=CLOCK_TIMEOUT on_timeout=timeout`. If a target stretches SCL beyond the bound, `abort_to(timeout)` clears any active `LOOP`, partial `SHIFT`, and `phase` state cleanly without losing `rx_result`, jumps to `timeout:`, releases SDA/SCL, sets error marker bits, and `HALT`s.
- **Why firmware must clean up explicitly:** `HALT` and `FAULT` freeze `gpio_value` and `gpio_oe` as-is; the engine never automatically releases pins on termination.

---

## 4. Why powered cold-load uses `E7 -> 67 -> 00` ([E0049](../../evidence/E0049-review-council/powered-netlist/README.md), [E0050](../../evidence/E0050-powered-cold-loader/README.md))

On a Tiny Tapeout carrier board, deselecting a project (`ena=0`) can power-gate or isolate it, while keeping the project continuously selected holds `ena=1` throughout loading.

1. **The naive failure:** Simply dropping `load_mode` (`ui_in = 0x00`) with `ena=1` leaves `engine_rst_n = 1` immediately, so the two idle-synchronizer flush edges actually **execute instructions 0 and 1** before the external protocol partner is ready.
2. **The `0xE7 -> 0x67 -> 0x00` fix:**
   - Reserved register `0xE7` (`load_mode=1`, `load_write=1`, `load_register=1`, `addr=7`) keeps `engine_rst_n = 0`, keeps `uio_oe = 8'h00` (all shared pins released — no contention with an idle-high UART TX!), and ignores writes (`addr=7` is read-only interface ID `0x22`).
   - With the clock parked low, the host releases its data pins, reconnects the peer at idle, gives **two rising edges at `0xE7`** (flushing the 2-FF input synchronizer cleanly while the engine stays held in reset!), then transitions `0xE7 -> 0x67 -> 0x00` while `clk` stays low (clearing bit 7 first so the transition never passes through a loader-read state `0x80..0xBF` that would drive `uio_oe = 8'hff` against the peer!), and starts the runtime clock.

---

## 5. The physical-closure story (`D35` → `D42` → `D48`)

Know the progression of measured failures that shaped the final chip:

1. **G1 (`D35` / [E0031](../../evidence/E0031-8x4-physical-comparison/README.md)):** Timed-GPIO `P` saved 13.1% routed standard-cell area over `compact10`, but failed max fanout (11 loads vs. limit 8). `compact10` passed and became the G1 baseline.
2. **Register-store wall (`D37`–`D41` / [E0036](../../evidence/E0036-g2-store-and-ci/README.md)–[E0041](../../evidence/E0041-clock-routing-diagnostic/README.md)):** Expanding to 128–255 words in flip-flops hit 111.6% placement utilization (`literal255`) or unroutable GRT-0228 Metal3 congestion (`od128` at 478k–565k µm² stdcells).
3. **SRAM pivot (`D42` / [E0042](../../evidence/E0042-sram-prefetch-screen/README.md)):** Replacing the register array with one `RM_IHPSG13_1P_256x32_c2_bm_bist` macro cut combined mapped footprint by **78.5%** (477.8k → 102.6k µm² mapped; 110.8k µm² routed = ~9.17% of the 8×4 core) and dropped external flip-flops from 4,278 to 353.
4. **Four real backend bugs solved in order (`D43`–`D47`):**
   - **D43 (PDN + slew):** Single-layer vertical Metal4 PDN left 0.48 µm gaps to 104 SRAM supply rectangles → bridged with 144 outer-edge segments (`Project.ConnectSramPower`). Nine extracted SRAM-input slew violations → fixed with 9 local buffers (`Project.BufferSramInputs`) + connectivity audit.
   - **D45 (pin-power clearance):** First official run had 17 public-pin/power overlaps → fixed with core-bounded stripes and guarded by `Project.CheckPublicPinPower`, plus vendor `MAGIC_GDS_FLATGLOB` import patterns.
   - **D46 (Magic contact rules):** Magic flagged 32 SRAM/DigiBnd contact enclosures (10 nm SRAM, 60 nm DigiBnd) that the pinned KLayout CMOS5L deck explicitly permits (6 nm / 50 nm) and that passed 332-rule KLayout DRC with 0 violations. `sram_magicrc.tcl` aligned those exact two rules while keeping Magic DRC and LVS enabled. (The [2026-12-02 shuttle audit](../research/shuttle-policy-audit-2026-12-02.md) confirmed Tiny Tapeout's own `ttihp-cmos5l-sram-example` disables `RUN_MAGIC_DRC` altogether and relies on KLayout precheck.)
   - **D47 (LEF power ports):** Precheck `Pin check` flagged 148 non-full-height internal Metal4 power port rects → `Project.SelectSramPowerPorts` trimmed the exported port list to the 54 existing full-height rectangles without altering any conductor or signal pin.
5. **Adoption & reproduction (`D48`–`D49` / [E0045](../../evidence/E0045-g2-sram-qualification/README.md), [E0047](../../evidence/E0047-g4-submission-candidate/README.md)):** Two independent clean CI runs at `45c55f7` produced identical GDS geometry across all 995,697 records (only 764 timestamp bytes differ), +5.596 ns setup / +0.121 ns hold slack at 20 ns, 10/10 prechecks, and 18/18 public netlist test groups.

---

## 6. Tough judge Q&A — concise, honest answers

1. **"How much of this was written by AI, and what do you actually own?"**
   - Be completely direct (matching [`docs/ai-use.md`](../ai-use.md)): OpenAI Codex and Google Antigravity contributed heavily to the 0x22 chip across RTL, assembler, tests, formal, physical integration, and docs, and Claude wrote the additions that make the 0x24 entry; I set direction, priorities, falsification gates, and release/freeze decisions. No explanation is treated as proof. For 0x22, the claims are backed by reproducible dual-simulator oracles, formal checks, twice-reproduced official GDS/precheck/netlist runs, and live FabricFox FPGA tests. For 0x24, they are backed by 514 tests, 15 proofs, 310 planted faults, an official build and seven gate-level replays. It has not run on a board.
2. **"Why are there no FIFOs, subroutines, or data-dependent branches? Can it stream continuous UART?"**
   - No — continuous autonomous UART streaming is explicitly outside `v0.1.0`'s contract. `od128-sram-v1` is a compact single-stream deterministic sequencer (2 TX bytes, 1 RX byte, 128 words). Adding FIFOs, call stacks, or a second engine was physically feasible in the unused ~90% of the 8×4 die, but we froze `v0.1.0` once it cleanly closed all mandatory protocols, dual-GDS reproduction, and physical precheck rather than risking late churn.
3. **"Why is `OpHalt` (`2'b10`) overloaded for `SHIFT_STEP`, `SHIFT_BURST`, `DRIVE`, and `SAMPLE`, and why is half the 256×32 SRAM unused?"**
   - The ISA evolved incrementally from an 8-word 2-bit-opcode prototype (`SET`/`WAIT`/`HALT`/`WAIT_PIN`) while preserving backward-compatible verification milestones. Using `256×32` was the smallest standard 32-bit-wide IHP SRAM macro; keeping `program_bank` at 4 bits (16 banks × 8 words = 128 words) matched the pre-SRAM `od128` contract and `word_valid[127:0]` mask without rewriting the assembler or loader ABI.
4. **"Is +0.121 ns fast-corner hold slack safe for real silicon?"**
   - That worst hold path is flop-to-SRAM address under the fast model set (−40 °C standard cells with −55 °C vendor SRAM, nominal extracted RC). As noted in our [Nov 24 technical review](../reports/2026-11-24-technical-review-council.md), adding 0.125 ns of extra uncertainty pushes that path slightly negative (−4.2 ps), so hold margin is tight — not unsafe under the signed-off corners, and it is documented transparently rather than hidden.
5. **"Is 50 MHz your proven Fmax?"**
   - No. 50 MHz (20 ns) is the closed static-timing flow target (+5.596 ns slow setup slack, worst path SRAM output to flop). Actual silicon Fmax and external pad/board capacitance are unmeasured until fabrication.
6. **"Why did you patch Magic's rules in D46 instead of fixing the layout?"**
   - The 32 findings sit **inside the fixed foundry SRAM macro** (`RM_IHPSG13_1P_256x32_c2_bm_bist.gds`), which users cannot edit. The foundry's authoritative KLayout CMOS5L rule deck permits 6 nm (macro measures 10 nm) and passed all 332 rule categories with zero violations. Tiny Tapeout's own official `ttihp-cmos5l-sram-example` sets `"RUN_MAGIC_DRC": 0` for the exact same reason; we kept Magic DRC active and aligned only those two rules.
7. **"What do the FabricFox FPGA runs actually prove?"**
   - They prove that the exact same RTL and assembled firmware binaries load cold and run live UART (including independent HFOSC/crystal oscillators), scaled SPI target abort/stall recovery, I²C reads/stretching/timeout, and 1-Wire 17-slot exchanges on real physical hardware at 12.5 MHz. They do **not** characterize IHP 130 nm CMOS5L pad electricals or 50 MHz silicon timing.
8. **"Could someone program a new protocol on this chip after tapeout?"**
   - Yes, within the single-stream timing envelope: we demonstrated two new protocols *after* freezing the `v0.1.0` RTL — G5's triggered fault-injection waveforms (20 words), a 126-word externally clocked SPI target with abort/watchdog recovery, and an 85-word 1-Wire DS18B20 power query — all loaded purely through public pins with zero RTL edits.

---

## 7. Owner self-check prompts (practice out loud before resuming G6)

1. Point to the line in `reference/0x22/src/m1_program_store.v` that handles unwritten SRAM cells after reset, and explain what happens on the *first* byte write vs. the *second* byte write to the same 32-bit word.
2. Explain why `m1_engine.v` exports `prefetch_pc` instead of using registered `pc` for the SRAM address, and why `word_zero` is still needed.
3. Trace `uart_rx.asm` and explain why `rx_valid == 1` alone is not enough to accept a received byte.
4. Walk through `E7 -> 67 -> 00` and explain what breaks if you clear bit 6 before bit 7 while an idle-high UART TX is attached.
5. Explain in two sentences why register-based `od128` failed physical closure while `od128-sram` succeeded, and name the four physical fixes (`D43`, `D45`, `D46`, `D47`).
6. State cleanly what `v0.1.0` does **not** prove (Fmax, silicon pad turnoff, continuous FIFO streaming, and owner fluency).
