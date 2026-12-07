# E0087 — G10 Multi-Domain Scientific/Educational Workloads & R5 `v2` Evolution RFC

- **Status:** `PASS_G10_WORKLOADS_AND_V2_RFC`
- **Decision:** [`D90`](../../docs/decisions/0090-g10-scientific-workloads-and-v2-rfc.md)
- **R5 `v2` Evolution RFC:** [`docs/research/v2-evolution-rfc.md`](../../docs/research/v2-evolution-rfc.md) — Recommendation: **`PROPOSE_BOUNDED_V2_BRANCH`**
- **Frozen `v1.0.0` Production Lock:** `PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM` (`od128-sram`, run `43348171110`, `0` RTL edits)

## Upstream Wave 1 Verification (`G7` / `G8` / `G9`)

| Goal | Handoff State | Receipt Path |
|---|---|---|
| `G7` | `DONE` | `docs/programme/handoffs/G7-status.json` |
| `G8` | `DONE` | `docs/programme/handoffs/G8-status.json` |
| `G9` | `DONE` | `docs/programme/handoffs/G9-status.json` |

## Evaluated Benign Multi-Domain Workloads (`R1` / `R2` / `R4`)

| Workload ID | Domain | R1 Label | Exec Status | Provenance Tier | Words (`<= 128`) | Py↔JS Parity | Checks |
|---|---|---|---|---|---:|---|---|
| `WL_BOUNDARY_CONTINUOUS_RING_STAMPER` | `continuous_autonomous_event_timestamping` | `UNSUPPORTED_BY_V1_ISA` | `FAIL` | `MODEL_SIMULATION` | — | `PROBES BIT-EXACT` | `PASS` |
| `WL_EDU_PULSE_DELAY_BENCH` | `educational_laboratory_timing_bench` | `REPRESENTABLE_ON_V1` | `PASS` | `MODEL_SIMULATION` | `34/128` | `BIT-EXACT` | `PASS` |
| `WL_SCI_CASPER_SYNC_ADAPTER` | `scientific_sensor_sync_telemetry` | `REPRESENTABLE_WITH_HOST_ADAPTER` | `PASS` | `MODEL_SIMULATION` | `24/128` | `BIT-EXACT` | `PASS` |

### Workload A (`WL_EDU_PULSE_DELAY_BENCH`) — Educational Lab Timing Bench (`REPRESENTABLE_ON_V1`)

- **Firmware:** `experiments/scientific_workloads/firmware/edu_pulse_delay_bench.asm` (`34/128` words = `26.56%`, binary SHA-256 `cd739e7a914e58e5...`, `0` warnings, `0` RTL edits)

| Scenario | `TX0` | Captured `RX` | Dead-Time (clks) | `BENCH_STATUS` (clks) | Terminal | Py↔JS Trace SHA-256 |
|---|---|---|---:|---|---|---|
| `nominal_stimulus_and_echo_pass` | `0x5a` | `0xc3` (`valid=1`) | `6` | `[6]` | `HALTED` | `EXACT` (`e8db0851d42cddfb...`) |
| `reprogrammed_challenge_0xa5_rx_0x3c` | `0xa5` | `0x3c` (`valid=1`) | `6` | `[6]` | `HALTED` | `EXACT` (`6efd59e5208799a3...`) |
| `trigger_timeout_fault` | `0x5a` | `0x00` (`valid=0`) | `—` | `[3, 3]` | `HALTED` | `EXACT` (`2ca637765f00bf5f...`) |
| `dut_echo_timeout_fault` | `0x5a` | `0x00` (`valid=0`) | `6` | `[3, 3, 3]` | `HALTED` | `EXACT` (`8775c00842934c59...`) |

### Workload B (`WL_SCI_CASPER_SYNC_ADAPTER`) — CASPER-Style Sync & Sensor-Log Adapter (`REPRESENTABLE_WITH_HOST_ADAPTER`)

- **Firmware:** `experiments/scientific_workloads/firmware/casper_sync_frame.asm` (`24/128` words = `18.75%`, binary SHA-256 `514c054ab9356a0c...`, `0` warnings, `0` RTL edits)

| Firmware Scenario | `TX0` / `TX1` Decoded | `SYNC_STROBE` | `SAMPLE_GATE` (clks) | `EPOCH_STATUS` | Py↔JS Trace SHA-256 |
|---|---|---|---|---|---|
| `nominal_epoch_tx0_0x42_tx1_0xe7` | `0x42` / `0xe7` | `[8]` | `[4, 4, 4, 4]` | `[4]` | `EXACT` (`bd4bb2e9ec2dad10...`) |
| `reprogrammed_epoch_tx0_0x43_tx1_0x99` | `0x43` / `0x99` | `[8]` | `[4, 4, 4, 4]` | `[4]` | `EXACT` (`de84446382b51622...`) |
| `arm_sync_timeout_alarm` | — | `[]` | `[]` | `[10]` | `EXACT` (`a5bfced88ea36bb6...`) |

| Host Sensor-Log Fixture (`OFFLINE_SYNTHETIC_FIXTURE`) | Expected Verdict | Actual Verdict | Max Slip (clks) | Status |
|---|---|---|---:|---|
| `casper_nominal.json` | `SYNC_OK` | `SYNC_OK` | `6` | `PASS` |
| `casper_missing_sync.json` | `MISSING_SYNC_EPOCH` | `MISSING_SYNC_EPOCH` | `0` | `PASS` |
| `casper_clock_slip.json` | `CLOCK_SLIP_DETECTED` | `CLOCK_SLIP_DETECTED` | `415` | `PASS` |

### Workload C (`WL_BOUNDARY_CONTINUOUS_RING_STAMPER`) — Hard Boundary Probe (`UNSUPPORTED_BY_V1_ISA`)

- **ISA Spec Feasibility Audit (`docs/specs/od128-isa-reference-v1.json`):** `feasible_on_v1=False`, `violation_count=4`

| Executable Boundary Probe | Outcome | Status |
|---|---|---|
| `PROBE_C1_WAIT_16BIT_HORIZON_OVERFLOW` | Fail-closed `AssemblyError`: `cycles must be 0..65535, got 100000` | `PASS` |
| `PROBE_C2_WAIT_PIN_2B11_T3_OBSTRUCTION` | Py=`FAULTED`, JS=`FAULTED` @ `pc=0` (`bit_exact=True`) | `PASS` |
| `PROBE_C3_STICKY_HALT_AND_LOAD_MODE_RESET_WIPE` | Sticky HALT edges 2..5; `ui_in=0xE1` reset `pc/out/oe=[0, 0, 0]` (`bit_exact=True`) | `PASS` |

## R5 `v2` Evolution RFC Summary

- **Path:** `docs/research/v2-evolution-rfc.md` (`165` lines, SHA-256 `421b2bc60eac8ef0...`)
- **Formal Recommendation:** **`PROPOSE_BOUNDED_V2_BRANCH`**
- **Required Evidence & Gate Markers Verified:** `15/15`

## Claim Boundary

All on-chip workload results are cycle-exact digital `MODEL_SIMULATION` traces on frozen `v1.0.0` (`od128-sram-v1`, interface `0x22`, `0` RTL edits, 50 MHz flow target). All CASPER-style multi-epoch logs are `OFFLINE_SYNTHETIC_FIXTURE` data with zero live observatory or hardware connections. Fabricated 130 nm IHP silicon, physical sensor/analog tests, and proposed post-submission `v2` hardware deltas (`0x23`) remain `NOT_EVALUATED`.
