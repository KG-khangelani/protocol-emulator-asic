# E0090 — Verilator RTL Line/Branch/Toggle/Expr Coverage & Constrained-Random Adversarial Bus/Peer Fuzzer (`G13` / `D93`)

- **Status:** `PASS_E0090_VERILATOR_COVERAGE_AND_BUS_FUZZER`
- **Schema:** `protocol-emulator-e0090-verilator-coverage-and-bus-fuzzer-v1`
- **Date (UTC):** `2026-12-25T12:53:16.739055+00:00`
- **Verilator:** `Verilator 5.051 devel rev v5.050-108-gcac2c3df1 (mod)`
- **Production Lock (`20/20` locked IHP 130 nm `SG13CMOS5L` inputs):** `PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM` (`profile_sha256=85b0c9620200ef903c290f7c1b3bff9d02a2135e1f7fbb970ef69d011ebe5a9f`)
- **Master Seed:** `0x20261207` (`539365895`)
- **Total Clock Edges Compared (`Verilator RTL` vs `tools/od128_sim.py`):** **282,271** edges — **0 mismatches** (0.1228 s Verilator runtime; 3.8323 s Python corpus generation)
- **Stimulus Trace SHA-256:** `1ec359b155ec7bbf200e236062d9fecf89a13989f1682aed96c87344fc1c6f3d`
- **Functional Covergroups:** **63/63 bins (100.00%)** across 8 covergroups

## 1. Per-Module Verilator RTL Coverage (`src/*.v`)

Compiled unchanged production `src/*.v` plus hash-verified IHP SRAM behavioral models (`RM_IHPSG13_1P_256x32_c2_bm_bist.v`, `RM_IHPSG13_1P_core_behavioral_bm_bist.v`) with `verilator --cc --exe --build --coverage-line --coverage-toggle --coverage-expr --coverage-max-width 256` inside `protocol-emulator-asic-workbench:2026-07-29` (`--network=none`). Raw Verilator counts are reported with zero exclusions.

| Module | Line | Branch | Toggle | Expr (MC/DC) |
| --- | ---: | ---: | ---: | ---: |
| `src/project.v` | N/A (0) | 16/16 (100.00%) | 604/604 (100.00%) | 27/27 (100.00%) |
| `src/m1_program_store.v` | 10/11 (90.91%) | 22/22 (100.00%) | 868/874 (99.31%) | 40/42 (95.24%) |
| `src/m1_data_store.v` | 7/7 (100.00%) | 8/8 (100.00%) | 120/120 (100.00%) | 12/12 (100.00%) |
| `src/m1_input_sync.v` | 1/1 (100.00%) | 2/2 (100.00%) | 52/52 (100.00%) | 2/2 (100.00%) |
| `src/m1_engine.v` | 49/51 (96.08%) | 68/70 (97.14%) | 1106/1106 (100.00%) | 133/143 (93.01%) |
| **Aggregate Production RTL (`src/*.v`)** | **67/70 (95.71%)** | **116/118 (98.31%)** | **2750/2756 (99.78%)** | **214/226 (94.69%)** |

> Note on `src/project.v` Line coverage: `project.v` consists solely of structural module instantiations and continuous `assign` statements (0 procedural `always` blocks), so Verilator instruments 0 `v_line` points and measures `project.v` via `v_branch` (16/16 = 100.00%), `v_toggle` (604/604 = 100.00%), and `v_expr` (27/27 = 100.00%).
> Note on Vendor SRAM Behavioral Models (reported separately so tied-off `A_BIST_*` ports do not distort production RTL metrics): Line 2/2 (100.00%), Branch 10/18 (55.56%), Toggle 647/960 (67.40%), Expr 12/20 (60.00%).

## 2. Industry-Style Functional Covergroups

