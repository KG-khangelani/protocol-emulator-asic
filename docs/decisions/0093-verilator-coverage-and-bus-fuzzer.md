# D93: Verilator RTL Line/Branch/Toggle/Expr Coverage & Constrained-Random Adversarial Bus/Peer Fuzzer (`G13` / `E0090`)

> Correction, 25 December 2026: expression coverage is 94.69% (214/226) with 23 uncovered points, not
> 96.11% (173/180) with 18. The parser skipped 46 points; see the
> [E0090 correction](../../evidence/E0090-verilator-coverage-and-bus-fuzzer/correction-2026-12-25.md).

- **Date:** 2026-12-07
- **Status:** Adopted (`G13` / `E0090` — RTL verification coverage closure on unchanged frozen `v1.0.0`; `0` RTL or physical-lock edits)
- **Related:** D48, D49, D69, D77, D81, D91, [`experiments/dv_coverage_fuzzer/README.md`](../../experiments/dv_coverage_fuzzer/README.md), [`evidence/E0090-verilator-coverage-and-bus-fuzzer/result.json`](../../evidence/E0090-verilator-coverage-and-bus-fuzzer/result.json), [`test/test_dv_coverage_fuzzer.py`](../../test/test_dv_coverage_fuzzer.py)

## Context

Prior verification (`E0045`–`E0088`) proved functional protocol behavior, Z3 formal ISA theorems (`E0073`), RTL-to-routed equivalence (`E0077`), and foundry physical signoff (`E0078`–`E0081`), but did not yet provide quantitative **Verilator RTL structural coverage** (line, branch, toggle, and MC/DC expression coverage across every production `src/*.v` module) coupled with an **industry-style functional covergroup model** and an **adversarial protocol peer + constrained-random full-ISA fuzzer**.

## Decision

1. **Adopt the deterministic constrained-random adversarial bus/peer & full-ISA fuzzer and functional covergroup suite (`experiments/dv_coverage_fuzzer/`):**
   - Master seed `0x20261207` generates **282,271 public-pin clock edges** (`trace_sha256 = 1ec359b155ec7bbf200e236062d9fecf89a13989f1682aed96c87344fc1c6f3d`) combining:
     - Adversarial protocol peer stress on frozen `v1.0.0` `.asm` firmware: I²C controller (short/medium/near-timeout `49,990`-clock SCL stretching, NACK, and `CLOCK_TIMEOUT` expiry), SPI host (all 8 Mode `0..3` × `MSB/LSB` variants) & SPI target watchdog (mid-transaction CS aborts + recovery + stalled-SCK timeout), UART TX & bounded RX (start-edge phase jitter `-14/+15` clocks + bad stop bit), Manchester TX & per-bit CDR RX (fast/slow drift `H = 21..29` + mid-bit coding violation), plus WS2812B, IEEE 1149.1 JTAG TAP, PS/2 RX (+ external clock stall), Philips I²S stereo audio, ANSI E1.11 DMX512-A, and G8 optical witness trigger.
     - Targeted architectural & bit-toggle closure across all 16 SRAM banks (`bank 0..15`), word-0 shadow, PC `127 -> 128` fallthrough, top-bank `LOOP` (`loop_start=128, loop_end=129`), `WAIT_PIN` `timeout-1`/`exact_final_edge`/`timeout+1`, illegal encodings, `ena=0` stalls across all 4 states, and warm `load_mode=1` rearms.
     - **240 seeded constrained-random full-ISA programs** spanning lengths `1..128`, all 9 legal opcodes + arbitrary 32-bit illegal encodings, runtime register readback (`0x61..0x67`), warm rearms, and mid-flight resets.
   - Explicit functional covergroups hit **63/63 bins (100.00%)** across 8 covergroups (`CG_OPCODE_EXECUTION`, `CG_ENGINE_STATE_X_ENA`, `CG_WAIT_PIN_OUTCOMES`, `CG_LOOP_BOUNDARIES`, `CG_SHIFT_MODES`, `CG_LOADER_AND_SRAM`, `CG_ADVERSARIAL_BUS`, `CG_V1_PROTOCOL_BREADTH`).
   - Records an explicit ISA specification fidelity note in `CG_SHIFT_MODES`: in frozen `0x22` RTL (`src/m1_engine.v:60-73`), `serial_open_drain = !instruction_shift_burst && instruction[0]` and `shift_burst_valid` requires `instruction[4:0] == 5'd0`; accordingly, open-drain serial drive (`shift_open_drain`) covers `SHIFT_STEP` and `DRIVE`, while attempting `SHIFT_BURST` with `bit[0]=1` is explicitly verified as rejected (`FAULTED`) under `shift_burst_open_drain_rejected`.
