# Verilator RTL Coverage & Constrained-Random Adversarial Bus/Peer Fuzzer (`G13` / `E0090` / `D93`)

Measures real Verilator 5.x **line, branch, toggle, and expression (MC/DC)** coverage across all five unchanged frozen `v1.0.0` (`od128-sram-v1`, interface `0x22`) RTL files (`src/*.v`) plus hash-verified IHP behavioral SRAM models, driven by a deterministic, seeded **constrained-random adversarial bus/peer & full-ISA fuzzer** with explicit industry-style functional covergroups and 1:1 edge-exact differential checking against `tools/od128_sim.py`.

## Files

- `covergroups.py`: Explicit functional covergroup specification (`8` covergroups, `63` bins) and `FunctionalCoverageTracker` with fail-closed `assert_all_mandatory_hit()`.
- `fuzzer.py`: Seeded deterministic stimulus generator (`DEFAULT_SEED = 0x20261207`) covering:
  - Adversarial protocol peer stress on frozen `v1.0.0` `.asm` programs:
    - I²C controller (`i2c_write_read.asm`, `i2c_read.asm`): short, medium, near-timeout (`49,990` clk) SCL clock stretching, NACK, and permanent-hold `CLOCK_TIMEOUT` expiry.
    - SPI host (all 8 `spi_mode{0..3}_{msb,lsb}.asm` variants) & SPI target watchdog (`target.asm`): valid A4/A5 frames, randomized mid-transaction CS aborts + recovery, and stalled-SCK watchdog timeout.
    - UART TX (`uart_tx.asm`) & bounded RX (`uart_rx.asm`): randomized payloads, start-edge phase jitter (`-14` / `+15` clocks), and injected bad stop bit.
    - Manchester TX (`manchester_tx.asm`) & per-bit CDR RX (`manchester_rx.asm`): randomized payloads across fast/slow clock drift (`H = 21..29`) and injected mid-bit coding violations.
    - Additional frozen `v1.0.0` protocols: WS2812B TX, IEEE 1149.1 JTAG TAP scan, PS/2 RX (even/odd parity + external clock stall), Philips I²S stereo audio TX, ANSI E1.11 DMX512-A lighting TX, and G8 optical witness trigger.
  - Targeted architectural & bit-toggle closure across all 16 SRAM banks (`bank 0..15`), word-0 shadow, PC `127 -> 128` fallthrough, top-bank `LOOP`, `WAIT_PIN` `timeout-1` / `exact_final_edge` / `timeout+1`, illegal encodings, `ena=0` stalls across all 4 states, and warm `load_mode=1` rearms.
  - `240` seeded constrained-random full-ISA programs spanning lengths `1..128`, all 9 opcodes + arbitrary 32-bit illegal words, runtime register readback (`0x61..0x67`), warm rearms, and mid-flight resets.
- `verilator_cov_tb.cpp`: C++17 Verilator driver checking every single clock edge's `(uo_out, uio_out, uio_oe)` against `tools/od128_sim.py` (`0` mismatches), emitting `coverage.dat` and JSON run summary.
- `coverage_parser.py`: Parses Verilator 5.x `coverage.dat` into exact per-module & aggregate metrics for `src/*.v` (kept separate from vendor SRAM behavioral models) and classifies every remaining uncovered point truthfully.
- `run_dv_coverage.py`: End-to-end orchestrator (Docker workbench Verilator coverage + negative control + `verilator_coverage --annotate` + evidence generation, plus `--verify-retained` host-only audit mode requiring zero Docker).

## Usage

```bash
# 1. Full Verilator --coverage run inside the locked offline workbench:
docker run --rm --network=none -v "$PWD:/work" -w /work protocol-emulator-asic-workbench:2026-07-29 \
  python3 -B experiments/dv_coverage_fuzzer/run_dv_coverage.py --write-evidence

# 2. Fast host-Python audit + live deterministic corpus replay (no Docker needed):
.venv/Scripts/python.exe -B experiments/dv_coverage_fuzzer/run_dv_coverage.py --verify-retained
.venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider test/test_dv_coverage_fuzzer.py
```

All generated build artifacts (`stimulus_trace.bin`, `obj_dir/`, `coverage.dat`, `coverage.info`, `annotated/`) remain under gitignored `build/dv_coverage/`. Retained curated evidence lives under `evidence/E0090-verilator-coverage-and-bus-fuzzer/`.