| Covergroup | Bins Hit | Coverage | Min Bin Hits |
| --- | ---: | ---: | ---: |
| `CG_OPCODE_EXECUTION` | 10/10 | 100.00% | 48 |
| `CG_ENGINE_STATE_X_ENA` | 8/8 | 100.00% | 185 |
| `CG_WAIT_PIN_OUTCOMES` | 7/7 | 100.00% | 5 |
| `CG_LOOP_BOUNDARIES` | 5/5 | 100.00% | 4 |
| `CG_SHIFT_MODES` | 7/7 | 100.00% | 4 |
| `CG_LOADER_AND_SRAM` | 8/8 | 100.00% | 4 |
| `CG_ADVERSARIAL_BUS` | 9/9 | 100.00% | 1 |
| `CG_V1_PROTOCOL_BREADTH` | 9/9 | 100.00% | 1 |

### Per-Bin Hit Counts

| Covergroup | Bin | Hits | Description |
| --- | --- | ---: | --- |
| `CG_OPCODE_EXECUTION` | `SET` | 927 | Valid SET instruction updates gpio_value/gpio_oe |
| `CG_OPCODE_EXECUTION` | `WAIT` | 463 | Valid WAIT instruction (cycles=0 or cycles>0) |
| `CG_OPCODE_EXECUTION` | `HALT` | 77 | Valid HALT instruction enters HALTED cleanly |
| `CG_OPCODE_EXECUTION` | `WAIT_PIN` | 1,920 | Valid WAIT_PIN instruction decoded in RUN |
| `CG_OPCODE_EXECUTION` | `LOOP` | 279 | Valid LOOP instruction (count=0 jump or count>=1 loop entry) |
| `CG_OPCODE_EXECUTION` | `SHIFT_STEP` | 183 | Valid manual SHIFT_STEP instruction executed |
| `CG_OPCODE_EXECUTION` | `SHIFT_BURST` | 48 | Valid autonomous SHIFT_BURST instruction started |
| `CG_OPCODE_EXECUTION` | `DRIVE` | 280 | Valid compact phase DRIVE instruction executed |
| `CG_OPCODE_EXECUTION` | `SAMPLE` | 205 | Valid compact phase SAMPLE instruction executed |
| `CG_OPCODE_EXECUTION` | `ILLEGAL_FAULT` | 283 | Illegal/reserved encoding or disallowed active-context instruction triggers FAULTED |
| `CG_ENGINE_STATE_X_ENA` | `RUN_ena1` | 4,665 | Active engine cycle in RUN with ena=1 |
| `CG_ENGINE_STATE_X_ENA` | `RUN_ena0` | 761 | Active engine cycle in RUN stalled with ena=0 |
| `CG_ENGINE_STATE_X_ENA` | `WAIT_ena1` | 206,467 | Active engine cycle in WAITING with ena=1 |
| `CG_ENGINE_STATE_X_ENA` | `WAIT_ena0` | 185 | Active engine cycle in WAITING stalled with ena=0 |
| `CG_ENGINE_STATE_X_ENA` | `HALT_ena1` | 1,622 | Active engine cycle in HALTED with ena=1 |
| `CG_ENGINE_STATE_X_ENA` | `HALT_ena0` | 435 | Active engine cycle in HALTED stalled with ena=0 |
| `CG_ENGINE_STATE_X_ENA` | `FAULT_ena1` | 14,273 | Active engine cycle in FAULTED with ena=1 |
| `CG_ENGINE_STATE_X_ENA` | `FAULT_ena0` | 2,409 | Active engine cycle in FAULTED stalled with ena=0 |
| `CG_WAIT_PIN_OUTCOMES` | `immediate_match` | 1,367 | WAIT_PIN matches sampled input on decode cycle in RUN |
| `CG_WAIT_PIN_OUTCOMES` | `wait_match` | 365 | WAIT_PIN matches sampled input while WAITING with wait_left > 1 |
| `CG_WAIT_PIN_OUTCOMES` | `exact_final_edge_match` | 6 | WAIT_PIN matches sampled input on exact final edge wait_left == 1 |
| `CG_WAIT_PIN_OUTCOMES` | `timeout_skip` | 35 | WAIT_PIN timeout executes legacy skip (pc + 2) |
| `CG_WAIT_PIN_OUTCOMES` | `timeout_jump_abort` | 140 | WAIT_PIN timeout executes abort_to(failure_pc) |
| `CG_WAIT_PIN_OUTCOMES` | `timeout_fault` | 5 | WAIT_PIN timeout transitions to FAULTED |
| `CG_WAIT_PIN_OUTCOMES` | `timeout_zero` | 161 | WAIT_PIN decoded with timeout == 0 on mismatching input |
| `CG_LOOP_BOUNDARIES` | `count=0_jump` | 90 | LOOP with count=0 jumps directly to loop end |
| `CG_LOOP_BOUNDARIES` | `count=1` | 12 | LOOP with count=1 executes body once and exits cleanly |
| `CG_LOOP_BOUNDARIES` | `count>=2` | 963 | LOOP with count>=2 branches back from loop_end to loop_start |
| `CG_LOOP_BOUNDARIES` | `loop_aborted_by_wait_pin` | 112 | WAIT_PIN timeout jump aborts an active LOOP cleanly |
| `CG_LOOP_BOUNDARIES` | `nested_loop_fault` | 4 | Nested LOOP while loop_active=1 triggers FAULTED |
| `CG_SHIFT_MODES` | `shift_step_lsb` | 81 | SHIFT_STEP executed in LSB-first order |
| `CG_SHIFT_MODES` | `shift_step_msb` | 102 | SHIFT_STEP executed in MSB-first order |
| `CG_SHIFT_MODES` | `shift_burst_push_pull` | 43 | SHIFT_BURST completes 8-bit push-pull burst and trailing period |
| `CG_SHIFT_MODES` | `shift_open_drain` | 226 | Open-drain serial drive (SHIFT_STEP or DRIVE with drive=open_drain) |
| `CG_SHIFT_MODES` | `shift_burst_open_drain_rejected` | 4 | Frozen 0x22 ISA rejects SHIFT_BURST with bit[0]=1 as FAULTED |
| `CG_SHIFT_MODES` | `drive_sample_pair` | 204 | Matched DRIVE -> SAMPLE pair captures serial RX bit |
| `CG_SHIFT_MODES` | `rx_valid_latched` | 80 | 8th shifted bit asserts shift_result_write and latches rx_valid=1 |
| `CG_LOADER_AND_SRAM` | `bank_0` | 8,969 | Loader writes SRAM bank 0 (words 0..7) |
| `CG_LOADER_AND_SRAM` | `bank_mid` | 25,216 | Loader writes SRAM middle banks 1..14 (words 8..119) |
| `CG_LOADER_AND_SRAM` | `bank_15` | 328 | Loader writes SRAM top bank 15 (words 120..127) |
| `CG_LOADER_AND_SRAM` | `clocked_readback` | 10,434 | Clocked SRAM program-byte readback (load_mode=1, write=0, reg=0) |
| `CG_LOADER_AND_SRAM` | `word_zero_shadow` | 383 | Write to word 0 updates word_zero shadow and pc=0 executes from it |
| `CG_LOADER_AND_SRAM` | `invalid_length_zero` | 4 | Committing length=0 clears program_ready=0 |
| `CG_LOADER_AND_SRAM` | `tx0_tx1_write` | 4,917 | Both TX0 (addr 1) and TX1 (addr 4) written via loader registers |
| `CG_LOADER_AND_SRAM` | `warm_rearm_load_mode` | 49 | Asserting load_mode=1 while program_ready=1 resets engine without SRAM reload |
| `CG_ADVERSARIAL_BUS` | `i2c_stretch_pass` | 2 | I2C controller completes cleanly across randomized target SCL clock stretching |
| `CG_ADVERSARIAL_BUS` | `i2c_stretch_timeout` | 1 | I2C controller hits CLOCK_TIMEOUT and halts with timeout status 0x0c |
| `CG_ADVERSARIAL_BUS` | `spi_mid_bit_abort` | 3 | SPI target watchdog rearms cleanly after mid-transaction CS abort |
| `CG_ADVERSARIAL_BUS` | `uart_phase_jitter` | 2 | UART RX decodes randomized byte under start-edge phase jitter |
| `CG_ADVERSARIAL_BUS` | `uart_bad_stop` | 1 | UART RX detects injected bad stop bit (0) and faults |
| `CG_ADVERSARIAL_BUS` | `manchester_fast_drift` | 2 | Manchester CDR RX decodes randomized payload at fast drift (H=21..24) |
| `CG_ADVERSARIAL_BUS` | `manchester_slow_drift` | 2 | Manchester CDR RX decodes randomized payload at slow drift (H=26..29) |
| `CG_ADVERSARIAL_BUS` | `manchester_violation` | 1 | Manchester CDR RX detects missing mid-bit transition coding violation |
| `CG_ADVERSARIAL_BUS` | `ps2_clk_stall` | 1 | PS/2 RX detects external clock stall timeout and flags FRAME_ERR |
| `CG_V1_PROTOCOL_BREADTH` | `spi_host_modes_0_3` | 1 | All 4 SPI host modes (0..3) exercised in both MSB and LSB order |
| `CG_V1_PROTOCOL_BREADTH` | `spi_target_watchdog_pass` | 2 | SPI target watchdog completes valid command/reply transaction |
| `CG_V1_PROTOCOL_BREADTH` | `uart_tx_8n1` | 1 | UART 8N1 TX emits randomized TX0/TX1 payload bytes |
| `CG_V1_PROTOCOL_BREADTH` | `manchester_tx` | 2 | Manchester TX emits verified G.E. Thomas frame for randomized TX0 |
| `CG_V1_PROTOCOL_BREADTH` | `ws2812b_tx` | 1 | WS2812B NZR TX verified by independent pulse-width decoder |
| `CG_V1_PROTOCOL_BREADTH` | `jtag_tap_scan` | 1 | IEEE 1149.1 JTAG TAP IR/DR scan verified against 16-state target |
| `CG_V1_PROTOCOL_BREADTH` | `i2s_stereo_tx` | 1 | Philips I2S stereo audio master shifts randomized TX0/TX1 channels |
| `CG_V1_PROTOCOL_BREADTH` | `dmx512_tx` | 1 | ANSI E1.11 DMX512-A lighting frame emits BREAK/MAB + randomized slots |
| `CG_V1_PROTOCOL_BREADTH` | `optical_witness_trigger` | 1 | G8 optical witness trigger verified across pass + PPS/shutter timeouts |

