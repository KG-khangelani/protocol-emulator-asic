# G10 — Multi-Domain Scientific & Educational Workloads (`R1` / `R2` / `R4` / `R5`)

This directory implements **G10 (Stage C, Wave 2)** of the Programmability Research Programme v0.2 (`D86`), extending the frozen `v1.0.0` capability inventory (`G7`), astronomy timestamp demonstrator (`G8`), and comparative programmable-I/O study + Sail-style ISA spec (`G9`) across three genuinely distinct benign scientific and educational domains — without modifying a single line of frozen `v1.0.0` RTL (`src/`).

## Directory Layout

| Path | Role |
|---|---|
| `registry.py` | R2 pluggable `WorkloadAdapter` ABC & `WorkloadRegistry` enforcing frozen R1 taxonomy, R4 provenance separation, and anti-duplication against G7/G8 |
| `sim_bridge.py`, `sim_cross_check.mjs` | Reusable bit-exact dual-simulator verifier (`tools/od128_sim.py` vs. `web/src/studio/od128_engine.mjs`) for `.asm` and raw-word probes |
| `firmware/edu_pulse_delay_bench.asm` | Workload A frozen-`v1.0.0` firmware (`34/128` words, `0` RTL edits) |
| `firmware/casper_sync_frame.asm` | Workload B frozen-`v1.0.0` firmware (`24/128` words, `0` RTL edits) |
| `fixtures/casper_*.json` | Workload B offline synthetic multi-epoch sensor-log fixtures + malformed negative control |
| `workloads/edu_pulse_delay.py` | **Workload A** adapter (`REPRESENTABLE_ON_V1`, `MODEL_SIMULATION`) |
| `workloads/casper_sync_adapter.py` | **Workload B** adapter (`REPRESENTABLE_WITH_HOST_ADAPTER`, `MODEL_SIMULATION` + `OFFLINE_SYNTHETIC_FIXTURE`) |
| `workloads/continuous_ring_stamper.py` | **Workload C** boundary-probe adapter (`UNSUPPORTED_BY_V1_ISA`, `MODEL_SIMULATION`) |
| `run_suite.py` | End-to-end suite runner (`--write-evidence` emits `evidence/E0087-scientific-workloads-and-v2-rfc/`) |

## Evaluated Workloads (Zero Duplicates vs. `W01`–`W21` and `G8`)

1. **Workload A (`WL_EDU_PULSE_DELAY_BENCH`) — Educational Laboratory Timing Bench (`REPRESENTABLE_ON_V1`):**
   - `firmware/edu_pulse_delay_bench.asm` (`34/128` words, `26.56%`): trigger-gated dual-channel non-overlapping pulse pair (`12`-clk `STIM_A` → exact `6`-clk dead-time → `12`-clk `STIM_B`), bounded student-DUT echo watchdog (`DUT_ECHO_IN`), 8-bit full-duplex challenge/response capture via split-phase `DRIVE`/`SAMPLE` (50%-duty 5.000 MHz `BENCH_CLK`, `TX0` challenge out, DUT reply captured into `rx_result` / `rx_valid=1`), and differentiated `BENCH_STATUS` completion/timeout pulse codes.
   - Verified bit-exact across `tools/od128_sim.py` and `web/src/studio/od128_engine.mjs` on 4 scenarios (`0x5A→0xC3`, reprogrammed `0xA5→0x3C`, trigger timeout, echo timeout) + 2 negative controls (130-word over-capacity rejection, illegal reserved-bit `SET` trap to `FAULTED`).

2. **Workload B (`WL_SCI_CASPER_SYNC_ADAPTER`) — Offline Scientific Sensor-Log / CASPER-Style Sync Adapter (`REPRESENTABLE_WITH_HOST_ADAPTER`):**
   - `firmware/casper_sync_frame.asm` (`24/128` words, `18.75%`): trigger-gated `8`-clk `SYNC_STROBE`, `97`-clk `FRAME_VALID` envelope wrapping 16-bit `TX0|TX1` epoch/sub-band header emitted via back-to-back hardware-alternating `SHIFT_BURST` (`6` clks/bit), `4` evenly spaced `SAMPLE_GATE` pulses (`20`-clk cadence), and bounded `ARM_SYNC_IN` timeout alarm — verified bit-exact across Python and Node.js.
   - Paired with `audit_casper_sensor_log()` (`OFFLINE_SYNTHETIC_FIXTURE`), explicitly documenting why multi-epoch timekeeping (`5,000,000` cycles = `100 ms`/epoch > 16-bit `WAIT`), `TX0` reloading, missing-sync detection (`MISSING_SYNC_EPOCH`), and clock-slip auditing (`CLOCK_SLIP_DETECTED`) must live in the host adapter on `v1.0.0`, with fail-closed `SCHEMA_ERROR` negative controls.

3. **Workload C (`WL_BOUNDARY_CONTINUOUS_RING_STAMPER`) — Hard Architectural Boundary Probe (`UNSUPPORTED_BY_V1_ISA`):**
   - Machine-checks continuous autonomous rearming + 32-bit monotonic cycle counter + 16-byte RX ring buffer + non-aborting in-loop `WAIT_PIN` directly against `docs/specs/od128-isa-reference-v1.json` (`4/4` concrete hardware violations) and executes 3 live bit-exact simulator probes (`PROBE_C1` >16-bit `WAIT` overflow, `PROBE_C2` `0xC3000001` T3 `2'b11` fault trap, `PROBE_C3` sticky `HALT` + `ui_in=0xE1` `load_mode=1` forcing `engine_rst_n=0` wipe).

## Extending the Suite (`R2`)

Add a new workload without editing `run_suite.py` or existing workloads by subclassing `WorkloadAdapter` from `experiments.scientific_workloads.registry` and registering it on a `WorkloadRegistry` instance. The registry enforces unique `workload_id`, unique `domain`, unique `distinctness_signature`, zero binary SHA-256 collisions against `G7`/`G8`/registered workloads, valid R1/R4 labels, `<= 128` word capacity, and mandatory negative controls.

## Reproduce

```powershell
.venv\Scripts\python.exe -B experiments\scientific_workloads\run_suite.py --write-evidence
.venv\Scripts\python.exe -B -m pytest -q -o cache_dir=build/pytest_g10 test\test_scientific_workloads.py
```