2. **Adopt the Verilator 5.051 C++ coverage harness (`verilator_cov_tb.cpp`) and honest uncovered-point audit (`E0090`):**
   - Compiled unchanged `src/*.v` + hash-verified IHP behavioral SRAM models (`RM_IHPSG13_1P_256x32_c2_bm_bist.v`, `RM_IHPSG13_1P_core_behavioral_bm_bist.v`) with `--coverage-line --coverage-toggle --coverage-expr --coverage-max-width 256` inside `protocol-emulator-asic-workbench:2026-07-29` (`--network=none`).
   - Replayed all **282,271 edges** against `tools/od128_sim.py` with **0 mismatches** (`0.1230 s` Verilator runtime) and verified `verilator_coverage --annotate` + `--write-info`.
   - Observed raw production RTL coverage (zero exclusions):
     - `src/project.v`: Line N/A (0 procedural blocks), Branch **16/16 (100.00%)**, Toggle **604/604 (100.00%)**, Expr **20/20 (100.00%)**
     - `src/m1_program_store.v`: Line **10/11 (90.91%)**, Branch **22/22 (100.00%)**, Toggle **868/874 (99.31%)**, Expr **32/33 (96.97%)**
     - `src/m1_data_store.v`: Line **7/7 (100.00%)**, Branch **8/8 (100.00%)**, Toggle **120/120 (100.00%)**, Expr **8/8 (100.00%)**
     - `src/m1_input_sync.v`: Line **1/1 (100.00%)**, Branch **2/2 (100.00%)**, Toggle **52/52 (100.00%)**, Expr **2/2 (100.00%)**
     - `src/m1_engine.v`: Line **49/51 (96.08%)**, Branch **68/70 (97.14%)**, Toggle **1106/1106 (100.00%)**, Expr **111/117 (94.87%)**
     - **Aggregate (`src/*.v`)**: Line **67/70 (95.71%)**, Branch **116/118 (98.31%)**, Toggle **2750/2756 (99.78%)**, Expr **173/180 (96.11%)**
   - Every one of the **18 remaining uncovered points** (`0` unexplained reachable gaps) is structurally unreachable in frozen `od128-sram-v1`: hardwired `3'b000` LSBs in `m1_program_store.v:24` (`byte_shift[2:0]`, 6 toggle points), exhaustive 2-bit `case default` arms (`m1_program_store.v:84` and `m1_engine.v:474`, 2 line points), prefetch lockstep invariant `read_address == pc` (`m1_program_store.v:91`, 1 expr point), compile-time frozen `COMPACT_PHASE=1'b1` (`m1_engine.v:118-119`, 2 branch + 2 expr points), defensive dead guard `shift_period==1` (`m1_engine.v:279`, 1 line + 3 expr points), and 128-word capacity bound `pc + 1 + body <= 159 < 256` (`m1_engine.v:347`, 1 expr point).
3. **Adopt fail-closed host verification (`--verify-retained` and `test/test_dv_coverage_fuzzer.py`):**
   - Runs cleanly on host Python without Docker, replaying the full 282,271-edge corpus to verify cross-platform SHA-256 and covergroup parity, auditing the 20-file production SRAM lock, and verifying fail-closed negative controls (deliberate edge mismatch, unhit mandatory covergroup bin, tampered `E0090/result.json`, and unclassified uncovered RTL point).

## Verification

- `docker run --rm --network=none -v "$PWD:/work" -w /work protocol-emulator-asic-workbench:2026-07-29 python3 -B experiments/dv_coverage_fuzzer/run_dv_coverage.py --write-evidence` → `PASS_E0090_VERILATOR_COVERAGE_AND_BUS_FUZZER` (`282,271` edges, `0` mismatches, `63/63` covergroup bins, live Verilator mismatch negative control exit code `1`).
- `.venv\Scripts\python.exe -B experiments\dv_coverage_fuzzer\run_dv_coverage.py --verify-retained` → `PASS_VERIFY_RETAINED_E0090`.
- `.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider test\test_dv_coverage_fuzzer.py` → all host audit, determinism, covergroup, and fail-closed negative-control tests pass.
- `.venv\Scripts\python.exe -B tools\production_sram.py` → `PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM`.

## Claim Boundary

D93 and `E0090` establish RTL simulation coverage (line, branch, toggle, and MC/DC expression), functional covergroup closure, and edge-exact behavioral-vs-Verilator differential parity on unchanged frozen `v1.0.0` (`od128-sram-v1`, interface `0x22`, `20/20` locked physical inputs). Fabricated IHP `SG13CMOS5L` silicon, analog signal integrity, and physical board testing remain outside this gate (`NOT_EVALUATED`).