## 3. Honest Audit of Every Remaining Uncovered Point in `src/*.v`

Total uncovered points across all 5 production RTL modules: **23** (unexplained reachable gaps: **0**). Every remaining uncovered point is inspected and accounted for below without modifying RTL or suppressing coverage instrumentation:

| File | Line | Metric | Signal / Expression | Classification | Architectural Explanation |
| --- | ---: | --- | --- | --- | --- |
| `src/m1_engine.v` | 118 | `branch` | `cond_else` | `COMPILE_TIME_PARAMETER` | Parameter COMPACT_PHASE is frozen at 1'b1 in od128-sram-v1; the COMPACT_PHASE==0 else arm is compile-time disabled. |
| `src/m1_engine.v` | 119 | `branch` | `cond_else` | `COMPILE_TIME_PARAMETER` | Parameter COMPACT_PHASE is frozen at 1'b1 in od128-sram-v1; the COMPACT_PHASE==0 else arm is compile-time disabled. |
| `src/m1_engine.v` | 118 | `expr` | `(COMPACT_PHASE==0) => 0` | `COMPILE_TIME_PARAMETER` | Parameter COMPACT_PHASE is frozen at 1'b1 in od128-sram-v1; the COMPACT_PHASE==0 else arm is compile-time disabled. |
| `src/m1_engine.v` | 119 | `expr` | `(COMPACT_PHASE==0) => 0` | `COMPILE_TIME_PARAMETER` | Parameter COMPACT_PHASE is frozen at 1'b1 in od128-sram-v1; the COMPACT_PHASE==0 else arm is compile-time disabled. |
| `src/m1_engine.v` | 125 | `expr` | `(COMPACT_PHASE==0 && (instruction[18:0] == 19'h0)==0) => 0` | `COMPILE_TIME_PARAMETER` | Parameter COMPACT_PHASE is frozen at 1'b1 in od128-sram-v1; a term that needs COMPACT_PHASE==0 cannot occur. |
| `src/m1_engine.v` | 131 | `expr` | `(COMPACT_PHASE==0 && (instruction[18:0] == 19'h0)==0) => 0` | `COMPILE_TIME_PARAMETER` | Parameter COMPACT_PHASE is frozen at 1'b1 in od128-sram-v1; a term that needs COMPACT_PHASE==0 cannot occur. |
| `src/m1_engine.v` | 279 | `expr` | `(phase_active==0) => 1` | `DEFENSIVE_DEAD_GUARD` | shift_period==16'd1 is only ever entered from phase_sample_valid (requiring phase_active && phase_prepared && shift_active); none can clear until capture_phase_sample resets shift_period<=0. |
| `src/m1_engine.v` | 279 | `expr` | `(phase_prepared==0) => 1` | `DEFENSIVE_DEAD_GUARD` | shift_period==16'd1 is only ever entered from phase_sample_valid (requiring phase_active && phase_prepared && shift_active); none can clear until capture_phase_sample resets shift_period<=0. |
| `src/m1_engine.v` | 279 | `expr` | `(shift_active==0) => 1` | `DEFENSIVE_DEAD_GUARD` | shift_period==16'd1 is only ever entered from phase_sample_valid (requiring phase_active && phase_prepared && shift_active); none can clear until capture_phase_sample resets shift_period<=0. |
| `src/m1_engine.v` | 318 | `expr` | `((pc <= 8'hfd)==0) => 0` | `CAPACITY_BOUND_INVARIANT` | A decoded or waiting instruction has pc < 128 on od128-sram-v1 (instruction_valid enforces it and pc holds while waiting), so pc >= 254 cannot reach this term. |
| `src/m1_engine.v` | 347 | `expr` | `(loop_target_valid==0) => 1` | `CAPACITY_BOUND_INVARIANT` | instruction_valid enforces pc < 128 on od128-sram-v1 and LOOP body <= 31, so loop_target_wide = pc + 1 + body <= 159 < 256 (bit [8] is structurally 0). |
| `src/m1_engine.v` | 460 | `expr` | `((pc <= 8'hfd)==0) => 0` | `CAPACITY_BOUND_INVARIANT` | A decoded or waiting instruction has pc < 128 on od128-sram-v1 (instruction_valid enforces it and pc holds while waiting), so pc >= 254 cannot reach this term. |
| `src/m1_engine.v` | 279 | `line` | `elsif` | `DEFENSIVE_DEAD_GUARD` | shift_period==16'd1 is only ever entered from phase_sample_valid (requiring phase_active && phase_prepared && shift_active); none can clear until capture_phase_sample resets shift_period<=0. |
| `src/m1_engine.v` | 474 | `line` | `case` | `EXHAUSTIVE_2STATE_DEFAULT` | case (opcode) exhaustively covers all 4 encodings of 2-bit opcode (OpSet, OpWait, OpHalt, OpWaitPin); default is defensive X/synthesis arm. |
| `src/m1_program_store.v` | 91 | `expr` | `((read_address == pc)==0) => 0` | `ARCHITECTURAL_INVARIANT` | Prefetch pipeline latches read_address <= pc_next and pc <= pc_next in lockstep when load_mode=0; when load_mode=1, engine_rst_n resets pc=0 (bypassing line 91 via line 89). |
| `src/m1_program_store.v` | 95 | `expr` | `((pc == 8'h0)==0 && (read_address == pc)==0) => 0` | `ARCHITECTURAL_INVARIANT` | Needs pc != 0 with read_address != pc, the same prefetch lockstep violation as line 91. |
| `src/m1_program_store.v` | 84 | `line` | `case` | `EXHAUSTIVE_2STATE_DEFAULT` | case (read_lane) exhaustively covers all 4 values of 2-bit reg read_lane (2'd0..2'd3); default is synthesis/X-guard. |
| `src/m1_program_store.v` | 24 | `toggle` | `byte_shift[0]:0->1` | `STRUCTURALLY_CONSTANT_TIE` | byte_shift = {byte_address[1:0], 3'b000} hardwires bits [2:0] to constant 0 (8-bit lane alignment). |
| `src/m1_program_store.v` | 24 | `toggle` | `byte_shift[0]:1->0` | `STRUCTURALLY_CONSTANT_TIE` | byte_shift = {byte_address[1:0], 3'b000} hardwires bits [2:0] to constant 0 (8-bit lane alignment). |
| `src/m1_program_store.v` | 24 | `toggle` | `byte_shift[1]:0->1` | `STRUCTURALLY_CONSTANT_TIE` | byte_shift = {byte_address[1:0], 3'b000} hardwires bits [2:0] to constant 0 (8-bit lane alignment). |
| `src/m1_program_store.v` | 24 | `toggle` | `byte_shift[1]:1->0` | `STRUCTURALLY_CONSTANT_TIE` | byte_shift = {byte_address[1:0], 3'b000} hardwires bits [2:0] to constant 0 (8-bit lane alignment). |
| `src/m1_program_store.v` | 24 | `toggle` | `byte_shift[2]:0->1` | `STRUCTURALLY_CONSTANT_TIE` | byte_shift = {byte_address[1:0], 3'b000} hardwires bits [2:0] to constant 0 (8-bit lane alignment). |
| `src/m1_program_store.v` | 24 | `toggle` | `byte_shift[2]:1->0` | `STRUCTURALLY_CONSTANT_TIE` | byte_shift = {byte_address[1:0], 3'b000} hardwires bits [2:0] to constant 0 (8-bit lane alignment). |

The invariant-based explanations (`ARCHITECTURAL_INVARIANT`, `CAPACITY_BOUND_INVARIANT` and `DEFENSIVE_DEAD_GUARD`) are proven by k-induction on the frozen RTL, with one failing control per assertion: `python3 experiments/dv_coverage_fuzzer/prove_unreachable.py`. The 25 December 2026 correction to this record is described in [correction-2026-12-25.md](correction-2026-12-25.md).

## 4. Stimulus Corpus & Adversarial Bus/Peer Coverage

- **Adversarial Protocol Peer Stress & Frozen `v1.0.0` Suite:** 40 protocol scenarios covering:
  - **I²C Controller** (`i2c_write_read.asm`, `i2c_read.asm`): short/medium/near-timeout (`49,990` clk) SCL stretching, ACK/NACK (`data`), and permanent-hold `CLOCK_TIMEOUT` expiry (`0x0c`).
  - **SPI Host (All 8 variants: Modes 0–3 × MSB/LSB)** & **SPI Target Watchdog** (`target.asm`): A4/A5 transactions, 3 randomized mid-transaction CS aborts with clean MISO release + post-abort recovery, and stalled-SCK watchdog expiry (`0x30`).
  - **UART TX & Bounded RX** (`uart_tx.asm`, `uart_rx.asm`): randomized 8N1 payloads, start-edge phase jitter (`-14` / `+15` clocks around `434`-clock bit period), and injected bad stop bit (`FAULTED`).
  - **Manchester TX & Per-Bit CDR RX** (`manchester_tx.asm`, `manchester_rx.asm`): randomized `TX0`, fast/slow clock drift across `H = 21, 23, 25, 27, 29`, and injected missing mid-bit transition coding violation (`FRAME_ERR`, zero bus contention).
  - **Additional frozen `v1.0.0` protocols:** WS2812B TX (independent pulse-width decoder), IEEE 1149.1 JTAG TAP IR/DR scan (16-state TAP target), PS/2 RX (even/odd parity + external clock-stall `FRAME_ERR`), Philips I²S stereo audio TX, ANSI E1.11 DMX512-A lighting TX, and G8 optical witness trigger (pass + PPS timeout + shutter timeout).
- **Targeted Architectural & Toggle Closure:** full 128-word program across all 16 SRAM banks (`bank 0..15`), word-0 shadow + 4-lane byte overwrite, PC 127→128 fallthrough + top-bank `LOOP` (`loop_start=128`, `loop_end=129`), `WAIT_PIN` `timeout-1`/`exact_final_edge`/`timeout+1`, all illegal/reserved opcode encodings (including frozen-`0x22` rejection of `SHIFT_BURST` with `bit[0]=1`), consecutive `SHIFT_BURST` (`shift_tx_slot` 0↔1), `DRIVE`/`SAMPLE` `delay=0`, `ena=0` stalls across all 4 states, and warm `load_mode=1` rearm.
- **Constrained-Random Full-ISA Stress:** **240 seeded randomized programs** (`steps_per_program=90`, `seed_sha256=b07310f479fe254dc255f197ced9c5a1a74938e0728392d6a7c3b4111fce93c8`), spanning lengths `1..128` across all 16 SRAM banks, all 9 opcodes + arbitrary 32-bit illegal words, random `ena=0` stalls, runtime register readback (`0x61..0x67`), warm rearms, and mid-flight synchronous resets.

## 5. Negative Controls

- **Live Verilator Edge-Mismatch Negative Control:** flipped 1 bit (`^= 0x01`) in expected `uo_out` at edge `10` of a `256`-edge trace slice; Verilator binary rejected it with exit code `1` and reported `mismatches=1` at edge `10` (`PASS_MISMATCH_DETECTED`).
- **Host Pytest Negative Controls (`test/test_dv_coverage_fuzzer.py`):** independently verify rejection of deliberate edge mismatches, unhit mandatory functional covergroup bins (`CoverageIncompleteError`), and tampered retained `E0090/result.json` payloads.

## 6. Reproducibility & Claim Boundary

```bash
# Full Verilator coverage regeneration inside locked workbench (offline):
docker run --rm --network=none -v "$PWD:/work" -w /work protocol-emulator-asic-workbench:2026-07-29 \
  python3 experiments/dv_coverage_fuzzer/run_dv_coverage.py --write-evidence

# Host-only audit + live deterministic fuzzer/covergroup replay (no Docker needed):
.venv/Scripts/python.exe -B experiments/dv_coverage_fuzzer/run_dv_coverage.py --verify-retained
.venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider test/test_dv_coverage_fuzzer.py
```

**Claim Boundary:** `E0090` establishes RTL functional and structural (line/branch/toggle/expr) simulation coverage plus cycle-exact behavioral-vs-RTL differential equivalence (`0` mismatches across all simulated edges) on the unchanged frozen `v1.0.0` (`od128-sram-v1`, interface `0x22`) RTL and hash-verified behavioral SRAM models. It makes no claim about fabricated IHP `SG13CMOS5L` silicon, analog electrical margins, or post-layout timing beyond existing physical signoff records (`E0045`–`E0081`).
