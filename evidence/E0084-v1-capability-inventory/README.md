# E0084 — `G7` Versioned `v1.0.0` Capability Inventory & Immutability Audit

Generated deterministically via `python tools/audit_v1_inventory.py --write-evidence` -> **`PASS_G7_V1_CAPABILITY_INVENTORY`**.

## 1. Frozen `v1.0.0` Hardware & Git Tag Immutability

| Check | Verified Result |
|---|---|
| `v1.0.0` tag object (`git rev-parse v1.0.0`) | `d4c6f101c38001aecdbaaf76b741616693570f0f` |
| `v1.0.0` tagged commit (`git rev-parse v1.0.0^{commit}`) | `9ed293edfa8f4121d50b93b861c76d496788db1b` |
| Frozen silicon producer commit (`E0047`) | `45c55f7cd95db2a883b0ffb5e864decd62d53601` |
| Production lock (`tools/production_sram.py`) | `PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM` (`20/20` files, run `43348171110`) |
| Submitted CMOS5L netlist SHA-256 | `2a0304aebbb2c9a287cc16ac0e61221116c4f2001420baa7df9c0ab1f035cd2e` |
| Pinned `E0045`–`E0083` manifests verified | `42` (including `16/16` exact `E0083` parity) |
| Pinned release & governance files verified | `6` |

## 2. R1 Workload Classification Summary (Zero Double-Counting)

| R1 Label | Count |
|---|---:|
| `REPRESENTABLE_ON_V1` | `11` |
| `REPRESENTABLE_WITH_HOST_ADAPTER` | `3` |
| `UNSUPPORTED_BY_V1_ISA` | `6` |
| `INCONCLUSIVE` | `1` |

- **Qualified `v1.0.0` protocol/waveform families:** `12` (`0` RTL delta, max `126/128` words)
- **Bounded `E0070` event profiles verified:** `detector, feed_fixture`
- **Re-assembled/re-compiled program binaries verified against SHA-256:** `27`

## 3. R4 Provenance Separation & Mandatory `NOT_EVALUATED` Boundaries

| Mandatory Unverified Boundary | Recorded Execution Status |
|---|---|
| `fabricated_silicon` | `NOT_EVALUATED` |
| `flight_qualification` | `NOT_EVALUATED` |
| `radiation_tolerance` | `NOT_EVALUATED` |
| `field_accuracy` | `NOT_EVALUATED` |
| `owner_teachback_g6` | `NOT_EVALUATED` |

- Owner teach-back `M0` fluency gate in `docs/learning/progress.json`: `PENDING`.

## 4. Pinned Evidence Manifest Chain (`E0045`–`E0083`)

