# Verification of the production candidate (`od128-sram-v1`, `v1.0.0`)

> **This page describes the earlier 0x22 chip.** The entry is now interface `0x24`. Its own checks are in the [experiment README](../experiments/two_channel/README.md#checks). [What it adds](specs/two-channel.md) · [run the 0x22 checks](../reference/0x22/README.md)

Updated **2026-12-07**. The production target is the frozen **od128-sram-v1** core (interface **`0x22`**, physical source [`45c55f7`](https://github.com/KG-khangelani/protocol-emulator-asic/tree/45c55f7cd95db2a883b0ffb5e864decd62d53601), `8x4` IHP 130 nm `SG13CMOS5L`). [The production guard](../tools/production_sram.py) cryptographically locks all twenty physical inputs to [G2's qualification](../evidence/E0045-g2-sram-qualification/README.md) and [G4's twice-reproduced official builds](../evidence/E0047-g4-submission-candidate/README.md).

Rather than relying on green test counts alone, verification is structured across **six complementary, falsification-first layers** — **formal verification**, **constrained-random differential fuzzing & coverage closure**, **automated 3-layer RTL mutation testing**, **multi-backend protocol oracles & 3-corner timed SDF / physical signoff**, **live physical FPGA surrogates**, and **AI-assisted audit controls & one-command replay**. Interactive results and live RTL bug injection are inspectable in the [React 19 Silicon Studio (Verification & DV tab)](https://kg-khangelani.github.io/protocol-emulator-asic/studio/).

---

## Six-pillar verification scorecard

| Pillar | What was verified & retained evidence | Key measured metric | Honest boundary |
|---|---|---|---|
| **1. Formal verification & impossibility proofs** | SymbiYosys v0.67 + Z3 4.15.5 unbounded k-induction on all 5 production modules (`7/7` active proofs + T1/T2/T3 & Abort-Coupling Obstruction across all 65,536 timeouts + 5 covers + caught mutant, [E0073](../evidence/E0073-full-isa-sim-and-formal/README.md)); Yosys 0.67 formal **RTL↔placed-and-routed CMOS5L equivalence** across all 3 routed chips + caught single-gate `inv_1→buf_1` mutant ([E0077](../evidence/E0077-formal-rtl-to-routed-eqy/README.md)); Z3 SMT timing feasibility & impossibility proofs ([E0076](../evidence/E0076-z3-temporal-compiler/README.md)). | `7/7` SBY proofs; **`532/532`** (`v0.1.0`), `516/516` (`od128-min`), `532/532` (`council 2'b11`) proven equivalent (`0` unproven); WS2812B min clock `5.00 MHz`; 10 Mbit/s Manchester UNSAT `< 100 MHz` for the modeled one-pin program form only. | Digital cycle-accurate equivalence with vendor SRAM treated as matched blackbox; not analog timing or silicon certification. |
| **2. Constrained-random fuzzing, Verilator RTL coverage & covergroups** | Seeded adversarial external-bus & full-ISA differential fuzzer (`240` randomized full-ISA programs + `40` adversarial protocol/peer stress scenarios across I²C stretching/timeout, SPI mid-bit CS aborts/stalls, UART phase jitter/bad stops, Manchester `H=21..29` drift/violations, PS/2 stalls) compiled with Verilator 5.051 `--coverage-line --coverage-toggle --coverage-expr` ([E0090](../evidence/E0090-verilator-coverage-and-bus-fuzzer/README.md)); 3-backend differential fuzzing across Icarus, Verilator & submitted netlist ([E0073](../evidence/E0073-full-isa-sim-and-formal/README.md)); Sail-style [od128-isa-reference-v1.json](specs/od128-isa-reference-v1.json) 3-way conformance ([E0086](../evidence/E0086-comparative-programmable-io/README.md)). | **`282,271` Verilator↔Python edges (`0` mismatches)**; **`63/63` (`100.00%`)** functional covergroup bins; Verilator `src/*.v`: **`95.71%` Line**, **`98.31%` Branch**, **`99.78%` Toggle**, **`94.69%` MC/DC Expr** (`0` unexplained reachable gaps); `30,053` Icarus/Verilator + `9,087` netlist fuzz edges (`0` mismatches). | Digital RTL/behavioral coverage (`RM_IHPSG13` BIST pins tied off, reported separately); does not model analog electricals. |
| **3. Automated 3-layer RTL mutation kill matrix** | `30` realistic hand-audited RTL mutants injected into isolated temporary copies of all 5 frozen `src/*.v` modules (zero edits to `src/`), scored independently against Layer 1 (Directed Protocol/Loader, `26,046` vectors), Layer 2 (40-seed fuzzer, `8,951` vectors), and Layer 3 (SymbiYosys + Z3 formal `7/7` suite) ([E0089](../evidence/E0089-rtl-mutation-kill-matrix/README.md), [D92](decisions/0092-rtl-mutation-kill-matrix.md)), plus 6 live browser-injectable faults in Silicon Studio ([D94](decisions/0094-studio-verification-and-fault-injection-lab.md)). | **`30/30` (`100.00%`) union kill rate** (`0` survivors): L1 `29/30` (`96.67%`), L2 `28/30` (`93.33%`), L3 Formal `24/30` (`80.00%`); proves non-redundant 3-layer complementarity (e.g., `M27` masked at public pins and caught solely by formal). | Measures defect-detection power on 30 representative single-site logic bugs; cannot prove absence of arbitrary unmodeled physical faults. |
| **4. Multi-backend protocols, 3-corner timed SDF & physical signoff** | **12 zero-RTL protocol/waveform families** verified byte-for-byte identical across Icarus RTL, Verilator RTL, and the submitted `v0.1.0` CMOS5L gate-level netlist (`2a0304ae...`) ([E0045](../evidence/E0045-g2-sram-qualification/README.md)–[E0048](../evidence/E0048-waveform-replay/README.md), [E0068](../evidence/E0068-protocol-versatility-pack/README.md), [E0071](../evidence/E0071-manchester-cdr/README.md), [E0082](../evidence/E0082-v1-audio-lighting-protocols/README.md)); **3-corner timed SDF simulation (`Icarus -gspecify`)** ([E0078](../evidence/E0078-gds-spice-spef-sdf-audit/README.md), [E0081](../evidence/E0081-cmp-density-critpath-sdf-drc/README.md)); 3-corner OpenSTA `Fmax` ([E0074](../evidence/E0074-postroute-silicon-characterization/README.md)); full-flow routed 130 nm Pareto ablations ([E0075](../evidence/E0075-routed-cmos5l-pareto/README.md)); Magic SPICE/SPEF (`265,850` MOSFETs, `38.76 pF`, [E0078](../evidence/E0078-gds-spice-spef-sdf-audit/README.md)); OpenROAD `PDNSim` + 75%-severed-bridge ablation ([E0079](../evidence/E0079-pdn-ir-drop-and-em-signoff/README.md)); CTS skew & symmetric OCV cliffs ([E0080](../evidence/E0080-cts-ocv-si-antenna-signoff/README.md)); 2D CMP & 3-chip official 327-rule IHP KLayout DRC ([E0081](../evidence/E0081-cmp-density-critpath-sdf-drc/README.md)); two clean G4 official builds ([E0047](../evidence/E0047-g4-submission-candidate/README.md)). | `12` zero-RTL families; Slow/Typ/Fast `Fmax` `69.42 / 89.98 / 98.94 MHz`; pure clock-launched critpath SDF `12.20 / 7.24 / 4.52 ns`; `0` KLayout DRC across `327` rules on `3/3` chips; `0` Netgen LVS; `1.499 mV` 100%-surge IR drop (`+24.7%` penalty when 75% SRAM bridges severed); OCV cliffs `±13.08%` Hold / `±42.24%` Setup. | Post-route EDA signoff models (`Icarus -gspecify` models cell/SRAM `IOPATH` without `$setup`/`$hold`; OpenSTA is authoritative STA). **Fabricated 130 nm silicon: `NOT_EVALUATED`.** |
| **5. Live physical FPGA surrogates** | Public Welland FabricFox iCE40UP5K + RP2350 boards at routed 12.5 MHz: UART (exact rate, ±2% offsets, independent HFOSC/crystal clocks), scaled 126-word SPI target abort/stall recovery, native I²C reads/clock-stretching/4.00016 ms timeout, and 12 1-Wire 17-slot peer exchanges ([E0051](../evidence/E0051-fabricfox-uart/README.md)–[E0054](../evidence/E0054-separate-oscillators/README.md), [E0057](../evidence/E0057-remote-spi/README.md), [E0060](../evidence/E0060-i2c-receiver/README.md)–[E0066](../evidence/E0066-pico-sensor-reference/README.md)). | Live physical clocked execution across 4 protocols + retained board failures & probe-loading analysis ([E0067](../evidence/E0067-probe-loading/README.md)). | Validates live hardware execution on an iCE40UP5K FPGA surrogate; does **not** characterize IHP 130 nm pad turnoff or analog margins (deferred under [D69](decisions/0069-prioritize-submission-readiness-and-live-demo.md)). |
| **6. AI-assisted verification, tamper controls & CI** | Candid AI-use account ([ai-use.md](ai-use.md)); mandatory tamper/corruption/mutant negative controls across `E0045`–`E0090`; dual-language clean-room portability checks (`Python` ↔ `Node.js`, [E0085](../evidence/E0085-astronomy-timestamp-demo/README.md), [E0086](../evidence/E0086-comparative-programmable-io/README.md)); one-command judge verifiers ([verify_v1_release.py](../tools/verify_v1_release.py) / [E0083](../evidence/E0083-v1-release-readiness-audit/README.md), [verify_research_programme.py](../tools/verify_research_programme.py) / [E0088](../evidence/E0088-programmability-research-report/README.md)); 12-job reusable Linux TeamCity DAG ([.teamcity.yml](../.teamcity.yml), [teamcity.md](teamcity.md)). | Real defects caught by independent checks (`E0071` Atlas `SET` bit-swap, `E0075` PnR sign-inversion, `E0081` half-cycle SDF artifact, `ffed48c` Linux LF/CRLF hash drift); `11/11` `v1.0.0` audit gates + `78` TeamCity Linux pytest cases passing. | Automated separation reduces shared-bug risk but is not external human certification. Owner teach-back (`G6`) remains `PENDING` in [progress.json](learning/progress.json). |

---

## Why all three DV layers matter (proven by `E0089` & `E0090`)

The automated 30-mutant campaign ([E0089](../evidence/E0089-rtl-mutation-kill-matrix/README.md)) proves empirically why neither simulation nor formal alone is sufficient:

- **Formal catches bugs invisible at public pins (`1/30` formal-only kill):** Mutant `M27` (`sync_rst_n_clear_omitted` in `src/m1_input_sync.v`) survives both directed protocol tests (`L1`) and 40-seed fuzzing (`L2`) because `m1_program_store`'s reset sequence forces at least two `rst_n=1` edges that flush both synchronizer flip-flops before any instruction can sample inputs. Unit-level SymbiYosys + Z3 (`formal/m1_input_sync.sby`) catches it immediately.
- **Directed boundary tests catch prologue-masked bugs (`1/30` fuzzer blind spot):** Mutant `M17` (`word_zero_shadow_bypassed` in `src/m1_program_store.v`) is masked in `L2` by the 2-cycle flush prologue prefetching SRAM word 0, but killed immediately by `L1`'s zero-flush startup test and `L3` formal (`sram_store_formal`).
- **Simulation catches behaviors outside scoped formal proofs (`6/30` sim-only kills):** Mutants `M01` (`WAIT` countdown), `M04` (`SET` `value`/`oe` swap), `M12` (`SHIFT_BURST` 7-bit truncation), `M14` (`SAMPLE` RX latch), `M15` (reserved `SET` bits), and `M16` (`HALT` stickiness) survive the scoped active engine formal properties (`L3`) and are all caught by both `L1` and `L2`.
- **RTL coverage closure (`E0090`) proves the 282,271-edge Verilator corpus leaves zero unexplained reachable gaps:** Every one of the 23 uncovered points across `src/*.v` maps to a structurally unreachable or tied-off construct (6 hardwired-zero `byte_shift[2:0]` toggles, 2 exhaustive 2-bit `case default` arms, 2 `read_address == pc` lockstep points, 6 points that need the frozen `COMPACT_PHASE=1'b1` to be 0, 4 defensive dead-guard points inside `shift_period == 1`, and 3 that need `pc` beyond the 128-word store). The lockstep, dead-guard and 128-word invariants are proven by [k-induction with failing controls](../experiments/dv_coverage_fuzzer/prove_unreachable.py).

---

## Independent observations and deliberate failures

Protocol oracles check externally visible frames, bus edges, directions, ownership, timing and results without using the DUT's internal PC to invent the expected wire trace. UART checks framing and bounded host delivery. SPI checks every mode/order under its declared input-hold envelope. I2C checks resolved SCL/SDA, open-drain ownership, ACK/NACK, stretching and cleanup. Both simulators reproduce 1,052 SPI, 1,160 I2C, four boundary and 36 abort records from the frozen contracts, plus the 64 positive/negative public-pin cases across WS2812B, JTAG TAP, PS/2 RX, Manchester TX/CDR RX, I²S stereo audio, and DMX512-A (`E0068`, `E0071`, `E0082`).

Every evidence suite pairs positive qualification with deliberate fail-closed negative controls:
- Changed UART timing, bad framing, edge-only SPI input, changed sample delay, active-high I2C drive, wrong timeout, Manchester pad contention, PS/2 clock stall, and interface/readback mismatches must be rejected (`E0045`–`E0082`).
- Evidence auditors reject tampered SHA-256 digests, unfinished workflows, changed submitted netlists, rehashed power-port counts, forged `G7`–`G11` handoffs, and unearned `FABRICATED_SILICON` or `G6` promotions (`E0045`, `E0047`, `E0048`, `E0084`–`E0090`).
- Physical and formal negative controls include the single-gate `_3780_` `inv_1→buf_1` netlist mutant (`E0077`), severing 75% (`108/144`) of the custom Metal4 SRAM bridges to measure the causal `+24.7%` IR-drop penalty (`E0079`), the Verilator 1-bit edge-flip negative control (`E0090`), and all 30 RTL mutants (`E0089`).

The separate `GL_TEST`-shaped harness smoke test compiles **RTL** with direct engine access absent and emits its own FST/JUnit; it is never counted as actual-netlist evidence. "Independent" describes separately constructed expectations and tool implementations (for example Python vs. Node.js clean-room readers, Icarus vs. Verilator vs. OpenSTA vs. KLayout), not external human certification; see [ai-use.md](ai-use.md).

---

## Physical acceptance and clean reproduction

The frozen flow retains 85 configured stage entries (80 upstream + 5 SRAM integration entries). Two independent clean official runs ([E0047](../evidence/E0047-g4-submission-candidate/README.md), runs `43543626249` and `43543629839`) at `45c55f7cd95db2a883b0ffb5e864decd62d53601` pass GDS, 10 official prechecks, and 18 actual-netlist public groups with identical netlists, timing (`+5.595886 / +0.120791 ns` setup/hold at 20 ns), area (`61,294.1 µm²` routed stdcells + `256×32` SRAM macro), and geometry (differing only in 764 bytes of BGNLIB/BGNSTR timestamps across 995,697 GDS records).

Subsequent signoff audits (`E0074`–`E0081`) re-verified the exact final post-route/post-fill ODB (`27.48 MB`), `6.28 MB` SPEF, `10.04 MB` GDS, and 3-corner SDFs using OpenSTA 2.7.0, OpenROAD `PDNSim`, KLayout 0.30.12 (`ihp-sg13cmos5l.drc`, 327 rules, `0` violations across `v0.1.0`, `od128-min`, and `council 2'b11`), Magic SPICE extraction, Netgen LVS, Yosys formal EQY, and Icarus `-gspecify`. The fast model combines `-40 °C` standard cells with `-55 °C` SRAM; this mixed-temperature library boundary remains explicit.

---

## One-command & workbench reproduction

### Fast host-only judge verification (zero Docker required, ~20–35 s)

First run the [setup commands in the README](../README.md#run-the-judge-audit): the audit needs `requirements-judge.txt` (including Z3), Node.js and a built `web/dist`.

```powershell
# 1. Complete v1.0.0 release-readiness audit (20 locked inputs, 16 manifests, Python/JS/Atlas/Pages/Studio UI)
.venv\Scripts\python.exe -B tools\verify_v1_release.py --with-browser

# 2. Complete G7-G11 programmability research programme audit (DAG, handoffs, live runners, 53 pytest tests)
.venv\Scripts\python.exe -B tools\verify_research_programme.py --require-g11-done

# 3. Host audits & negative controls for E0089 (30-mutant kill matrix) and E0090 (Verilator coverage + 282k-edge fuzzer)
.venv\Scripts\python.exe -B -m pytest -q test\test_rtl_mutation.py test\test_dv_coverage_fuzzer.py
```

### Full Docker EDA reproduction (Icarus, Verilator, SymbiYosys + Z3, Yosys)

```powershell
# Core locked workbench checks (doctor, lint, Icarus, Verilator, formal, synthesis, examples)
.\tools\workbench.ps1 All
.\tools\workbench.ps1 Evidence
.\tools\workbench.ps1 ProgramTest

# Re-run full 30-mutant 3-layer RTL mutation campaign (~2.5 min)
docker run --rm --pull=never --network=none -v "${PWD}:/work" -w /work protocol-emulator-asic-workbench:2026-07-29 `
  python3 -B experiments/rtl_mutation/run_mutation_audit.py --build-dir build/rtl_mutation_replay --workers 6

# Re-run full Verilator 5.051 line/branch/toggle/expr coverage + 282,271-edge bus fuzzer (~14 s)
docker run --rm --pull=never --network=none -v "${PWD}:/work" -w /work protocol-emulator-asic-workbench:2026-07-29 `
  python3 -B experiments/dv_coverage_fuzzer/run_dv_coverage.py --build-dir build/dv_coverage_replay
```

The Linux equivalents are `./tools/workbench.sh All`, `Evidence`, and `ProgramTest`. See [toolchain.md](toolchain.md) and [teamcity.md](teamcity.md) for physical replay and CI job details.

---

## Historical failures & explicit unresolved boundaries

Every rejected candidate and failure remains retained rather than rewritten: G1 timed-GPIO P fanout failure ([E0031](../evidence/E0031-8x4-physical-comparison/README.md)), register-backed store placement/routing failures ([E0036](../evidence/E0036-g2-store-and-ci/README.md)–[E0041](../evidence/E0041-clock-routing-diagnostic/README.md)), early SRAM DRC/power-port rejections ([E0043](../evidence/E0043-sram-physical-integration/README.md)), `council 2'b11` PnR sign-inversion (`-0.82%` mapped → `+5.28%` routed stdcells, [E0075](../evidence/E0075-routed-cmos5l-pareto/README.md)), and scoped inconclusive attempts ([E0024](../evidence/E0024-mode0-pin-envelope/README.md), [E0028](../evidence/E0028-held-program-induction/README.md)).

Analog pad rise/fall behavior, metastability/MTBF, dynamic `L·di/dt` package droop, AOCV/POCV crosstalk, calibrated physical bus turnoff on IHP pads, live observatory/flight/radiation accuracy, and **fabricated 130 nm silicon observations** remain `NOT_EVALUATED`. Owner teach-back (`G6`) remains `PENDING` until completed directly by the owner.
