# E0073 — Full-ISA `od128-sram-v1` Python simulator, 30,053-edge differential fuzzer, and SymbiYosys + Z3 ISA control-flow proofs

Executed **2026-12-06** inside the locked workbench container (`protocol-emulator-asic-workbench:2026-07-29`, network disabled) against the **exact unchanged `v0.1.0` RTL (`src/*.v`) and submitted CMOS5L gate-level netlist (`2a0304ae...`)**.

## Motivation

1. `tools/m1_contract_model.py` only modeled the legacy 16-word M1 draft (`SET`/`WAIT`/`LOOP`/`SHIFT_STEP`/`SHIFT_BURST`/`HALT`), leaving no fast host-Python simulator for `od128-sram-v1` (`0x22`: 16-bank 128×32 SRAM + `word_zero` shadow, `DRIVE`/`SAMPLE`, `open_drain`, `WAIT_PIN` absolute jumps, runtime register readback).
2. The control-flow properties underlying E0071's zero-skew Manchester TX/CDR RX and E0056's literal SPI target restriction had not been formally proved by unbounded k-induction on production `src/m1_engine.v`.

## Deliverables & verified results ([`result.json`](result.json))

### 1. SymbiYosys + Z3 unbounded k-induction on production `src/m1_engine.v`

Harness: [`experiments/full_isa_sim/formal_isa_theorems.sv`](../../experiments/full_isa_sim/formal_isa_theorems.sv) (observes only public module ports; zero edits to `src/m1_engine.v`).

| Check | Solver | Outcome | Runtime | Proved property |
|---|---|---|---:|---|
| **`sby prove`** | SymbiYosys v0.67 + Z3 4.15.5 | **PASS** (unbounded k-induction) | `1.92 s` | **T1:** `WAIT_PIN(timeout=0, on_timeout=skip)` outside `LOOP` advances `pc+2` while preserving all 7 shift registers + `shift_period` + GPIO.<br>**T2:** `LOOP(count=0, end=L)` outside `LOOP` jumps to `pc+1+body` in 1 cycle with `loop_active=0` while preserving all shift registers + GPIO.<br>**T3a & T3b (Abort-Coupling Obstruction):** `WAIT_PIN(on_timeout=label)` — both immediate (`timeout=0`) and any waiting expiry (`timeout=1..65535`) — unconditionally clears `loop_active`, `shift_active`, `shift_bits_done`, and `shift_period` while preserving GPIO. |
| **`sby cover`** | SymbiYosys v0.67 + Z3 4.15.5 | **PASS** (5/5 witnesses reachable) | `1.82 s` | Proves all 3 theorem premises are reachable with `shift_active=1`, including an explicit `DRIVE -> skip -> LOOP(0) -> SAMPLE` sequence completing bit 0 without `FAULT`. |
| **`sby mutant`** | SymbiYosys v0.67 + Z3 4.15.5 | **PASS_EXPECTED_FAIL** (`rc=2`) | `1.57 s` | Deliberate mutant clearing `shift_active` on `on_timeout=skip` is rejected by Z3 with a concrete counterexample (proving non-vacuity). |

### 2. Zero-dependency full-ISA chip simulator ([`tools/od128_sim.py`](../../tools/od128_sim.py)) + 3-backend differential fuzzer

`tools/od128_sim.py` models all 5 production Verilog modules (`project.v`, `m1_program_store.v`, `m1_data_store.v`, `m1_input_sync.v`, `m1_engine.v`) using Python stdlib only, runs real protocols on host Python in milliseconds without Docker (`test/test_od128_sim.py`), and exports GTKWave/Surfer-compatible VCD files (`--vcd`).

Differentially verified edge-for-edge on `(uo_out, uio_out, uio_oe)` plus combinational runtime register readback (`0x61..0x67`) across **120 seeded randomized full-ISA programs** (spanning all 9 opcodes, illegal/reserved encodings, multi-bank loads up to 72 words, `ena=0` freezes, mid-run `rst_n=0`, and `load_mode=1` warm rearm) plus **5 real protocol workloads** (`uart_tx`, `spi_mode0_msb`, `spi_mode3_lsb`, `ws2812b_tx`, `manchester_tx`):

| Backend | Programs compared | Total clock edges | Mismatches | Runtime | Digest SHA-256 (prefix) |
|---|---:|---:|---:|---:|---|
| **Icarus Verilog RTL** (`src/*.v`) | 120 fuzz + 5 real | **30,053** | **0** | `5.53 s` | `17641d70b1fe6671` |
| **Verilator RTL** (`src/*.v`) | 120 fuzz + 5 real | **30,053** | **0** | `17.86 s` | `17641d70b1fe6671` (identical!) |
| **Submitted `v0.1.0` CMOS5L gate-level netlist (`2a0304ae...`)** | 20 fuzz + 5 real | **9,087** | **0** | `5.23 s` | `cb05e17a9814235e` |

## Reproducing locally

```powershell
# Fast host-Python protocol checks (no Docker needed, < 0.2 s)
python -m unittest discover -s test -p "test_od128_sim.py" -v

# Run any .asm program natively on host Python and export a VCD waveform
python tools/od128_sim.py experiments/manchester/manchester_tx.asm --pad-feedback --vcd build/manchester_tx.vcd

# Full SymbiYosys Z3 proofs + 3-backend differential fuzzer inside locked Docker workbench
docker run --rm --pull=never --network=none --init --env HOME=/tmp `
  --mount "type=bind,source=$PWD,target=/workspace" --workdir /workspace `
  protocol-emulator-asic-workbench:2026-07-29 `
  python3 experiments/full_isa_sim/run.py --out build/full-isa-sim-replay --with-netlist
```

## Boundaries

- `tools/od128_sim.py` is a cycle-exact digital behavioral model of `od128-sram-v1` (interface `0x22`); it does not model physical gate delays, STA slack, or analog pad electricals.
- All 20 SHA-locked physical inputs in `tools/production-profile.json` verified identical before and after execution.