| ID | Provenance Tier | Path | SHA-256 (prefix) | Status |
|---|---|---|---|---|
| `E0045` | `POST_ROUTE_SIGNOFF` | `evidence/E0045-g2-sram-qualification/completion-audit.json` | `9855bf1508b6676a...` | `PASS_G2_COMPLETION_REQUIREMENTS` |
| `E0045_ci` | `POST_ROUTE_SIGNOFF` | `evidence/E0045-g2-sram-qualification/ci-94a3082/result.json` | `af34f8debf369346...` | `PASS_ALL_SRAM_OFFICIAL_PHYSICAL_GATES` |
| `E0046` | `MODEL_SIMULATION` | `evidence/E0046-program-toolchain/completion-audit.json` | `d17750ab036baabd...` | `PASS_G3_COMPLETION_REQUIREMENTS` |
| `E0047` | `POST_ROUTE_SIGNOFF` | `evidence/E0047-g4-submission-candidate/completion-audit.json` | `20cc83f06890f5dd...` | `PASS_G4_COMPLETION_REQUIREMENTS` |
| `E0048` | `MODEL_SIMULATION` | `evidence/E0048-waveform-replay/completion-audit.json` | `0ab00d38084b92d6...` | `PASS_G5_COMPLETION_REQUIREMENTS` |
| `E0049` | `MODEL_SIMULATION` | `evidence/E0049-review-council/onewire/result.json` | `16982eafbb1c6b3c...` | `VERIFIED` |
| `E0050` | `MODEL_SIMULATION` | `evidence/E0050-powered-cold-loader/netlist-qualification.json` | `da47a750f44ce04a...` | `PASS` |
| `E0051` | `FPGA_SURROGATE` | `evidence/E0051-fabricfox-uart/result.json` | `8b416feab6c021d2...` | `PASS_FPGA_REHEARSAL` |
| `E0052` | `FPGA_SURROGATE` | `evidence/E0052-remote-uart/board-1/result.json` | `299cb22c208fff67...` | `PASS_REMOTE_UART_DIGITAL` |
| `E0052_b4` | `FPGA_SURROGATE` | `evidence/E0052-remote-uart/board-4/result.json` | `1d3d9c518e2a24f5...` | `PASS_REMOTE_UART_DIGITAL` |
| `E0053` | `FPGA_SURROGATE` | `evidence/E0053-uart-baud-offsets/README.md` | `e856a315428b2a4e...` | `VERIFIED` |
| `E0054` | `FPGA_SURROGATE` | `evidence/E0054-separate-oscillators/isolated-a.json` | `fc14c62c798f978b...` | `PASS_OSCILLATOR_BUILD` |
| `E0055` | `MODEL_SIMULATION` | `evidence/E0055-spi-target-comparison/summary.json` | `bfc20c7591990abe...` | `VERIFIED` |
| `E0056` | `MODEL_SIMULATION` | `evidence/E0056-spi-target-watchdog/manifest.json` | `27cf9d0e548c8b7f...` | `VERIFIED` |
| `E0057` | `FPGA_SURROGATE` | `evidence/E0057-remote-spi/summary.json` | `1be2bfe96adbf9c5...` | `VERIFIED` |
| `E0058` | `MODEL_SIMULATION` | `evidence/E0058-i2c-guard/manifest.json` | `db464353ae51bd43...` | `VERIFIED` |
| `E0059` | `FPGA_SURROGATE` | `evidence/E0059-remote-i2c/manifest.json` | `dc307bf655929a1f...` | `VERIFIED` |
| `E0060` | `FPGA_SURROGATE` | `evidence/E0060-i2c-receiver/manifest.json` | `41f323d22261ad95...` | `VERIFIED` |
| `E0061` | `FPGA_SURROGATE` | `evidence/E0061-onewire-board-controls/manifest.json` | `4091e6328272202a...` | `VERIFIED` |
| `E0062` | `FPGA_SURROGATE` | `evidence/E0062-onewire-peer/manifest.json` | `b067649fab97bd34...` | `VERIFIED` |
| `E0063` | `FPGA_SURROGATE` | `evidence/E0063-local-breakout/manifest.json` | `797f2ce0c8b6dfae...` | `VERIFIED` |
| `E0064` | `FPGA_SURROGATE` | `evidence/E0064-i2c-target-stretch/manifest.json` | `a3396a71aa8f9d41...` | `VERIFIED` |
| `E0065` | `FPGA_SURROGATE` | `evidence/E0065-spi-branch-bias/manifest.json` | `8872a401ea8e7160...` | `VERIFIED` |
| `E0066` | `FPGA_SURROGATE` | `evidence/E0066-pico-sensor-reference/manifest.json` | `abc7d129e73c5e05...` | `VERIFIED` |
| `E0067` | `OFFLINE_SYNTHETIC_FIXTURE` | `evidence/E0067-probe-loading/README.md` | `fa0bb9aa5499f1fb...` | `VERIFIED` |
| `E0068` | `MODEL_SIMULATION` | `evidence/E0068-protocol-versatility-pack/result.json` | `e3973e0810802025...` | `PASS_PATH1_RTL_AND_SUBMITTED_NETLIST` |
| `E0069` | `OFFLINE_SYNTHETIC_FIXTURE` | `evidence/E0069-spi-test-selection/result.json` | `af5434e9b8a84a59...` | `VERIFIED` |
| `E0070` | `MODEL_SIMULATION` | `evidence/E0070-event-program/report.json` | `a00542223467cf52...` | `VERIFIED` |
| `E0071` | `MODEL_SIMULATION` | `evidence/E0071-manchester-cdr/result.json` | `ae60479d676e05df...` | `PASS_MANCHESTER_RTL_AND_SUBMITTED_NETLIST` |
| `E0072` | `POST_ROUTE_SIGNOFF` | `evidence/E0072-isa-pareto-ablation/pareto_report.json` | `e04798b0ee5639a7...` | `PASS_MATCHED_CMOS5L_ISA_PARETO` |
| `E0073` | `MODEL_SIMULATION` | `evidence/E0073-full-isa-sim-and-formal/result.json` | `92c22e4577a0e04a...` | `PASS_FULL_ISA_SIM_DIFF_AND_FORMAL` |
| `E0074` | `POST_ROUTE_SIGNOFF` | `evidence/E0074-postroute-silicon-characterization/result.json` | `6f8459635076aaf8...` | `VERIFIED` |
| `E0075` | `POST_ROUTE_SIGNOFF` | `evidence/E0075-routed-cmos5l-pareto/result.json` | `9cdbfd2eed176900...` | `VERIFIED` |
| `E0075_gl` | `MODEL_SIMULATION` | `evidence/E0075-routed-cmos5l-pareto/gl_verification.json` | `8f8c902171bdd988...` | `PASS_ROUTED_GATE_LEVEL_NETLIST_VERIFICATION` |
| `E0076` | `MODEL_SIMULATION` | `evidence/E0076-z3-temporal-compiler/result.json` | `c86c9ffdb1a3d96f...` | `PASS_Z3_TEMPORAL_COMPILER_AND_RTL` |
| `E0077` | `POST_ROUTE_SIGNOFF` | `evidence/E0077-formal-rtl-to-routed-eqy/result.json` | `2b1ad4b1fa3a4b3a...` | `PASS_FORMAL_RTL_TO_ROUTED_EQUIVALENCE` |
| `E0078` | `POST_ROUTE_SIGNOFF` | `evidence/E0078-gds-spice-spef-sdf-audit/result.json` | `e880ee60b800bda0...` | `PASS_E0078_LOWER_LEVEL_PHYSICAL_AUDIT` |
| `E0079` | `POST_ROUTE_SIGNOFF` | `evidence/E0079-pdn-ir-drop-and-em-signoff/result.json` | `80f79530fa17782a...` | `PASS_E0079_PDN_IR_AND_EM_SIGNOFF` |
| `E0080` | `POST_ROUTE_SIGNOFF` | `evidence/E0080-cts-ocv-si-antenna-signoff/result.json` | `5d625f370066c9bc...` | `PASS_E0080_CTS_OCV_SI_SIGNOFF` |
| `E0081` | `POST_ROUTE_SIGNOFF` | `evidence/E0081-cmp-density-critpath-sdf-drc/result.json` | `8009a19942c43f51...` | `PASS_E0081_CMP_CRITPATH_DRC_SIGNOFF` |
| `E0082` | `MODEL_SIMULATION` | `evidence/E0082-v1-audio-lighting-protocols/result.json` | `f9cea18c8511574a...` | `PASS_E0082_I2S_AND_DMX512_QUALIFIED` |
| `E0083` | `OFFLINE_SYNTHETIC_FIXTURE` | `evidence/E0083-v1-release-readiness-audit/result.json` | `6e54c9d511875331...` | `PASS_V1_RELEASE_READINESS_AUDIT` |

## Claim Boundary

E0084 freezes and verifies the machine-checkable `v1.0.0` capability inventory (`docs/research/v1-capability-inventory.json`) and historical evidence immutability. It adds zero RTL changes and makes no fabricated silicon, flight, radiation, field-accuracy, or owner teach-back (`G6`) claims.
