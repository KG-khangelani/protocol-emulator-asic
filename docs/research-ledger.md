# Research ledger

## 26 December 2026 · Protocol hardware in the entry

[Specification](specs/two-channel.md) · [Results](../experiments/two_channel/README.md) · [D136](decisions/0136-switch-the-entry-to-0x24.md)

- **Decided.** The entry is no longer the smallest engine. Low-speed USB and 10 Mbit/s Ethernet were out of reach of
  the 0x22 programs, so each channel has a configurable serial unit beside the timing engine. It does the bit rules,
  clock recovery, stuffing and CRC. Programs still decide what a frame means.
- **Supported in simulation.** One chip runs a USB device and full-duplex Ethernet at the same time, and a CAN node at
  1 Mbit/s. All 0x22 programs keep their timing in clock cycles, by proof.
- **Not tested.** Silicon, 0x24 on a board, and real USB, Ethernet or CAN equipment.
- **Naming.** The `v2` in the notes below is an earlier proposal. It was not built. The chips after 0x22 are 0x23, with one
  serial unit, and 0x24, with two channels.


## 20 December 2026 · Resident firmware and its limits

[Report and executable examples](reports/resident-io-frontier.md) · [Goals](goals.md) · [Evidence index](../evidence/README.md)

- **Supported.** On the production interface a 126-word program makes
  a nine-bit serial decision, keeps the chosen TX path through interruptions
  and rearms after SPI. [E0104](../evidence/E0104-serial-spi/README.md)
  checked 1,024 parity services in sequence. A bad stop left stale RX
  visible. Consume the bridge result on its DONE pulse.
- **Falsified as a general exclusion.** The timeout jump in E0073 T3
  clears shift state. [E0091](../evidence/E0091-resident-io/README.md)
  keeps successful clock waits on fall-through and takes that jump
  only on failure. W20 therefore needs a specific clock contract.
  Narrow W17 to sustained data retention and concurrency. Resident
  event handling, repeated classification and one pending reply fit.
- **Exact under the named contract.** [E0099](../evidence/E0099-subset-frontier/README.md)
  and [E0100](../evidence/E0100-spi-aperture/README.md) classify all
  512 v1 masks for independent 15/16-tick SPI halves. The minimum
  changes at the third uncertain input tick. At K = 29 the stationary
  release deadline is at least 22 synchronized samples and the
  [128-word witness](../evidence/E0103-spi-deadline/README.md) attains it.
- **Exact versus sampled SPI.** [E0112](../evidence/E0112-spi-window/README.md)
  fixes MOSI validity from the start of each bit. With a prescribed
  update at +4, two consecutive high widths from 15 are possible on
  v1 and three on E0072. For the six-tick sampling window, v1 reaches
  15–22 on each half with four classes and 15–23 with five. The
  original 88-word experimental image lost a fresh request after an
  interrupted last fall at width 66. Its replacement covers 7–81
  under the same failure policy. Sampling maxima remain open.
- **Held reply.** With the reply driven from synchronized low age 2
  through the high half, [E0113](../evidence/E0113-spi-ceiling/README.md)
  establishes a maximum of 81 independent choices per half across
  the two decoders. E0072 attains 7–87 with five classes, the minimum
  at that interval. The v1 requirement exceeds 128 addresses. A
  105-word alternative handles 7–88 on legal input and misses the
  stationary deadline on both levels. The v1 maximum remains open.
- **Measured.** The corrected [route reader](../evidence/E0092-routed-controls/README.md)
  finds electrical violations on both E0075 alternatives. [E0096](../evidence/E0096-repaired-routes/README.md)
  repairs them. [E0098](../evidence/E0098-four-opcode-route/README.md)
  and [E0108](../evidence/E0108-constant-state/README.md) reverse the
  ranking of the two minimal SPI designs after removal of proved
  constant bits. [E0114](../evidence/E0114-held-route/README.md)
  reduces the preserving engine by 17.53% in standard cells and
  9.95% with SRAM. Both staged RTL and routed gates matched 1,456,981
  edges including deliberate failures. The 8×4 outline never changes.
- **Confirmed.** The E0072 seven-class I²C read can sample one clock
  after SCL falls. [E0115](../evidence/E0115-seven-i2c/README.md)
  proves the receive rewrite and checks all 1,160 historical cases
  on RTL and repaired gates. The next SDA change cannot reach the
  engine before fall + 3 in the digital model. Adding two clocks
  of sample delay corrupts a legal byte while the wire stays correct.
- **Qualified.** The E0072 seven-class UART example decodes correctly
  but fails the G2 waveform. [E0116](../evidence/E0116-seven-serial/README.md)
  repairs TX wire timing and proves one extra tick is necessary for
  its dummy RX commit. On receive, moving the first sample or enabling
  the dummy pin one tick earlier preserves both raw deadlines. The
  same implementation reproduces all 1,052 archived SPI traces.
- **Exact for the pair.** Without WAIT or LOOP, the 434-step training
  workload requires at least 20N + 13 addresses under the 128-word
  hypothesis. [E0117](../evidence/E0117-uart-training/README.md)
  reaches this limit for N = 0…5. At six or sixteen training bytes
  both operations are required. For the sixteen-byte case together
  with last-tick SPI, exactly four of the 512 masks suffice. Their
  common seven-family subset also suffices.
- **Storage trade.** [E0118](../evidence/E0118-dense-store/README.md)
  proves the 255-word loader on two isolated designs. Replacing
  the word-valid bitmap with a count imposes an order on first
  writes. All 255 words execute. Both RTL simulators detect stale
  lanes, high-bit aliasing, early reactivation and an incorrect
  entry word. A1 raises the last feasible training count from five
  to twelve under the WAIT or LOOP omission.
- **Measured in matched layouts.** [E0119](../evidence/E0119-dense-route/README.md)
  recovers 118 flip-flops on both controllers, including all added
  bank and control state. Both first routes failed electrical checks.
  After repair, gate replay and physical audits, the respective cell
  savings including SRAM are 8.88% and 9.93% at the original outline.
  A1 and A2 keep the ordered first-write restriction from G46.
- **Constructive.** [E0120](../evidence/E0120-byte-reply/README.md)
  fits any 256-entry binary command map and the complete SPI retry
  service into 250 words on A1 and A2 with stable, aligned cells.
  Reading only at centers costs at least 265 words for one table
  in a more restrictive layout. On both designs, 532 off-center
  disturbances changed the reply with READY still on time.
- **Sample instant matters.** Under [D123](decisions/0123-test-a-timed-choice.md),
  a new two-target choice keeps A2's declared state count and
  requires the input on just the final clock. [E0121](../evidence/E0121-timed-choice/README.md)
  fits any nine-bit binary function with both services in 237 words
  and fixes every off-center failure on the matched byte sweep.
  Arbitrary off-center values were checked by induction for two images.
  A separate 27-word program classifies nine samples from four pins
  every 630 clocks. [G50](../evidence/E0122-choice-route/README.md)
  measured an extra 2,405.9 µm² of standard cells and 40,376 µm of
  routed wire over A2. That includes 35 buffers on A3 after the
  first layout failed slew, fanout and capacitance checks.
- **Exact for the layout.** [E0123](../evidence/E0123-center-layout/README.md)
  prices a center-only A2 program using one test per sensitive
  residual and shared delays. A connected layer component with v
  children and e tests needs max(e, v) delays. The worst case is
  190 decision words and 91 fixed words. Some tables fit. Both RTL
  simulations exercised a 255-word service and its final address.
  Other uses of the A2 loop and shared service code remain open.
- **Verified in RTL.** [D126](decisions/0126-test-timed-rows.md)
  replaces saved transition state with an SRAM address held through
  the wait. [E0124](../evidence/E0124-timed-rows/README.md) proves
  that address, row and timer behavior under pauses and arbitrary
  loads. The first variant fails a simultaneous output requirement.
  The corrected engine needs 50 flip-flops, down from 112 in A3.
  Measure both software and routed system costs.
- **Tight under exact pin timing.** [D127](decisions/0127-use-dwell-for-exact-spi.md)
  and [E0125](../evidence/E0125-rows-standalone/README.md) show that
  B1 pin updates are independent of the current synchronized input
  when the entering state agrees. A legal half still needs output on
  sample 17. The first possible stationary release is 18, with HALT
  on 19. An actual 67-word program attains both while retaining the
  final data sample and parked retries. V1's 22-sample minimum is
  specific to its own instruction and timing contract.
- **Constructed.** [D130](decisions/0130-share-spi-phase.md) and
  [E0128](../evidence/E0128-rows-bridge/README.md) fit every nine-bit
  binary decision into 249 B1 rows including both retriable replies.
  Reusing one phase test per bit avoids a 265-row layout. Testing
  clock and data together at tick 29 preserves later input at the
  cost of a weaker stationary release guarantee.
- **Measured on B2.** [D133](decisions/0133-stage-an-old-byte.md)
  and [E0131](../evidence/E0131-staged-rows/README.md) establish
  same-edge forwarding of the old scratch value to TX0 with a
  simultaneous, independent bit update and optional commit to RX.
  B1 faults on each of the 1,024 newly enabled encodings. The new
  data path has its own target and ID.
- **Separated.** [D132](decisions/0132-count-both-live-bytes.md) and
  [E0130](../evidence/E0130-payload-bound/README.md) show that no fixed
  B1 image can complete one two-way byte exchange.
  [D134](decisions/0134-forward-live-bytes.md) and
  [E0132](../evidence/E0132-payload-exchange/README.md) construct it on
  B2 for all 65,536 pairs. The engines have the same 50 state bits, so
  the difference is a data path, not storage.
- **Conditional.** W16's missing arithmetic unit does not preclude an
  [online CRC-5 component](../evidence/E0093-token-stream/README.md).
  A [specialized IN responder](../evidence/E0102-checked-reply/README.md)
  fixes two false replies, yet misses other malformed inputs. W15's
  five-clock Manchester calculation is sequence-specific. The
  [new implementation](../evidence/E0095-manchester-pipeline/README.md)
  trades a pin for advance preparation. Link operation remains open.
- **Limited to relative time.** The [window](../evidence/E0105-arrival-windows/README.md)
  and [isolated-event](../evidence/E0110-eight-pins/README.md)
  experiments use the terminal PC and a deadline. [E0111](../evidence/E0111-four-capture/README.md)
  closes the copies versus count-pins comparison at (3, 8), (4, 2)
  and (5, 0) for the restricted grammar and one isolated event.
  One-clock skew and repeated pulses can create plausible incorrect
  timestamps. The W18 UTC limitation remains.
- **Open.** Minimum program length over all encodings, comparative
  verification effort, physical pad limits, multi-chip synchrony and
  fabricated behavior. No changes to the v1 production inputs,
  submission or owner-knowledge gates.

## 9 December G8 reader repair and requalification (PR #21)

The bounded astronomy readers retain dual-reader parity at supplementary
Unicode character limits and across compact UTF-8 adapter handoffs. The new
regressions reproduced nine failures before repair; all 43 astronomy tests now
pass. Fresh E0085 output records zero numeric delta and both tracks passing;
the original 2026-12-07 evidence remains archived unchanged. The release audit
passes with all 20 physical inputs intact. These remain offline synthetic and
model-simulation claims. The full programme audit passes with 74 tests and zero
upstream evidence drift; all five handoffs report `DONE`.
[Requalification commands and evidence](../evidence/E0085-astronomy-timestamp-demo/requalification-2026-12-09.md).

The subsequent lone-surrogate adapter repair reproduces four encoding failures
before correction and passes all 47 astronomy tests afterward, including escaped
byte-budget controls. A fresh G8 run retains zero reader delta; both earlier
E0085 runs remain archived unchanged. The later merge from `main` introduced the
separately documented stale G10 handoff hashes, so the earlier all-goals audit
above describes the pre-merge qualification, not the current programme status.

## 7 December DV signoff pack: 3-layer RTL mutation kill matrix (`E0089`), Verilator RTL coverage & 282k-edge adversarial bus fuzzer (`E0090`), and Studio Verification Lab (`D94`)

**Executed inside the locked EDA workbench (`protocol-emulator-asic-workbench:2026-07-29`, `--network=none`) against unchanged frozen `v1.0.0` (`src/*.v`, `45c55f7`, `0x22`, `20/20` locked physical inputs intact).**
- **3-Layer RTL Mutation Kill Matrix (`D92` / [E0089](../evidence/E0089-rtl-mutation-kill-matrix/README.md)):** Injecting `30` single-site RTL bugs across all 5 frozen `src/*.v` modules on isolated temporary copies (with unmutated `BASELINE` passing `26,046` directed vectors, `8,951` 40-seed fuzz vectors, and `7/7` SymbiYosys Z3 proofs with `0` mismatches) yields **`30/30` (`100.00%`) union kill rate** (`L1 Directed 29/30 = 96.67%`, `L2 40-Seed Fuzzer 28/30 = 93.33%`, `L3 SymbiYosys + Z3 Formal 24/30 = 80.00%`, `0` survivors, `156.5 s`). Proves non-redundant complementarity: `M27` (`sync_rst_n_clear_omitted`) is provably masked at public pins and caught solely by unit-level formal; `M17` (`word_zero_shadow_bypassed`) is masked in `L2`'s flush prologue and caught by `L1` + formal; `6` engine bugs survive scoped formal and are caught by both `L1` and `L2`.
- **Verilator 5.051 RTL Coverage & 282,271-Edge Adversarial Bus Fuzzer (`D93` / [E0090](../evidence/E0090-verilator-coverage-and-bus-fuzzer/README.md)):** Compiled frozen `src/*.v` with `--coverage-line --coverage-toggle --coverage-expr` and compared **282,271 Verilator↔`od128_sim.py` clock edges (`0` mismatches**, cross-platform Linux↔Windows byte-exact `trace_sha256`) across 40 adversarial protocol/bus stress cases + 240 randomized full-ISA programs (`13.41 s`, live 1-bit edge-flip negative control rejected): **`63/63` (`100.00%`)** functional covergroups across 8 covergroups and raw `src/*.v` coverage of **`95.71%` Line (`67/70`)**, **`98.31%` Branch (`116/118`)**, **`99.78%` Toggle (`2,750/2,756`)**, and **`94.69%` MC/DC Expr (`214/226`)**, with all `23` uncovered points explained and the invariant-based explanations proven (`0` unexplained reachable gaps; [corrected 25 December 2026](../evidence/E0090-verilator-coverage-and-bus-fuzzer/correction-2026-12-25.md) from `96.11%` and `18` points).
- **Interactive Verification & Fault-Injection Studio Lab (`D94`):** Surfaced `E0089`/`E0090`/`E0073`/`E0077` plus live in-browser injection of `6` real `E0089` RTL mutants in the React 19 Silicon Studio (`web/src/studio/components/VerificationDVView.tsx`), verified with strict TS 7, Playwright dark/light Chromium (`0` console/page errors), and `PASS_V1_RELEASE_READINESS_AUDIT --with-browser`.

**Boundaries.** Digital RTL simulation, formal k-induction, and Verilator coverage metrics on frozen `0x22` (50 MHz flow target); vendor SRAM behavioral model BIST tie-offs are reported separately. Fabricated 130 nm silicon and owner teach-back (`G6`) remain `NOT_EVALUATED` / `PENDING`.

## 7 December Programmability Research Programme `v0.2` closure (`G7`–`G11` / `E0084`–`E0088`)

**Executed across three DAG waves on unchanged frozen `v1.0.0` (`45c55f7`, `0x22`, `20/20` locked IHP 130 nm `SG13CMOS5L` physical inputs intact, `0` RTL edits).** Synthesized in [`docs/reports/programmability-research-v0.2-report.md`](reports/programmability-research-v0.2-report.md) and audited end-to-end by [`tools/verify_research_programme.py`](../tools/verify_research_programme.py).
- **`G7` Capability Inventory & Immutability (`D87` / [E0084](../evidence/E0084-v1-capability-inventory/README.md)):** Froze `v1-capability-inventory-v1` across `21` non-double-counted `v1.0.0` workloads (`11` `REPRESENTABLE_ON_V1`, `3` `REPRESENTABLE_WITH_HOST_ADAPTER`, `6` `UNSUPPORTED_BY_V1_ISA`, `1` `INCONCLUSIVE`), verifying `v0.1.0`/`v0.1.1`/`v1.0.0` tags, `20/20` locked physical inputs, `42` `E0045`–`E0083` manifests, and `27` re-assembled binaries (`<= 126/128` words).
- **`G8` Offline Astronomy Timestamp Verifier & `v1.0.0` Trigger Boundary (`D88` / [E0085](../evidence/E0085-astronomy-timestamp-demo/README.md)):** Track 1 (`OFFLINE_SYNTHETIC_FIXTURE`) proved `0.0` numeric delta between independent clean-room Python and Node.js `astro-ts-v1` readers across all `6/6` verdicts (`2/2` R2 CSV/JSON adapter parity, `7` fail-closed negative controls) while exposing `4` false negatives and `1` drift conflation in a plain mean-threshold baseline. Track 2 (`MODEL_SIMULATION`) verified `25/128`-word `optical_witness_trigger.asm` bit-exact across `od128_sim.py` and `od128_engine.mjs` (`4/4` scenarios) and documented hard `UNSUPPORTED_BY_V1_ISA` limits for monotonic UTC timekeeping (`16`-bit `WAIT` max `1.311 ms`) and continuous streaming.
- **`G9` Comparative Programmable-I/O Study & Sail-Style ISA Spec (`D89` / [E0086](../evidence/E0086-comparative-programmable-io/README.md)):** Compared `od128-sram-v1` against Raspberry Pi RP2040 PIO (`S9`, `CMP-PIO-1`) and NXP FlexIO (`CMP-FLEXIO-1`) across 4 axes (explicitly crediting PIO/FlexIO FIFOs, DMA, concurrency, fractional dividers, and shipping silicon, and guarding `E0055` against blanket superiority claims) and proved `18/18` 3-way encoding parity and `196` zero-mismatch Py↔JS execution edges (`415` checkpoints) from Sail-inspired [`od128-isa-reference-v1.json`](specs/od128-isa-reference-v1.json) (`9` exact opcodes, correcting informal `SHIFT_IN`/`SHIFT_OUT` prose to `DRIVE`/`SAMPLE`).
- **`G10` Multi-Domain Workloads & R5 `v2` Evolution RFC (`D90` / [E0087](../evidence/E0087-scientific-workloads-and-v2-rfc/README.md)):** Evaluated `3` additional distinct benign domains via an R2 pluggable registry (`WL_EDU_PULSE_DELAY_BENCH` `34/128w` `REPRESENTABLE_ON_V1`, `WL_SCI_CASPER_SYNC_ADAPTER` `24/128w` `REPRESENTABLE_WITH_HOST_ADAPTER`, `WL_BOUNDARY_CONTINUOUS_RING_STAMPER` `UNSUPPORTED_BY_V1_ISA` with `4` spec obstructions + `3` live simulator probes) and adopted [`docs/research/v2-evolution-rfc.md`](research/v2-evolution-rfc.md) recommending **`PROPOSE_BOUNDED_V2_BRANCH`** (`0x23` atop `E0075` `od128-min` headroom with hard `<= +5.0%` area / `>= 65.0 MHz` routed rejection gates) strictly **post-18-January-2027 submission**.
- **`G11` Programme Report, Verifier & Rollup (`D91` / [E0088](../evidence/E0088-programmability-research-report/README.md)):** Closed the programme DAG (`ALL_GOALS_COMPLETE`) with mandatory fail-closed tamper tests (`test/test_research_programme.py`), explicit Negative Results & SAAO/CASPER External Collaboration Readiness Gate, and unchanged `tools/verify_v1_release.py` (`PASS_V1_RELEASE_READINESS_AUDIT`) and Atlas `data:check` parity.

**Boundaries.** All `G7`–`G11` on-chip executions are `MODEL_SIMULATION` traces on frozen `0x22` (50 MHz flow target); `G8` Track 1 and `G10` CASPER logs are `OFFLINE_SYNTHETIC_FIXTURE` records with zero live observatory links; external PIO/FlexIO/Sail/SHOC/SEXTA/CASPER references are `UPSTREAM_OTHER_TECH`. Fabricated 130 nm IHP silicon (`C10`), flight qualification (`C11`), radiation tolerance (`C12`), live observatory/field timing accuracy (`C13`), SAAO/CASPER partner interest or suitability, proposed post-submission `v2` (`0x23`) hardware deltas, and owner teach-back fluency (`G6` / `C14`) remain explicitly **`NOT_EVALUATED`**.

## 7 December `v1.0.0` release readiness: Philips I²S stereo audio & ANSI DMX512-A (`E0082`) and one-command judge verifier (`E0083`)

**Demonstrated on unchanged frozen `v0.1.0` (`45c55f7`, `0x22`) across Icarus RTL, Verilator RTL, and submitted CMOS5L gate-level netlist (`2a0304ae...`).**
- **12-Family Zero-RTL Protocol Proof (`D84` / [E0082](../evidence/E0082-v1-audio-lighting-protocols/README.md)):** Retained frozen `v0.1.0` as the `v1.0.0` tape-out hardware (`20/20` locked physical inputs unchanged, keeping `od128-min` & `council 2'b11` as routed 130 nm CMOS5L ablations) and qualified **Philips I²S Stereo Digital Audio** (`30` words, `1.000 MHz` zero-jitter `25/25`-clk `BCLK`, exact Philips 1-BCLK WS-to-MSB delay, arbitrary Left `TX0` / Right `TX1` 8-bit PCM) and **ANSI E1.11 DMX512-A Stage Lighting** (`18` words, exact `92.00 µs` BREAK, `12.00 µs` MAB, `250.000 kbaud` `8N2`, Null Start Code `0x00` + arbitrary Dimmer Slots `TX0` / `TX1`). All `16` positive and negative public-pin cases produced byte-for-byte identical trace SHA-256 hashes across Icarus RTL (`9.83 s`), Verilator RTL (`23.93 s`), and the submitted `v0.1.0` CMOS5L gate-level netlist (`22.76 s`), and were integrated as interactive wire-level peers in the React 19 Silicon Studio.
- **One-Command Judge Verifier & `v1.0.0` Release Sync (`D85` / [E0083](../evidence/E0083-v1-release-readiness-audit/README.md)):** [`tools/verify_v1_release.py`](../tools/verify_v1_release.py) passed all `11/11` automated gates and `16/16` cryptographically hashed evidence manifests (`E0045`–`E0082`) plus Studio/Atlas parity (`PASS_V1_RELEASE_READINESS_AUDIT` in `15 s`), accompanied by [`docs/releases/v1.0.0.md`](releases/v1.0.0.md) and synchronized front-door docs / GitHub Pages showcase (`site/index.html`).

**Boundaries.** Digital RTL and zero-delay functional gate-level netlist evidence on the frozen 50 MHz flow target (`Fabricated silicon: NOT EVALUATED`); single-run audio/DMX payloads remain bounded by `TX0`/`TX1`, and owner teach-back `G6` remains tracked independently in `docs/learning/progress.json`.

## 6 December tape-out signoff suite: PDN/IR/EM (`E0079`), physical CTS/OCV/SI/antenna (`E0080`), and local CMP / 3-chip KLayout DRC / adversarial critpath SDF (`E0081`)

**Measured directly on the locked `v0.1.0` final post-route/post-fill ODB (`27.48 MB`), `6.28 MB` SPEF, `10.04 MB` GDS files, and 3-corner SDFs via OpenROAD `PDNSim`, OpenSTA `2.7.0`, KLayout `0.30.12`, and Icarus `-gspecify`.**
- **PDN, IR-Drop Stress, Severed-Bridge Ablation & DC EM (`D81` / [E0079](../evidence/E0079-pdn-ir-drop-and-em-signoff/README.md)):** Final post-route/post-fill ODB verifies `104/104` SRAM supply pin coverage, all `144` custom Metal4 SRAM bridges (`72` `VPWR` + `72` `VGND`), `0` shorts, and `0.3 µm` min opposite-net Metal4 clearance. Official E0047 voltage maps (`92,923` `VPWR`, `92,922` `VGND`) give `0.2380 / 0.1880 mV` worst drop; 5-scenario OpenROAD `PDNSim` sweep measures `0.8650 mV` (`0.080%`) at `69.42 MHz` `Fmax` and **`1.4990 mV` (`0.139%`)** under `100%` toggle surge (`4.890 mW`). Surgically deleting `108/144` (`75%`) custom bridges in a scratch ODB raises surge sag by **`+24.7%`** (`1.4990 → 1.8690 mV`), causally confirming the collar's resistive drop reduction. Distributed across `36` parallel `2.1 µm` SRAM `VPWR` columns, surge DC current density is `0.05989 mA/µm` (**`16.7×`** below conservative `1.0 mA/µm` AlCu EM limit; `33.5×` nominal).
- **Physical CTS Tree, 3-Corner Skew, OCV Failure Cliffs & SI/Antenna (`D82` / [E0080](../evidence/E0080-cts-ocv-si-antenna-signoff/README.md)):** Final ODB clock tree contains `76` active CTS buffers + `28` dummy balancing loads (max depth `7`) driving `353` FFs + `1` SRAM `A_CLK` (`458` edges), with 3-corner FF skew **`186.08 / 121.80 / 81.29 ps`** (Slow/Typ/Fast). Symmetric OCV sweep (`±0%..±45%`) finds exact failure cliffs at **`±42.24%`** for 50 MHz Slow Setup (`8.4×` `±5%` baseline) and **`±13.08%`** for Fast Hold (`2.6×` baseline — the tighter silicon variation margin). Worst slow signal slew = `1.6679 ns` (`0` DRV violations); antenna repair resolved `7` pre-repair Metal3 I/O net violations → `0` via `12` stage-46 diodes (`15` total in GDS).
- **2D Local CMP Density, 3-Chip Official IHP KLayout DRC & Adversarial Critpath SDF (`D83` / [E0081](../evidence/E0081-cmp-density-critpath-sdf-drc/README.md)):** KLayout `18×8` (`100 µm`) & `800 µm` window density checks show FEOL+M1 (`Activ 40.81%`, `GatPoly 36.85%`, `Metal1 43.74%`) already inside IHP bounds pre-fill and `0` max-density overfill violations across `Metal2–4` (`3.33 / 4.08 / 16.01%`, peaking at `48.6%` over SRAM M4 bridges). Official single-pass `ihp-sg13cmos5l.drc` (`327` rule categories) reports **`0` violations** on all 3 routed chips (`v0.1.0` `422.9 s`, `od128-min` `415.1 s`, `council 2'b11` `406.7 s`). Pure clock-launched adversarial SDF excitation of `store.program_memory/A_DOUT[24] → 22 gates → _7498_/D` (`15` endpoint toggles with static inputs) measures `_7498_/D` arrival = **`12.200 / 7.240 / 4.520 ns`** (Slow/Typ/Fast), pushing Slow breakdown `25 MHz` earlier to **`100.0 MHz`** and Typ `33.3 MHz` earlier to **`166.67 MHz`**.

**Boundaries.** Static resistive PDNSim IR drop and DC EM exclude dynamic `L·di/dt` package droop; flat OpenSTA OCV excludes spatial correlation (AOCV/POCV) and crosstalk; tile-level CMP precedes shuttle-level foundry fill; Icarus `-gspecify` models cell/SRAM `IOPATH` propagation without `$setup`/`$hold` checks (`Fabricated silicon: NOT EVALUATED`). All `20` locked `v0.1.0` production inputs remain untouched.

## 6 December formal RTL-to-routed-CMOS5L equivalence (`E0077`) and GDSII / SPICE / SPEF / 3-corner SDF physical audit (`E0078`)

**Proved via Yosys 0.67 formal induction on Liberty-derived SG13CMOS5L models and measured on E0047/E0075 GDSII, Magic SPICE, SPEF, DEF, and 3-corner SDF artifacts.**
- **Formal RTL↔Routed-Netlist Equivalence (`D79` / [E0077](../evidence/E0077-formal-rtl-to-routed-eqy/README.md)):** Closed the `Yosys.EQY` gap skipped in `E0047` (where upstream LibreLane skips EQY on `ihp-sg13cmos5l`) by generating formal Verilog models of all `50` used SG13CMOS5L stdcells directly from pinned Liberty, everting all `RM_IHPSG13_1P_256x32` SRAM boundary pins via `expose -evert`, and proving `0` unproven `$equiv` cells across all three routed chips: `v0.1.0` (`532/532` proven, `22.54 s`), `od128-min` (`516/516` proven, `21.56 s`), and `council 2'b11` (`532/532` proven, `25.71 s`). A negative-control single-gate mutant (`_3780_` `sg13cmos5l_inv_1 → sg13cmos5l_buf_1`) was immediately caught (`388` unproven `$equiv` cells).
- **GDSII / Magic SPICE / SPEF / DEF Metal2–4 / 3-Corner SDF Audit (`D80` / [E0078](../evidence/E0078-gds-spice-spef-sdf-audit/README.md)):**
  - KLayout 0.30.12 audited all `10` physical mask layers across all 3 routed 10 MB GDS files (`v0.1.0`: `458,825` Metal1 shapes / `43.74%` density, `2,942,874` contacts, `16.01%` Metal4 density).
  - Magic-extracted SPICE (`92,922` instances, Netgen LVS `0` errors) cross-referenced with pinned PDK stdcell SPICE + SRAM CDL counts **`265,850` physical MOSFETs** (`36,306` active logic, `59,144` SRAM macro, `170,400` decap) and **`560.39 mm`** total 130 nm gate channel width.
  - Extracted 6.28 MB SPEF measures `4,687` nets, **`38.76 pF`** total wire capacitance (`1.41 pF` clock tree), and **`737.39 kΩ`** total wire resistance; DEF extraction recovers routed Metal2–Metal4 tracks (`79.78 / 127.89 / 19.31 mm` on `v0.1.0`).
  - True 3-corner Icarus `-gspecify` SDF back-annotated simulation (`4,233` timed cells / `13,788` `IOPATH`s, `0` SDF errors, including SRAM `A_CLK→A_DOUT`) measures 50 MHz `T_co = 1.330..2.470 ns` (Slow, skew `1.140 ns`, breakdown at `125.0 MHz`), `0.830..1.570 ns` (Typ, skew `0.740 ns`, breakdown at `200.0 MHz`), and `0.540..1.020 ns` (Fast, skew `0.480 ns`, clean through `200.0 MHz`).

**Boundaries.** `E0077` treats the `RM_IHPSG13_1P_256x32` SRAM macro as an identical blackbox on both sides and proves cycle-accurate digital equivalence (not analog timing). `E0078` Icarus SDF simulation models cell and SRAM `IOPATH` propagation delays while ignoring `$setup`/`$hold` checks and top-level `INTERCONNECT` entries; OpenSTA 2.7.0 (`E0074`) remains the authoritative signoff STA `Fmax` reference. Fabricated silicon remains `NOT EVALUATED`; `v0.1.0` locked physical inputs remain unchanged.

## 6 December post-route 3-corner silicon characterization (`E0074`), routed 130 nm Pareto closure (`E0075`), and Z3 SMT temporal compiler (`E0076`)

**Measured on pinned IHP 130 nm SG13CMOS5L PDK (LibreLane v3.1.0.dev4 `SramPortsClassic` + OpenSTA 2.7.0 + KLayout DRC + Netgen LVS) and verified in Icarus RTL / Z3 4.15.5.**
- **Post-route `v0.1.0` characterization (`D76` / [E0074](../evidence/E0074-postroute-silicon-characterization/README.md)):** OpenSTA 2.7.0 on E0047's exact 6.28 MB SPEF measures Full-Chip `Fmax` = **`69.42 MHz`** slow (`1.08 V, 125 °C`), **`89.98 MHz`** typ (`1.20 V, 25 °C`, core R2R `112.16 MHz`), and **`98.94 MHz`** fast (`1.32 V, −40/−55 °C`, core R2R `172.88 MHz`), with fast-corner hold cliff **`0.371 ns`** and typ 50 MHz power **`1.652 mW`**. The #1 slow-corner bottleneck is `store.program_memory/A_DOUT[24]` (`5.4155 ns` SRAM read) → 22 comb gates (`8.4573 ns`) + RC (`0.0707 ns`) → `store.read_present` (`_7498_`).
- **Full-flow 130 nm routed Pareto closure (`D77` / [E0075](../evidence/E0075-routed-cmos5l-pareto/README.md)):** Routing both leading E0072 candidates under the exact 8×4 `SramPortsClassic` flow (`0` Route DRC, `0` KLayout DRC, `0` Netgen LVS, `0` 3-corner timing/DRV violations) revealed two physical effects invisible in pre-PnR synthesis: (1) `minimal_complete_7op` (`od128-min`) compressed from `−13.47%` mapped to **`−5.75%` routed stdcell area** (`57,766.9` vs `61,294.1 µm²`), while cutting **routed wirelength `−12.22%`** (`199.24` vs `226.97 mm`), boosting slow/typ `Fmax` to **`71.73 / 95.99 MHz`**, cutting power `−3.5%` (`1.594 mW`), and passing **7/7 post-route GL checks** (`4d5aabc5eec9`); (2) `council_non_abort_waitpin` (`WAIT_PIN[25:24]=2'b11`) **inverted sign after real PnR** from `−0.82%` mapped to **`+5.28%` routed stdcell area** (`64,529.1 µm²`), **`+13.32%` wire** (`257.22 mm`), and **`63.82 MHz` slow `Fmax`** (`A_ADDR` critical path), while closing 50 MHz cleanly (`+0` FFs, 0 DRC/LVS, **6/6 post-route GL checks** `ff70095b7e36` running the 88-word dynamic-`TX0` SPI Mode-0 target).
- **Z3 SMT temporal compiler (`D78` / [E0076](../evidence/E0076-z3-temporal-compiler/README.md)):** Proved WS2812B 800 kHz min clock = **`5.00 MHz`** (FabricFox `12.50 MHz` SAT, `+100 ns` margin), Manchester 0-skew `H_min = 5` clks (`5.00 Mbit/s` @ 50 MHz, `6.942 Mbit/s` @ 69.42 MHz), and 10BASE-T `10 Mbit/s` **`UNSAT`** at 50 / 69.42 / 89.98 MHz (`≥ 100 MHz` required); synthesized 10 binaries matching real Icarus production RTL **10/10 edge-for-edge**.

**Boundaries.** Local E0075 LibreLane runs set `RUN_MAGIC_DRC=0` while passing complete KLayout SG13CMOS5L DRC (`0`), Route DRC (`0`), Antenna (`0`), Netgen LVS (`0`), and 3-corner STA (`0`). OpenSTA `Fmax`/power are model-based SPEF estimates (`Fabricated silicon: NOT EVALUATED`). Submitted `v0.1.0` (`45c55f7`, `0x22`) remains frozen.

## 6 December IHP 130 nm CMOS5L ISA Pareto frontier (`E0072`) & full-ISA simulator + Z3 proofs (`E0073`)

**Measured on pinned IHP 130 nm SG13CMOS5L PDK (Yosys 0.69 + ABC + real SRAM macro) and verified in RTL/Z3.** Ten isolated complete-chip variants (with `reference` reproducing E0049's `44,717.8158 µm²` logic / `353` FFs / `94,206.3150 µm²` total to 4 decimal places) map the complete ISA Pareto frontier: `minimal_complete_7op` (`od128-min`, removing `SHIFT_BURST` + `SHIFT_STEP`) saves `−6,024.75 µm²` (`−13.47%` logic, `−6.40%` total, `−16` FFs) while retaining all 10/10 protocol families within 128 words (verified functionally in Icarus: UART TX 16w, PS/2 RX 25w, Manchester CDR RX 73w, I²C 97w); `gpio_only_5op_floor` places the pure timed-GPIO SRAM floor at `80,975.90 µm²` (`298` FFs), bounding the entire 4-instruction serial shifter at `13,230.42 µm²` (`14.04%` of total area, `55` FFs); and `council_non_abort_waitpin` (`WAIT_PIN[25:24]=2'b11`) adds `+0` FFs / `−368.74 µm²`, breaking the Abort-Coupling Obstruction to run an 88-word full-duplex dynamic-`TX0` SPI Mode-0 target with 100 ns CS-abort release and stalled-clock watchdog. Separately, SymbiYosys + Z3 proved T1 (`WAIT_PIN skip` preserves shift), T2 (`LOOP count=0` jumps + preserves shift), and T3 (Abort-Coupling Obstruction across all timeouts `0..65535`) by unbounded k-induction on unchanged `src/m1_engine.v` (plus 5 covers and a caught mutant), while `tools/od128_sim.py` passed differential fuzzing with 0 mismatches across 30,053 Icarus/Verilator RTL edges and 9,087 submitted-netlist edges. [D74](decisions/0074-measure-cmos5l-isa-pareto-frontier.md) · [E0072](../evidence/E0072-isa-pareto-ablation/README.md) · [D75](decisions/0075-qualify-full-isa-simulator-and-formal-control-theorems.md) · [E0073](../evidence/E0073-full-isa-sim-and-formal/README.md)

**Boundaries.** E0072 synthesis numbers are matched nominal CMOS5L cell-mapping measurements (no placement, routing, or STA closure); `v0.1.0` (`0x22`) stays frozen for submission. E0073 proves digital RTL/netlist equivalence and formal engine control-flow invariants; silicon electricals remain separate.

## 6 December self-clocking Manchester TX, per-bit CDR RX, and Atlas `SET` decode audit

**Demonstrated on unchanged `v0.1.0` RTL and submitted CMOS5L gate-level netlist.** Two zero-RTL firmware programs — `manchester_tx.asm` (92 words, 1.000 Mbit/s `H = 25` G.E. Thomas Manchester for arbitrary `TX0` with exact 0-clock half-bit skew and constant-time HALT at edge 539) and `manchester_rx.asm` (65 words, single-wire per-bit CDR receiver tracking +19.0% fast `H = 21` through −13.8% slow `H = 29` clock drift with `uio_oe & 0x03 == 0` on every cycle) — passed all 24 positive, negative-control, and end-to-end TX→RX self-loopback cases with byte-for-byte identical public-pin traces across Icarus RTL, Verilator RTL, and the submitted `v0.1.0` CMOS5L gate-level netlist (`2a0304ae...`), with all 20 locked physical inputs unchanged. Combining non-destructive mid-shift `WAIT_PIN(on_timeout=skip)` and `LOOP(count=0)` forward jumps with bidirectional CMOS pad self-sensing demonstrates data-dependent arbitrary-byte encoding without an ALU or RTL changes. Separately, a code audit caught and fixed a silent `SET` operand bit-swap (`oe` vs. `value`) in `web/src/model.ts` that escaped earlier unit tests because `test/test_atlas_model.mjs` mirrored the swapped word layout; tests now cross-check asymmetric `SET` words emitted directly by `tools/assembler.py`. [D73](decisions/0073-qualify-self-clocking-manchester-and-fix-atlas-set-decode.md) · [E0071](../evidence/E0071-manchester-cdr/README.md) · [Manchester guide](../experiments/manchester/README.md)

**Boundaries.** Digital RTL and zero-delay functional gate-level netlist evidence only (50 MHz flow target). `manchester_tx.asm` requires uncontested bidirectional pad feedback within 420 ns (falsified by `manchester-tx-contention-fault`) and encodes one byte (`TX0`) per run; 1.000 Mbit/s baseband Manchester is not a 10BASE-T Ethernet PHY (2.5 clocks/half-bit at 50 MHz, differential line drivers, CRC-32).

## 3 December bounded event programs

Two synthetic profiles compiled to 14 and 13 words on unchanged hardware. Both reached their computed longest path under a measured input schedule, with matching traces across two RTL simulators and the submitted netlist. [E0070 methods, cases and limits](../evidence/E0070-event-program/README.md)

## 3 December SPI timing test selection

**Measured.** For the 126-word watchdog, neither a shallow learned ranking
nor proximity to a core-clock edge consistently beat uniform selection
across command and backend. The RTL and netlist worst schedules differ for
A5. An exact replay of the three distinct peak schedules now accompanies
the full sweep. [Methods, results and scope](../evidence/E0069-spi-test-selection/README.md)

## 2 December Path 1 firmware versatility pack (WS2812B, JTAG TAP, PS/2 RX)

**Demonstrated on unchanged `v0.1.0` RTL and submitted CMOS5L gate-level netlist.** Three new firmware programs — `ws2812b_tx.asm` (18 words, 800 kHz pulse-width NZR for arbitrary `TX0`/`TX1` bytes), `jtag_tap_scan.asm` (60 words, 1 MHz IEEE 1149.1 4-wire TAP `IR`+`DR` scan), and `ps2_rx.asm` (24 words, real-time 12.5 kHz externally clocked open-drain scancode receiver with parity-pin reporting and `CLK_TIMEOUT=4,000` abort) — passed all 24 positive and negative public-pin cases against independent wire-level oracles. Icarus RTL, Verilator RTL, and the submitted `v0.1.0` CMOS5L gate-level netlist (`2a0304ae...`) produced byte-for-byte identical public-pin traces for every case with zero changes to RTL or the twenty locked physical inputs. [D70](decisions/0070-qualify-firmware-protocol-versatility-pack.md) · [E0068](../evidence/E0068-protocol-versatility-pack/README.md) · [Protocol pack guide](protocol-pack.md)

**Boundaries.** Digital RTL and zero-delay functional gate-level netlist evidence only (50 MHz flow target). Single-run payloads remain bounded by `v0.1.0`'s two TX bytes and one RX byte; dynamic bit-stuffing/CRC (CAN, low-speed USB) and 2.5-clock Manchester recovery (10BASE-T) remain outside `v0.1.0`'s ISA.

## 2 December shuttle-policy audit, rule recheck, and D69 bench cap

**Observed.** Upstream `TinyTapeout/ttihp-cmos5l-sram-example@15ac9bc856` uses root-level LibreLane plugins (`librelane_plugin_*.py`), custom `src/pdn_cfg.tcl`, full-height Metal4 power-port trimming, and `"RUN_MAGIC_DRC": 0` / `"ERROR_ON_ILLEGAL_OVERLAPS": 0`, relying on `KLayout SG13CMOS5L DRC` in precheck. Upstream `TinyTapeout/tt-gds-action@ttihp27a` (`df73a1e7b5`) changed only `docs`, `custom_gds`, and `viewer` actions since our qualified pin (`5e7361fdc4`), leaving GDS hardening, precheck, `gl_test`, and `ihp-sg13cmos5l` PDK (`89d42ee6d2`) unchanged. Upstream `TinyTapeout/tt-support-tools@01145c35bd` added `Magic LEF read` on 2026-11-30 only for `sky130A`/`gf180mcuD`. The Jane Street announcement HTML fetched 2026-12-02 matches the November 14 and November 24 digest byte for byte (`293db5d6...5fa686`), with the final submission form still forthcoming. [Shuttle-policy audit](research/shuttle-policy-audit-2026-12-02.md) · [2026-12-02 rule recheck](research/rule-reviews/2026-12-02.json)

**Decision and boundary.** Under [D69](decisions/0069-prioritize-submission-readiness-and-live-demo.md), calibrated iCE40 FPGA pad-turnoff characterization (`SPI-TARGET-T04`, `BENCH-T01` analog branch current, `I2C-BENCH-T01` threshold crossings) is deferred because measuring an FPGA surrogate does not characterize IHP 130 nm CMOS5L silicon pads. Atlas CI was restored (`baf6cae`), front-door docs refreshed (`004e2d8`), and an owner defense walkthrough added (`4e58309`) without altering `v0.1.0` locked physical inputs or `docs/learning/progress.json`.

## 26 November scope selection for electrical handoff

**Calculated.** With 13–17 pF on each node of the council's 470 Ω / 1 kΩ
reference circuit, an instantaneously opened driver takes 46–61 ns for the
sense current to drop to 0.25 mA. Allowing 40 mV differential error and 1%
resistance error moves the passing crossing to 59–77 ns. The analytical
solution and numerical integration agreed for both bias directions.

**Open.** The standard probes on the Siglent SDS2204X Plus fall in this
capacitance range in one manufacturer data sheet. An earlier sheet lists
16–20 pF. The actual probe revision, loaded response and target current
on the proposed Lattice board still need measurement. Request known
immediate and delayed controls with the same probe pair before interpreting
the 480 ns SPI schedule. [E0067 calculation, data sheets and bench criteria](../evidence/E0067-probe-loading/README.md)

## 26 November Pico reference for the real sensor trial

**Observed.** FabricFox board 4 exercised the native MicroPython 1-Wire
master against a scripted open-drain peer. All 11 completed broadcasts
decoded as `CC B4` and 17 slots. Both ROMs returned both power values in a
crossover. Three no-responder, two bad-CRC and one constant-zero scratchpad
cases were rejected. A post-query change from zero to one was also
rejected, with the previously completed wire capture retained.

**Decision and limit.** Use the purchased Pico to establish two real ROMs
and power references. Tap a bare device at its DQ lead. For a sealed
probe record that only the cable connector was accessible. A silent read
can produce one even after a valid addressed scratchpad. Swapping the
power connections tests whether each sensor can also return zero. The
fully wired FPGA and calibrated three-protocol bench still need physical
acquisitions. [D68](decisions/0068-check-real-sensors-before-connecting-the-fpga.md) · [E0066 records and acceptance](../evidence/E0066-pico-sensor-reference/README.md)

## 26 November SPI receiver bias and project-clock control

**Observed.** On FabricFox board 4 the MISO enable witness fell 392 ns after
each of 80 selected aborts. GPIO20 and GPIO28 retained the preceding bit
through all 24 fresh selects with an opposing pull. Both inputs decoded
all 60 fresh bytes. In four paired raw controls, stopping the project clock
removed all 200 GPIO28 transitions seen in each corresponding running
window. All four restarted windows recorded 200 transitions.

**Inference and open question.** On this board the receiver pin and clock
activity affect the observed transition sequence. The recordings leave
open the coupling mechanism, target current and loaded electrical turnoff.
Start with calibrated, opposite-bias drive-state references and the 480 ns
handoff, then repeat the shorter gaps. [D67](decisions/0067-test-miso-bias-at-both-receiver-inputs.md) · [E0065 raw observations, controls and limitations](../evidence/E0065-spi-branch-bias/README.md)

## 25 November native I²C receiver stretch

**Observed.** A physical RP2350B on FabricFox board 4 held the first read-data
clock low with both FPGA drive commands released. The 96- and 108-word loads
each returned the expected byte after immediate, 1 ms and 3.85 ms service
requests. Eight late or withheld requests reached HALT 4.00016 ms after
release, with a 160 ns sampling uncertainty on the shared timebase. The
sampled receiver still held SDA or SCL low after cleanup. One subsequent
target initialization failed its idle check. The two corrected boundary
sessions each finished both follow-on reads after an isolated I2C1 reset.

**Decision.** Keep the 96-word image selected. Check for idle with the target
connected before a retry. Whether the guard improves the voltage timing of a
particular receiver, and whether that receiver recovers without a reset,
remain open. [D66 predeclared cases](decisions/0066-measure-native-i2c-clock-stretch.md) · [E0064 raw evidence and limits](../evidence/E0064-i2c-target-stretch/README.md)

## 25 November local breakout and Pico bench

**Verified from the board schematic and decoded package simulation.** Each of
the three packed images uses 26 SG48 pins routed to the Lattice breakout's
J2/J3 headers. The complete host interface fits one original Pico. In two runs
the same 32 UART bytes, 504 SPI bytes, 384/432 I²C bytes and 340 1-Wire bytes
read back on the mapped connections. The modeled SPI pad was released 296 and
376 ns after the two selected aborts. The model resolves a four-state pin
directly. Physical turnoff and receiver margins still require calibrated
measurements at the branch. [E0063](../evidence/E0063-local-breakout/README.md)

**Prepared for hardware.** Four Pico jobs compiled for RP2040. The real sensor
test checks the family code, ROM CRC and addressed power response before and
after the FPGA exchange. The digital trace scorer checks both commands and
the final read slot. Device provenance, actual wiring and behavior on the
assembled breakout remain open. [D65](decisions/0065-check-the-local-breakout-at-its-headers.md) · [Local parts](research/western-cape-bench.md)

## 25 November receiver pin crossover and 1-Wire controls

**Measured on an FPGA.** In 54 I²C transfers the FPGA issued the expected
SCL commands. GPIO19 showed the correct edge count every time. All 3,482
short GPIO27 intervals occurred with the drive command held released.
In a matched crossover the native peripheral moved between the two pin pairs
while all four pad-control words read `0x5A`. The extra edges stayed on
GPIO27. Capturing native SDA18 and SCL19 together gave 12/12 raw decodes
over two sessions. Use that pair as the board's digital receiver reference.
The observations leave the physical cause and voltage margin open.
[E0060 paired traces and controls](../evidence/E0060-i2c-receiver/README.md)

**Measured for 1-Wire.** Pull-up only, stuck before launch and stuck
after the reset started were each tested twice on the physical board.
The firmware returned its error marker with zero command slots in all six.
The same 85-word image produced both command bytes and the seventeenth read
slot in eight RTL trials with a modeled sensor. Real sensor power responses
remain an open measurement. [E0061 raw board controls, program and RTL logs](../evidence/E0061-onewire-board-controls/README.md)

**Measured on a programmable 1-Wire peer.** Two board sessions captured twelve
complete 17-slot queries. In eight accepted cases the peer's decoded `CC B4`
record, both sampled wire inputs and the FPGA marker agreed. In four controls
the peer expected `CD B4`, declined to send its zero, and the firmware read
one from the pull-up. Inspect command reception and sensor identity before
attributing a high read to external power. [E0062 raw FPGA captures and comparison](../evidence/E0062-onewire-peer/README.md)

## 25 November I²C timing guard and receiver captures

**Demonstrated at public digital pins.** The 24-clock guard shifted commanded
SDA from 20–40 ns to 500–520 ns after falling SCL in the original 50 MHz
transaction. All 172 pairs had identical clock edges, START, repeated START,
STOP and HALT times wherever those events occurred. Two RTL simulators and
the submitted functional netlist reproduced the same 347 traces each with a
shared target and oracle. The 171-clock control violated the 3,450 ns
data-valid limit while returning the requested byte. [E0058](../evidence/E0058-i2c-guard/README.md)

**Observed on board 4.** At 12.5 MHz the physical RP2350B returned all 12
addressed bytes and six address-NACK controls behaved as expected.
All 18 raw pin records failed the strict decoder. Additional SCL high or low
intervals lasted one to three nominal 100 ns samples. A diagnostic requiring
five stable samples decoded all 18. Extra input pull-ups shortened the
transaction and left the strict result unchanged. [E0059 captures and receiver limits](../evidence/E0059-remote-i2c/README.md)

**Open question and decision.** These samples cannot distinguish actual
threshold recrossings from an effect of the wiring or GPIO sampler. Keep the
96-word release selected. Capture both voltages and drive commands at a known
load to decide whether the 108-word guard improves receiver margin.
[Acceptance criteria](decisions/0060-qualify-i2c-guard-and-measure-handoffs.md) · [Local equipment options](research/western-cape-bench.md)

## 25 November SPI recovery on FabricFox board 4

**Measured.** The external RP2350 captured the MISO pad, its output-enable
witness and the 12.5 MHz project clock in the same samples. At fourfold-slower
requester timing all 384 opposite commands received the correct reply and
all 32 clock stalls reached a released timeout within 8 µs. Ten of the 384
aborts sampled the previous bit immediately before deselection. Repeating
with CS rising 32 ns later passed all 384 checks. At the original requester
timing the complete 160 ns handoff failed in every case, and no selected
stall reached the 2 µs timeout. With SCK held fixed after CS rose, all 64
slower standalone aborts released and all 32 original-rate cases missed
the 160 ns requirement. On two short-gap controls a correctly decoded
reply hid active drive into the next selection. [E0057 measurements and signals](../evidence/E0057-remote-spi/README.md)

**Qualification boundary.** The 50 MHz E0056 model and the 12.5 MHz board
are distinct timing results. The fine gap sweep brackets clearance on the
FPGA's enable witness for one requester and four scheduled phases. Absolute
pad turnoff, channel skew and clearance at an application's actual load
still need a calibrated branch measurement. [Gap sweep and bench criteria](../evidence/E0057-remote-spi/README.md#next-electrical-test)

## 25 November combined SPI firmware watchdog

**Demonstrated in digital models.** A single 126-word firmware image met the original external
mode-0 requester's two recovery requirements. MISO released within 61–99 ns
on all 384 aborts, followed by a complete fresh reply. A clock stall with CS
held low reached a released timeout in 1,383–1,493 ns on all 32 reply-bit
and polarity cases. The two replies are literals. The program uses the
released two-register input path to read the MISO level it already drives.
[Firmware and evidence](../evidence/E0056-spi-target-watchdog/README.md)

**Decision.** Keep the 126-word version as the experimental reference.
Two of the 123-word version's 960 edge-adjacent aborts met the 160 ns
limit exactly. Three extra CS checks reduced that grid's maximum to 140 ns.
The absolute worst-case release on a real pad, analog input settling during
self-read, and a named requester's turnaround budget remain open. The
combined digital gate supplies no present reason to revise the wait instruction.
[D58 acceptance](decisions/0058-combine-spi-abort-and-watchdog.md) · [Measured ranges](../evidence/E0056-spi-target-watchdog/measurements.json)

## 25 November SPI target abort and selected-clock timeout

**Demonstrated in digital models.** All three programs returned both full
reply bytes across 28 ordinary cases on one requester. The 120-word VM
program released MISO within 61–99 ns and answered the opposite command
after every one of 384 aborts. All 30 selected public-pin traces across
both VM images matched the submitted functional netlist. [E0055](../evidence/E0055-spi-target-comparison/README.md)

**Rejected implementations of the full role.** The revised VM failed
the 2 µs timeout in all 32 paused-response cases with CS held low. The
original program passed all those cases but failed complete reselection.
The 32-word native PIO program met the ordinary reply timing and failed
the combined abort/reselect gate, even in 192 cases that returned the
correct fresh byte. The demonstrated tradeoff applies to these programs.
A smaller complete implementation and actual pad timing remain open.
[Scoreboard and first failures](../evidence/E0055-spi-target-comparison/summary.json)

**Electrical evidence.** The remote service confirmed the same two
FabricFox devices were online. No calibrated analog channel across a
characterized UART target branch was identified. BENCH-T01 remains
partial. [Dated instrument check](../evidence/E0055-spi-target-comparison/README.md#uart-probe-access)

## 25 November independently clocked physical UART

**Demonstrated.** Two Welland FabricFox receivers running directly from
their on-die HFOSC accepted the same untrimmed preset from an RP2350
transmitter running from a crystal-derived PLL. The primary runs measured
4,340 and 4,351 receiver clocks between the two preset frame starts. A
fresh repeat measured 4,335. Three sessions passed all 15 valid pairs and
rejected six bad-stop cases. The raw data and returning receiver clock share
one capture, and the physical run-enable stayed high throughout each pair.
[E0054 measurements and audit](../evidence/E0054-separate-oscillators/README.md)

**Fixture correction.** The HAT joins UI1–3 to UIO1–3 respectively. A
clock witness on UIO2 interfered with selector UI2 during the first attempt.
The accepted fixture uses UIO4 for the witness, releases UI1 during reception,
and returns loader bytes via the dedicated output bus. An intermediate cold
handoff returned `E0`. Its exact internal cause, long-term rate drift and
analog release latency remain open. [Retained failures and limitations](../evidence/E0054-separate-oscillators/README.md#earlier-failures-and-claim-limits)

## 25 November physical UART baud offsets

**Demonstrated.** Two FabricFox boards delivered the expected bytes on every
valid batch at three programmed rates and three launch delays. Digital pad
captures independently decoded the two payload patterns and both injected
framing faults. The fastest observed start-to-start interval was 4,254
receiver clocks. The largest host bound at that rate was 112 µs against
340.32 µs allowed by the council's service model. Four altered records
were rejected in offline replay. [E0053 raw captures and audit](../evidence/E0053-uart-baud-offsets/README.md)

**Unresolved.** The state machines share one oscillator and the capture uses
a digital input buffer. The provider checks identified no accessible calibrated
target-branch probe. All 24 weak-bias controls gave identical readings for
driven high and commanded release. The next physical handoff test needs a
known-state calibration and a current-sensitive trace at UIO1. [D55](decisions/0055-measure-physical-uart-baud-offsets.md) · [Fixture design](../evidence/E0049-review-council/panel-b/fixture/bench.md)

## 24 November physical UART on public FabricFox boards

**Demonstrated.** The E0051 image received two distinct back-to-back frames
over the RP2350-to-FPGA PCB traces on each of two Welland boards. Their
12.5 MHz trials included a changed payload, first/second framing faults,
corrupt program readback and fresh cold starts. The first reader exceeded
the 347.2 µs service limit. The final reader's largest observed bound was
109 µs across ten target-rate trials. A separate clock-pad counter confirmed
the expected rate within its declared tolerance. [E0052 physical records](../evidence/E0052-remote-uart/README.md)

**Unresolved.** Each fixture read the commanded release as high under both
weak-bias settings. The same observation occurred with a known high driver.
Target-branch current, release time, independent-oscillator margins and ASIC
silicon measurements remain open. [Fixture limits and next measurement](../evidence/E0052-remote-uart/README.md#remaining-electrical-question)

## 24 November FabricFox UART rehearsal

**Demonstrated.** The v2 UP5K-SG48 route with seed 10 missed 50 MHz and
passed 12.5 MHz. Two builds produced the same configuration and decoded
package observations. The modeled loader read all 32 bytes, and the host
delivered `96 69` after terminal `A7`. A damaged byte, opposed digital
drivers, a bad stop, faulty RAM forwarding and short loader clocks each
produced their predicted failures. [E0051](../evidence/E0051-fabricfox-uart/README.md)

**Open.** The functional pin model permits 2 ps selector-settling steps.
The routed design reports up to 31.135 ns across asynchronous inputs and
outputs. The physical controller's schedule, line release and receiver margin
need measurement. The host inventory identified no suitable connected fixture.
[Routed paths](../evidence/E0051-fabricfox-uart/timing-12.5.json.gz) · [Hardware inventory](../evidence/E0051-fabricfox-uart/host-inventory.json)

## 24 November powered cold-loader qualification

**Demonstrated.** A caller can load a released program with enable high at every
clock edge on the modeled public interface. The receiver read back 32 bytes and
the host delivered `96 69` at terminal `A7`. The product controller reproduced
the 55 G3 and twenty applicable G5 archive cases on the production RTL and the
submitted netlist. A bad write, a stuck-connected UART peer, an extra clock and
a skipped selector each prevented a successful launch report. The two original
integration failures and subsequent clean replay are retained. [E0050](../evidence/E0050-powered-cold-loader/README.md)

**Open.** The modeled peer switch and driver masks expose ownership directly.
The physical host needs a calibrated observation at the receiving end. The
delay from a controller command to actual line release and the installed
UART host-service interval remain unmeasured. [Bench contract](research/council-2026-11-24/next-experiments.md#3-measure-one-claimed-external-interface)

## 24 November council disposition

The [three-hour review](reports/2026-11-24-technical-review-council.md) examined
the versioned 0x22 chip as an existence result and evaluated alternatives
under named workloads. [E0049](../evidence/E0049-review-council/README.md)
records the original observations, prior failure cases, new tests, negative
controls and scoped reproductions. [D51](decisions/0051-review-council-next-steps.md)
records the proposed next allocation. It adds no new production profile.

The physically qualified footprint includes a 256×32 SRAM although the
public interface addresses 128 words. The closest programmable comparator
demonstrated two different programmed tasks, but lacks a matched CMOS5L
layout under the same full host, storage and pin contract. A fixed design
for one workload is an achievable reference point. Proving a lower bound
on an optimum requires a bound that holds across all allowed designs.
The operator, analog bus, metastability, workload-energy and architecture
minimum questions remain open. [Comparison evidence and limitations](reports/2026-11-24-technical-review-council.md)

2026-11-24 source recheck: the announcement's response timestamps changed,
but a fresh fetch matches the November 14 HTML digest exactly. The
[dated comparison](research/rule-reviews/2026-11-24.json) identifies both
observations. No new S1 requirement was found. The submission packet now
includes the completed G5 example; the hardware baseline and G6 status stay
unchanged. This review adds no engineering qualification.

## G5 waveform reuse: hypothesis and measured result

2026-11-15: D50 asks whether the existing qualified core can serve as a compact
triggered digital stimulus source and reproduce one relative-edge timing
fault. Two twenty-word firmware images and a literal independent schedule are
frozen before execution. A two-clock shift of only one output edge is the
success condition; uncompensated changes, missing release and bad public
readback must be rejected. E0048 is required to retain all results within the
sixteen-hour elapsed cap. At activation this was an untested use-case
hypothesis, with no new hardware, physical, analog or owner-fluency claim.

E0048 result: committed source `66743b6` passes 21 public cases in both
simulators and a distinct clean clone. The selected pin-0 rise moves from
runtime edge 31 to 33; later output transitions, release at 63 and HALT at 64
are unchanged. Each image uses 20 words / 80 bytes. Trigger boundaries,
cleanup, five expected negative outcomes, twelve oracle tests and the full G3
program guard pass. The original 310-file artifact, 366 producing inputs and
five rehashed evidence controls pass replay; native Windows/Linux compiled
bytes match. Unsupported comment syntax was rejected before RTL execution
and corrected prospectively without changing instructions or expectations.
This supports useful firmware reuse beyond the design protocols; it supplies
no architecture-minimum, physical fixture, analog or silicon evidence.

The G5 software package also reproduces byte for byte across Windows and
pinned Linux. Both standalone runs rebuild eight compiled files and pass the
twelve checker tests outside the repository. A fresh G4 API/history comparison
confirms that all 35 v0.1.0 assets, its tag/title/body, earlier evidence and G3
program sources are unchanged. The additive v0.1.1 software milestone is
now verified: all 22 public assets, original publisher execution, matching
registry identity and ten tag workflows / 23 jobs pass. The downloaded bundle
rebuilds both programs and passes twelve checker tests outside the repository.
E0048's completion audit closes G5 within the frozen cap. The result supports
keeping this firmware example on the qualified hardware baseline. G6 owner
understanding is the next planned goal.

Question: **What is the smallest computational substrate that can efficiently
express useful digital communication protocols under hard temporal constraints?**

## Verified facts

| ID | Fact | Evidence |
|---|---|---|
| F1 | Competition requires an open-source reprogrammable protocol emulator, deadline 18 Jan 2027 | S1, `sources.md` |
| F2 | The November 9 rule update confirms 8x4; D35/E0031 qualifies the generated compact10 pilot under the D34 setup | S1 rechecked 2026-11-12, `sources.md`, D33-D35, E0031; production promotion remains gated; historical results keep their original conditions |
| F3 | CMOS5L source snapshot was imported with matching blob identities | `upstream-template.json`, initial Git commit |
| F4 | M0 can be placed and routed in the 6x4 CMOS5L allocation with positive reported slack at the 20 ns flow target and clean recorded physical checks | E0003, E0006, E0010 |
| F5 | The first official gate-level job cannot elaborate because its source list omits the PDK file defining `ihp_dff_r` | E0003 |
| F6 | The locked Linux/amd64 workbench passes exact-version checks, Verible lint, two M0 RTL tests and generic synthesis on Windows Docker Desktop | E0005 |
| F7 | The corrected official run passes GDS generation, both generated-netlist tests, and all nine Tiny Tapeout prechecks | E0006 |
| F8 | E0003 and E0006 have byte-identical GDS non-timestamp records; their full hashes differ only because 256 bytes in library/structure timestamp records changed | E0006 |
| F9 | The M0 public-pin transition/output assertions pass k-induction, the reset-to-wrap covers are reachable, and the same assertions reject an increment-by-two mutant locally and in clean remote CI | E0007, `../formal/README.md` |
| F10 | The read-only upstream canary remotely observes the live Tiny Tapeout CMOS5L action ref without altering qualified pins; its baseline state was CURRENT | E0008 |
| F11 | A fresh Windows clone passes the full locked fast ladder without native EDA commands on PATH, and its compared physical-input byte hashes equal Linux CI | E0009 |
| F12 | The clean repository-pinned physical flow passes GDS, both gate-level tests and all nine prechecks; it reproduces E0006's metrics and every non-timestamp GDS record | E0010 |
| F13 | Immutable Node 24 Docker action releases preserve the complete locked fast-CI result and remove the prior Node 20 deprecation annotation | E0011 |
| F14 | A clean remote checkout runs the readable M0 waveform lab, checks all 1,561 rising edges against the declared transition table, and rejects an intentionally corrupted count edge | E0012 |
| F15 | Clean CI retains separate technical/fluency gate validation and rejects a deliberately unearned active-milestone fluency PASS | E0013 |
| F16 | A clean Windows checkout runs the read-only M0 status and RTL lessons through host Python without invoking Docker, while the complete locked Linux verification ladder remains green | E0014 |
| F17 | With Docker Desktop opened, the Windows host runs signed version 4.92.0 with a healthy Linux/amd64 engine and passes all nine locked local M0 evidence stages at a clean source revision | E0015 |

UI0002 records a separate browser/data checkpoint: the actual E0042 candidate
exports 353 register bits, 8,192 macro bits and 128 logical program words.
All 22 data/model tests, 15 browser checks and one desktop/phone candidate
preview pass. Missing or failed qualification cannot inherit the historical
production PASS. This adds no chip qualification; source adoption remains gated
by the full G2 evidence.

E0045 closes the exact SRAM candidate's physical gate: run43348171110 at
94a3082 passes GDS, all ten prechecks and eighteen public netlist groups. Six
original ZIPs, 1,713 members and 55 producing inputs pass Windows/native audit;
five rehashed/incomplete-evidence controls are rejected. The submitted netlist
matches the corrected local two-simulator pair exactly. D46/D47's explicit
construction/rule changes and earlier rejected original results remain retained.
D48 now adopts all twenty physical inputs with exact identity checks. Local
default-source consistency/style/synthesis and atlas checks pass. Clean
actual-default-command run43361418837 at 75c1e7d passes all eight stages, both
thirty-group suites and two fresh 127-test executions. Its original 1,922 files,
329 producing inputs and immutable image identity pass audit; the retained
Linux replay reproduces all results/member hashes. Alpha.6 is published and
verified: 28 anonymous asset downloads, 1,369 committed bundle members,
matching source/image/version identity and all eight tag workflows pass.
E0045/completion-audit.json closes G2 within the declared digital protocol,
physical-model and timing limits; it proves no ISA minimum or owner fluency.

G3 begins on 2026-11-13 with the versioned program-toolchain contract in
`specs/g3-program-toolchain.md`. It will compare readable assembled examples
against the preserved hand-encoded programs and independent public-pin oracles.
E0046 now retains local implementation results: thirteen examples match their
independent G2 encodings, both simulators agree on 55 public cases including 15
expected rejections, and 53 Windows/Linux artifacts match byte for byte. All
147 repository tests pass. Clean clone and Windows/Linux CI run43393826878 at
`0297655` pass the same acceptance suite with identical artifacts and traces;
the original archives, actual runtime and all 351 producing inputs pass audit.
The qualified hardware is unchanged. Alpha.7 publication is verified: 23
anonymous downloads, 73 bundle members, both original G3 CI ZIPs, identical
Windows/Linux packages and a successful standalone rebuild of all thirteen
examples. The public image/source/version identities match; all nine tag
workflows and 22 jobs pass. The original 1,948-file publication archive passes
all eight production stages, two fresh 147-test executions and the historical
SPI gates. E0046/completion-audit.json closes G3. Owner fluency remains separate.

G4's two clean official runs at `45c55f7` pass physical checks, ten prechecks
and eighteen public-netlist groups on 2026-11-14. Each retains six original ZIPs,
1,729 members and 84 producing inputs. Windows and isolated pinned-Linux replay
agree; nine corruptions per run are rejected. The netlists, timing/area, recorded
stage configuration/state, SPI/I2C/boundary/abort records and 97 retained UART
landmarks reproduce. Only 764 bytes across 191 standard GDS timestamp records
differ; all other records agree. Separate G2 continuity preserves its original
qualification. All twenty physical inputs remain unchanged. Current guides
and the corrected datasheet are ready; final package/publication checks remain
pending. The local Docker startup failure is retained separately from the
successful remote physical runs and Linux replays.

## Verified upstream observations (not project measurements)

| ID | Observation | Evidence and boundary |
|---|---|---|
| O1 | The pinned Raspberry Pi SDK describes an RP2040 PIO block as four independently programmable state machines with shift/scratch registers, a clock divider and FIFO access; its instruction header defines nine major operations | S9, `research/source-lock.json`; no IHP area or timing inference |
| O2 | SERV's pinned README describes a bit-serial RISC-V core and reports 2.1 kGE for a typical CMOS configuration | S10; upstream figure not reproduced and not technology-comparable here |
| O3 | PicoRV32's pinned README describes configurable RV32E/RV32I variants and approximately four CPI under stated memory assumptions | S11; upstream performance and FPGA figures not reproduced here |
| O4 | OpenTitan's pinned protocol-IP documentation covers fixed UART, SPI-host and I2C blocks, including I2C open-drain, synchronization, clock-stretching and timeout concerns | S12; feature reference, not a small-area baseline |
| O5 | Three pinned public competition READMEs independently describe deterministic programmable cores or sequencers | C1-C3; repository self-reports only, all implementation/result claims `NOT_EVALUATED` |

## Working hypotheses

| ID | Claim | Falsification gate | State |
|---|---|---|---|
| H1 | A temporal VM covers UART, SPI and I2C compactly | Requires protocol-specific RTL escape paths or misses timing/fit | E0045–E0047 cover nine workloads on the shared core. [E0104](../evidence/E0104-serial-spi/README.md) composes two serial interfaces in 126 words. E0049 supplies a second implementation for two tasks. Broad comparative compactness remains open. |
| H2 | Explicit timing instructions simplify verification | A program plus timing table cannot predict every required edge/response, or hidden latency prevents bounded properties | E0046, E0048 and E0049 support trace prediction. [E0103](../evidence/E0103-spi-deadline/README.md) combines an exclusion argument with induction and a public counterexample. Relative verification effort remains unmeasured. |
| H3 | The candidate instruction set is near minimal | Removing/merging an instruction preserves coverage at acceptable cost | Falsified for the named subsets. The repaired [seven-operation route](../evidence/E0096-repaired-routes/README.md) uses 5.69% fewer standard cells by area than the 0x22 chip (v0.1.0). [E0100](../evidence/E0100-spi-aperture/README.md) proves four or five classes minimal for specific SPI contracts. [E0108](../evidence/E0108-constant-state/README.md) measures both. These results do not establish a universal minimum. |
| H4 | Interpretation overhead fits useful bit timing | Measured execution/post-route timing misses required sample/edge windows | Supported for the specified digital workloads. E0076's five-clock Manchester half applies to its particular sequence. [E0095](../evidence/E0095-manchester-pipeline/README.md) achieves three for an arbitrary byte with feedback and two for a precomputed packet. [E0112](../evidence/E0112-spi-window/README.md) separates exact SPI transitions from the clock range at the requester. E0049 and E0057 retain their host and bus-load counterexamples. Pad timing, link operation and fabricated behavior remain open. |

## Design decisions

| ID | Decision | Basis |
|---|---|---|
| D1 | Preserve official template; use an isolated GPIO M0 baseline | `decisions/0001-bootstrap.md` |
| D2 | Use 50 MHz as the initial test/flow target, not a supported-performance claim | Inherited 20 ns template constraint; reassess after hardening |
| D3 | Use a locked Docker workbench for the fast verification lane | `decisions/0003-locked-workbench.md` |
| D4 | Keep M0 physical acceptance on the official flow with direct actions and successful candidate inputs pinned immutably | `decisions/0004-pinned-physical-flow.md`, E0006, E0010 |
| D5 | Pin Node 24-native Docker CI orchestration releases and qualify them without changing the EDA image | `decisions/0005-node24-ci-actions.md`, E0011 |
| D6 | Compare CHIP_COMPLETE candidates with shared workloads, two-axis result labels and predeclared falsification/selection rules | `decisions/0006-architecture-evaluation-contract.md`, `research/evaluation-contract.md` |
| D7 | Keep evidence-reading lessons available through host Python while retaining Docker as the execution boundary for every EDA command | `decisions/0007-docker-independent-learning.md`, E0014 |
| D8 | Allow engineering progress independently while preserving conservative owner-fluency gates | `decisions/0008-decouple-engineering-learning.md` |
| D9 | Use a provisional 32-bit SET/WAIT/HALT encoding and simulation preload without claiming public-pin reload | `decisions/0009-m1-provisional-encoding.md` |
| D10 | Replace the constant preload with an eight-word clock-synchronous public-pin store and readback path | `decisions/0010-public-pin-program-store.md` |
| D11 | Synchronize public inputs and make every input wait terminate within an explicit accepted-edge bound | `decisions/0011-synchronized-bounded-input-wait.md` |
| D12 | Add one-bit WAIT_PIN timeout skip as the minimum conditional needed by K-INPUT-WAIT | `decisions/0012-k-input-wait-timeout-skip.md` |
| D13 | Evaluate an 8-bit non-nested bounded block before introducing shift-specific data state | `decisions/0013-bounded-block-before-shifter.md` |
| D14 | Preserve separate full-RTL and GL-shaped-smoke waveform identities and verify their stage labels and checksums | `decisions/0014-distinct-waveform-provenance.md` |
| D15 | Compose eight-bit transfers from one-bit SHIFT_STEP operations and existing bounded LOOP, with public TX/RX data registers | `decisions/0015-composable-shift-step.md` |
| D16 | Extend the reusable shifter with a timed byte burst and two alternating payload slots; keep UART framing in SET/WAIT firmware | `decisions/0016-timed-shift-burst.md` |
| D17 | Falsify an eight-word UART-RX sampling/check schedule before changing result delivery; keep raw capture distinct from frame acceptance | `decisions/0017-rx-contract-before-delivery-extension.md` |
| D18 | Deliver only the last byte of a validated two-frame batch and expose raw data through a generic dedicated-output runtime selector without GPIO contention or new state | `decisions/0018-bounded-rx-delivery-runtime-readout.md` |
| D19 | Quarantine raw byte one in an external synchronous host with H+L<=10P and accept both only after known-image HALT; do not add buffering for this bounded serviced batch | `decisions/0019-service-raw-bytes-before-buffering.md` |
| D20 | Publish source-backed, neutral compact atlas/interaction guardrails as reviewable increments; keep design approval, implementation, chip evidence and owner learning distinct | `decisions/0020-source-backed-compact-atlas.md`, `specs/protocol-atlas.md`; working app candidate with soft light/dark and fewer borders; UI0001 is UI evidence, not a hardware experiment or H1-H4 result |
| D21 | Falsify coupled serial drive/sample phases before RTL expansion; compare reference word/cycle and full loader costs without selecting an ISA | `decisions/0021-spi-phase-feasibility-before-rtl.md`, `specs/p-spi-host-mode0.md`; E0020 keeps conditional success, response-envelope failure and model-only extension distinct |
| D22 | Select compact DRIVE+aux/delayed SAMPLE for the next isolated formal qualification; retain faster-target option and hold production promotion | `decisions/0022-compact-phase-candidate-before-promotion.md`, E0021; generic complete-chip comparison includes actual public loader/capacity and declared incompatibilities |
| D23 | Qualify written compact phase properties and legacy-only refinement while preserving exact proof assumptions, bounds and failed attempts | `decisions/0023-partial-phase-formal-qualification.md`, E0022; no candidate/production promotion or integrated-chip/SPI/physical inference |
| D24 | Qualify the actual compact public loader, stores, synchronization, capture and abort boundary before protocol promotion | `decisions/0024-compact-public-integration.md`, E0023; universal initial-reset-only safety and bounded public kernel remain distinct; existing result lifetime preserved |
| D25 | Qualify explicit mode-0 pin envelopes while retaining full-program proof timeouts | `decisions/0025-mode0-pin-envelope-before-promotion.md`, E0024; complete public-loaded simulation, separate actual-synchronizer transport proof and full-chip INCONCLUSIVE outcomes remain distinct |
| D26 | Prove original actual-program goals together with loading/per-loop strengthening assertions in one bounded configuration | `decisions/0026-actual-program-induction-with-proved-invariants.md`, E0025; real412-bit DUT, unchanged assumptions/firmware, induction separated from finite witnesses and historical timeouts |
| D27 | Qualify public/input/actual-firmware sensitivity, then specify the next modes | decisions/0027-program-sensitivity-and-next-protocol-contract.md, E0026; meaningful counterexamples and finite witnesses separate from inconclusive covers; no RTL or physical promotion |
| D28 | Use delayed capture only under an explicit input hold contract; keep phase1 capacity open | decisions/0028-delayed-sampling-under-explicit-hold.md, E0027; a saved WAIT funds idle setup, but edge-only inputs reject the optimization; no ISA minimum or physical promotion |
| D30 | Retain legal first-edge mode1 saving; measure general GPIO pre/post delay before storage expansion | decisions/0030-phase1-capacity-and-timed-gpio.md, E0029; nine/ten-word references, no eight-word candidate in bounded family; no ISA lower bound or RTL promotion |
| D31 | Select timed SET/DRIVE post-delay P for the next mapped comparison; retain F proof limits and all compatibility changes | decisions/0031-timed-post-action-gpio.md, E0030 |
| D32 | Prioritize current-rule physical feasibility, shared-core coverage, programming tools and reproducible submission; bound novelty and keep learning parallel | decisions/0032-goals-to-submission-readiness.md, goals.md; planning targets and completion checks, no new physical/fluency claim |
| D33 | Freeze the current official 8x4 setup and compare E0030-identical complete P/compact10 chips with real-netlist public tests | decisions/0033-matched-8x4-physical-experiment.md, E0031 upstream audit and retained template-default failures; subsequent qualification is D35 |
| D34 | Enforce the observed eight-load fanout limit, explicit clock clustering and100um buffer spacing; qualify both corrected chips and reject failing final metrics | decisions/0034-enforce-cmos5l-fanout-limits.md, E0031 default failures and bounded diagnostics; D35 qualifies compact10 and rejects P |
| D35 | Select compact10's qualified physical pilot for integration; reject P under the matched D34 flow because of its remaining fanout failure | decisions/0035-select-compact10-physical-pilot.md, E0031; compact10 passes routed metrics, 10 prechecks and 12 public netlist groups; production promotion remains gated |
| D36 | Freeze I2C wire/direction/timing/result/abort acceptance and independently test the oracle before ISA changes | decisions/0036-i2c-contract-before-isa.md, E0032; measure existing compact10 instructions next; no DUT or physical promotion |
| D37 | Advance general bounded-branch/open-drain od128 through the remaining G2 gates | decisions/0037-general-io-i2c-candidate.md, E0035; complete programs use 54/53/96 words; retain literal control, overflow failure, inconclusive store proof and unchanged production |
| D40 | Select verification from actual source hashes, preserve historical contracts and run repository metadata checks fresh during evidence collection | decisions/0040-current-source-verification-profile.md, E0039; current/historical results and incomplete command rerun stay distinct; no production promotion |
| D41 | Set aside the banked read after 5.20216% higher mapped area; stop the clock-spacing-only branch after final congestion | decisions/0041-retain-banked-read-alternative.md, E0040/E0041; equivalent banked storage retained; clock follow-up has 159,781 overflow / 152.09% Metal3 usage; SRAM requires an explicit new contract |
| D42 | Advance the pinned synchronous SRAM to physical integration after preserving instruction cadence and lowering mapped footprint | decisions/0042-screen-synchronous-sram-with-prefetch.md, E0042; 0x22 explicitly clocks loader reads; complete regression/proof/control gates pass; complete mapped footprint is 78.5306% lower, physical gate open |
| D43 | Integrate and qualify the exact SRAM's power/physical views without relaxing acceptance limits | decisions/0043-qualify-sram-physical-integration.md, E0043; native grid failure retained; 144 short outer-edge connections power all 104 supply rectangles and pass both actual grids; full physical flow remains open |
| D45 | Correct SRAM import and prevent fixed public pins from overlapping power | decisions/0045-correct-sram-import-and-public-pin-power-clearance.md, E0043; original official failure and 17 actual shorts retained; native core-bounded pilot and 43 fixed-pin clearance checks pass; vendor import resolves the scoped subcell diagnostic without disabling DRC |
| D46 | Align the exact two Magic contact rules with the pinned references and control import scheduling | decisions/0046-align-magic-contact-rules-with-pinned-references.md; original findings retained, full checker and every acceptance condition preserved |
| D47 | Export the existing full-height supply ports without changing conductors or signal pins | decisions/0047-export-existing-full-height-supply-ports.md; 146 internal rectangles removed, 54 existing external rectangles retained; complete E0045 precheck passes |
| D48 | Adopt the exact qualified SRAM core with source/evidence guards and actual-default-command verification | decisions/0048-adopt-qualified-sram-production.md, E0045; combined and complete physical qualification pass, local adoption screens pass, clean default CI and alpha.6 publication/download/image/tag audits pass; G2 complete |
| D49 | Freeze and reproduce the G4 submission candidate | [G4 freeze](decisions/0049-freeze-g4-submission-candidate.md) and E0047 |
| D50 | Demonstrate a triggered digital waveform and controlled edge fault in firmware | [G5 scope](decisions/0050-bounded-firmware-waveform-replay.md) and E0048 |
| D51 | Retain G4/G5, start with a usable powered cold loader and condition architecture work on a measurable requirement | [Council disposition](decisions/0051-review-council-next-steps.md) and [E0049](../evidence/E0049-review-council/README.md) |
| D69 | Cap iCE40 pad-turnoff characterization; focus remaining pre-deadline effort on shuttle confirmation, front-door clarity, owner fluency, and optional low-cost live demo | [D69](decisions/0069-prioritize-submission-readiness-and-live-demo.md), [Shuttle audit](research/shuttle-policy-audit-2026-12-02.md) |
| D70 | Qualify firmware-only Path 1 protocol versatility pack (WS2812B, IEEE 1149.1 JTAG TAP, PS/2 RX) on unchanged `v0.1.0` RTL and submitted gate-level netlist | [D70](decisions/0070-qualify-firmware-protocol-versatility-pack.md), [E0068](../evidence/E0068-protocol-versatility-pack/README.md) |

## Experimental results

| ID | Experiment | Result | Limit |
|---|---|---|---|
| E0001 | Bootstrap consistency and tool availability | Static pass; HDL stages blocked | No behavioral or physical evidence; `../evidence/E0001-bootstrap/` |
| E0002 | GitHub CI baseline | Static, RTL and generic synthesis PASS; docs PASS | No physical/GL proof; `../evidence/E0002-ci/` |
| E0003 | First official CMOS5L run | GDS and all prechecks PASS; gate-level compile FAIL | Not a complete M0 result; no functional GL run or clean rerun; `../evidence/E0003-cmos5l-first-run/` |
| E0005 | Locked local open EDA workbench | Doctor, static, lint, 2 RTL tests and generic synthesis PASS | Formal and physical fit NOT_EVALUATED; `../evidence/E0005-locked-workbench/` |
| E0006 | Corrected official CMOS5L run | GDS, 2 gate-level tests, and all 9 prechecks PASS | Mutable workflow ref at dispatch; no clean repository-pinned rerun; `../evidence/E0006-cmos5l-corrected-run/` |
| E0007 | Locked fast CI and M0 formal proof | Static, lint, 2 Icarus tests, 2 Verilator tests, formal proof/covers/mutant, and generic synthesis PASS | Written-property coverage only; no physical or silicon proof; `../evidence/E0007-locked-fast-ci/` |
| E0008 | Upstream drift canary baseline | Remote monitor PASS; live and qualified Tiny Tapeout action commits match | Timestamped observation only; no automatic upgrade or physical proof; `../evidence/E0008-upstream-canary/` |
| E0009 | Fresh Windows clone verification | Doctor, static, lint, both simulators, formal, and generic synthesis PASS; cross-platform input hashes match | Reused qualified local image; no physical proof; `../evidence/E0009-fresh-windows-clone/` |
| E0010 | Repository-pinned CMOS5L qualification | GDS, 2 gate-level tests, and all 9 prechecks PASS; E0006 metrics and non-timestamp GDS records reproduced | Target timing is not Fmax; functional gate simulation is not silicon evidence; `../evidence/E0010-pinned-cmos5l-run/` |
| E0011 | Node 24 fast-CI action qualification | All 7 stages and artifact upload PASS; 0 annotations; locked image identity unchanged | CI orchestration only; no new physical or silicon claim; `../evidence/E0011-node24-fast-ci/` |
| E0012 | Readable M0 waveform qualification | Clean CI passes 2 tests, checks all 1,561 rising edges, and rejects an intentional corruption | Same finite Icarus simulation, not a new independent chip-behavior proof or owner-fluency result; `../evidence/E0012-readable-waveform-ci/` |
| E0013 | Conservative fluency-status qualification | Clean CI passes all 9 stages and rejects an unearned active-milestone fluency promotion | Validator integrity is not human understanding or ASIC evidence; `../evidence/E0013-fluency-status-ci/` |
| E0014 | Docker-independent M0 lesson qualification | Clean Windows host lessons, all 9 locked Linux stages, artifact upload and docs PASS with zero annotations | Reading retained evidence is not EDA execution, Docker repair, or owner-fluency evidence; `../evidence/E0014-docker-independent-learning/` |
| E0015 | Local Docker qualification | With Docker Desktop opened, signed version 4.92.0 and Engine 29.8.0 run the locked workbench; all 9 local stages PASS | A closed application is not a failure; no Docker-data, physical or fluency claim; `../evidence/E0015-local-docker-qualification/` |
| UI0001 | Source-backed browser atlas candidate | Original 12/9 and 16 source/reference +13 Chromium results retained. 2026-10-14 invalid-record fixtures first fail, then 11 source fixtures, build, six focused browser cases (two rerun after final mobile changes) and desktop/mobile production smoke PASS; `../evidence/UI0001-protocol-atlas/smoke-20261014.json` | Frontend/reference evidence only; exact published-head CI tracked on PR9. No fresh local RTL/physical result, architecture-hypothesis result or owner-fluency promotion; `../evidence/UI0001-protocol-atlas/README.md` |
| M1-local | M1 implementation candidate | Python semantic checks, Icarus/Verilator trace comparison, formal proof/covers/mutation and generic synthesis PASS locally | Working-tree result pending exact-head CI; preload is not reload and no CMOS5L result exists |
| M1-reload-local | Public-pin reload candidate | Icarus and Verilator load/read/run programs A and B after reset; store proof/covers PASS; generic synthesis reports 1,879 abstract cells | Exact-head CI passed at `d502227`; synchronous input assumption, no CMOS5L area/timing or silicon evidence |
| M1-input-wait-local | Synchronized bounded-input-wait candidate | Nine model checks and five tests on both simulators PASS; engine/store/synchronizer proofs and covers PASS; mutant rejected; generic synthesis reports 1,985 abstract cells and 321 state elements | Exact-head CI passed at `14a93b4`; primitive only at that revision; metastability and physical results remain NOT_EVALUATED |
| K-INPUT-WAIT-local | Three-word public-pin-loaded kernel | Same 96-bit image is loaded/read twice; independent event and timeout traces HALT at PC2 within six accepted edges on Icarus and Verilator; formal/lint/checks PASS; generic synthesis reports 1,971 abstract cells and 322 state elements | PASS/MEASURED at RTL rung and exact-head CI `f383744`; analog, CMOS5L, gate-level and silicon evidence NOT_EVALUATED |
| K-BOUNDED-LOOP-local | Four-word public-pin-loaded counted SET block | Counts 0, 1, 2 and 255 plus overflow target rejection match independent traces on both simulators; maximum produces 510 body edges and HALTs on edge 512; formal/lint/GL-shaped harness checks PASS | PASS/MEASURED at the RTL rung; 2,175 abstract cells/341 state elements after review fixes; exact-head CI/review and merge `b3b73e6` complete; physical evidence NOT_EVALUATED |
| M1-waveform-provenance-local | Separate and checksum-bind retained Icarus traces | Full eight-test 15,465 ns trace remains intact after the separate 11 ns GL-shaped smoke; deliberate overwrite and label-swap tests are rejected; all 11 evidence-collector stages pass | Evidence-integrity result only; exact-head CI/review and merge `2326022` complete; no gate-netlist, physical, silicon, or protocol claim |
| K-SHIFT-8-local | Three-word public-pin-loaded LOOP/SHIFT_STEP kernel plus public TX/RX registers | Both bit orders send eight bits and reconstruct RX in ten accepted edges; the full 11-stage collector passes 11 cases on both simulators, 16 model checks, waveform provenance, proofs/covers/mutant and generic synthesis; result capture occurs on the eighth step | PASS/MEASURED at the RTL/formal rung at implementation head `d1ddc8a`; 2,534 abstract cells/385 state bits, +359/+44 over K-BOUNDED-LOOP; exact-head CI/re-review passed and PR 4 merged at `081a8b1`; physical/protocol evidence NOT_EVALUATED |
| P-UART-TX-8N1 | Eight-word public SET/WAIT/LOOP/SHIFT_BURST program with two alternating payload slots | All complementary byte pairs at exact period in model; pin oracle covers full byte alphabet plus retained exact-period RTL traces; formal proof/covers/mutant and generic synthesis pass; independent review clean | E0016; final head `229c97c` passes push/PR CI and docs; PR5 merged at `80975ed` with post-merge CI PASS; PASS/MEASURED only at the digital RTL/formal rung; 2,783 cells/410 state bits, +249/+25; RX/electrical/CMOS5L/gate/silicon NOT_EVALUATED |
| P-UART-RX-8N1-semantic | Proposed eight-word WAIT_PIN/WAIT/SHIFT_BURST/LOOP receive/check witness | Frame/schedule oracle and existing semantic model agree on exact capture/check/HALT edges, byte alphabet, retained phase corners and bounded framing failures; generator rejects timeout overflow | E0017; PASS/MEASURED for reference execution only, timing formulas DERIVED; no production RTL delta; raw-valid-before-stop and overwritten first result are explicit limitations; mandatory RX RTL/delivery result remains NOT_EVALUATED |
| P-UART-RX-bounded-last | Same eight-word firmware plus generic runtime register readout | Pin traces pass capture-before-validation, final byte, phase/alphabet, framing/timeout and abort/reload on both simulators; corrected local/clean collector and independent re-review pass; initial failures retained | E0018; implementation `181cfa1` passes push/PR CI and docs, PR7 tracks final-record exact-head CI/integration; generic 2,793 cells/410 state bits (+10/+0); no retained-two-byte/continuous delivery, accepted flag, physical, analog or silicon result |
| P-UART-RX-host-service | Existing two-frame firmware with external tentative first-byte cache and terminal pair acceptance | Focused/reference, integer SMT safe/weakened checks, all 11 local/clean CI stages and independent review PASS at `9379d68`; 20 groups per simulator | E0019; bounded digital PASS/MEASURED; PR8 tracks final-record exact-head CI/integration; H+L<=10P DERIVED, external two-byte/control storage excluded from chip cost; generic unchanged 2,793 cells/410 bits; no RTL delta, autonomous/continuous, async-host, pad/CMOS5L/silicon claim |

## SPI phase feasibility

| ID | Experiment | Observed result | Claim boundary |
|---|---|---|---|
| E0020 | Public-pin eight-word mode-0 schedules and isolated DRIVE/SAMPLE reference | Coupled late schedule has a retained `0x69 -> 0xb4` response-envelope counterexample on both simulators despite 55 ns target setup; early control also fails. Six reference cases and two focused groups per simulator reproduce conditional successes, failures and abort/capacity limits. Split reference uses ten words/320 used bits and 403 edges | Partial mode-0 hypothesis FAIL for these schedules; P-SPI-HOST-4MODE NOT_EVALUATED. Phase reference is not RTL/publicly loadable; real loader rejects ten words and exposes only 32 byte addresses. Complete-chip extension gate/area cost and H1-H4 remain unproven; `../evidence/E0020-spi-mode0-feasibility/README.md` |
| E0021 | Isolated encoded compact versus ten-word/banked phase implementations, compared with unchanged faster-target baseline | Both candidates pass four groups per simulator with 519 public-loaded transfers each. Whole-chip generic baseline 2,793 cells/410 bits; compact 3,107/412; banked 3,403/477. Compact passes all 17 legacy groups; banked retains one declared length-nine compatibility failure (16 pass). All preserve 403-edge transaction; phase capture379 | PASS/MEASURED only at experimental RTL/generic rung; banked compatibility FAIL. Compact selected for next formal qualification, no production promotion; prior counterexample and runner failures retained. Full SPI, mapped/physical timing, minimum-state claim and H1-H4 remain unproven; `../evidence/E0021-spi-phase-comparison/README.md` |
| E0022 | Isolated compact phase assertions and paired legacy refinement | k-induction PASS at configured depths8/12 (successful steps6/10); phase10/legacy3 covers within40; max-count entry/decrement covered, full16-bit countdown recurrence proved; decrement2/sample7 mutants FAIL at4/14 as required. Initial induction UNKNOWN and wrapper status failure retained; candidate hashes unchanged | PASS/MEASURED for written executor properties under initial reset and stated legacy fetch exclusion; no fairness. Not a 65,535-edge completion trace, new integrated-chip proof, full SPI/physical result or H1-H4 promotion; `../evidence/E0022-compact-phase-formal/README.md` |
| E0023 | Actual compact top/public loader/program/data stores/synchronizer qualification | Written safety induction PASS with initial chip reset only; real public-loaded symbolic TX/RX/order completion BMC80 and final-capture-edge abort BMC72;4+4 covers; wrong-clear/drop-write expected FAIL witnesses. Both simulators pass four groups:512 completed bytes,480 fresh aborts,48 old-result aborts and reset/readback. Candidate unchanged; timeout/fixture failures retained | PASS/MEASURED for written integrated digital safety and stated finite schedules. Formal abort cut fixed41, simulation all40cuts; no fairness, complete SPI, analog/physical or H1-H4 promotion; `../evidence/E0023-compact-public-integration/README.md` |
| E0024 | Compact eight-word full-program external-pin timing experiment | Dual-simulator public load/readback, exact GPIO/wire decoding and856 positive transfers plus8 controls each; records identical. Actual-synchronizer transport induction depth8 PASS,3 covers within404, early monitor FAIL within32. Declared-profile guard repaired after masked all-one counterexample. Two direct444-step full-chip SAT solver timeouts remain INCONCLUSIVE | PASS/MEASURED for simulation envelopes and separate written transport properties only; no end-to-end formal, full SPI, electrical/physical or H1-H4 promotion; tool/UNKNOWN/masking failures and earlier timeout retained; `../evidence/E0024-mode0-pin-envelope/README.md` |
| E0025 | Actual public-loaded eight-word program with proved loading/per-loop invariants | One configured prove12/180s local job PASS in7.103s; base0..11, induction9. Original public driver/goals and8 unrolled MISO assumptions unchanged;82 assertions, actual412 state bits. Four finite preflight witnesses PASS; initial declaration-order compile failure retained | Written normal-program proof under the fixed public sequence and sampled digital timing premise, not a12-step-only pass, formal cover, arbitrary-program termination, full SPI or physical qualification. Earlier timeouts/counterexamples unchanged; `../evidence/E0025-eight-word-program-induction/README.md` |
| E0026 | Actual-program sensitivity and terminal reachability | Baseline induction PASS; wrong public MOSI and missing first premise yield checked reachable FAILs. Six public cases per simulator PASS, records identical; clean implementation0eaa54c default CI PASS with verified artifact/source hashes. LSB cover timeout; MSB interrupted without result; import/source-drift failures retained | Local written-property sensitivity qualified; formal terminal reachability inconclusive. Production/candidate unchanged; ../evidence/E0026-program-sensitivity/README.md |
| E0027 | Four-mode pin contract, reference schedules and fitting public images | Seven oracle tests and6,176 reference positives PASS;16 reference controls retained. Delayed SAMPLE saves one word under held input:8-word modes0/2,10-word phase1 reference. Both simulators pass36 public cases (26 accept/10 reject), identical records; clean a3bfcea expanded CI PASS, artifact/source hashes verified | Scoped mode0/2 held-data RTL screen, not full four-mode or minimum-size proof. Production/candidate unchanged; ../evidence/E0027-four-mode-schedule-screen/README.md |
| E0028 | Actual public-loaded held mode0/2 program induction and premise sensitivity | prove12/180s PASS at induction9; symbolic bytes/order/CPOL. Twelve finite preflights pass independent words/pins checks. Wrong-MOSI and missing-first-hold BMC controls yield validated reachable FAILs | Fixed public driver and explicit S..T held-input band; no mode1/3, formal terminal cover, physical or production promotion. Initial preflight error retained; ../evidence/E0028-held-program-induction/README.md |
| E0029 | Existing-instruction phase1 capacity screen | Four boundary tests;60,000 timing layouts,6,920 schedules, family minima mode1=9/mode3=10;3,072 paired-byte model positives and four edge-only controls; Icarus/Verilator each reject108 deletions and four oversized commits, identical records/traces | PASS locally and in clean c54a795 CI, source/trace identity verified; alpha.3 publication verified. Declared family and rejection controls only; no ISA minimum, fitting phase1 RTL, new formal or physical claim. Production/candidate unchanged; ../evidence/E0029-phase1-capacity-screen/README.md |
| E0030 | General timed GPIO versus storage expansion | P fits mode1/3 in8words at3,146cells/412bits versus compact10 3,589/477; P instruction/refinement/actual-program proofs pass. P/F each3,072 reference positives; both simulators agree on1,052 transfers per design. Clean19265ff CI qualifies both and selects P with source/trace/cost identity; three local180s timeouts retained; alpha.4 assets/public image/full tag regression verified | Isolated P selected for mapped comparison, production/historical compact unchanged. Generic counts are not physical area/timing; new formerly-invalid encodings intentional. ../evidence/E0030-timed-gpio-comparison/README.md |
| E0031 | Matched current-rule 8x4 physical comparison | D34 compact10 passes GDS, all required routed metrics, 10 prechecks and 12 public netlist groups with 1,052 unchanged SPI records. Area 76,230.2 square micrometres, utilization 6.30955%, worst setup/hold +4.438054/+0.122590 ns at the declared 20 ns model. P saves 13.1456% routed standard-cell area but fails one fanout limit; D35 selects compact10 | Exact source/config/SDC/tool/artifact identities and original 30/37 fanout failures retained. P's skipped dependent jobs are not passes; jumper-only antenna failures retained. P 8 words versus compact10 10; fixed die unchanged. Compatibility/proof limits explicit; production/shared-core I2C/owner fluency unqualified. Alpha.5 publishes nine original physical archives plus curated evidence; all 28 assets, source/image identity, public access and six tag workflows verified. ../evidence/E0031-8x4-physical-comparison/README.md |
| E0032 | Independent I2C contract/oracle before ISA changes | 19 groups pass; 3,902 observations: 3,650 OK, 6 NACK, 152 timeout, 18 abort and 76 rejected; 53 retained witnesses. All bytes/ordinary addresses, phase/timing limits, every release stretched and deadline boundaries. Clock-ownership false-pass control and initial test-edit failure retained | Reference fixtures only, no DUT/ISA/physical qualification. Public adapter completeness, actual load/readback, both simulators and formal/physical checks remain pending. ../evidence/E0032-i2c-oracle/README.md |
| E0033 | Existing compact10 I2C wait/capacity baseline | Both simulators pass 2 groups/10 identical public records: ten-word inline timeout cleanup releases/HALTs after 1/2 clocks; final-edge event wins. Plain and in-LOOP timeout faults retain low SDA. Literal write-wire schedule is 122 words; real loader rejects length 11 | Unchanged D35 RTL hashes; kernels are not full I2C frames; oversized image counted but not executed, no ISA minimum. Invalid first simulator launch stopped/retained. Next test existing shift receive reuse before general changes. ../evidence/E0033-i2c-existing-instructions/README.md |
| E0034 | Existing SHIFT_STEP receive reuse | Nine-word program; both simulators pass 268 identical records: 256 byte values, 8 stretch positions, 4 expected rejections. Zero TX pulls SCL low while capturing SDA; repeated public reload preserves old raw byte until fresh final capture. Unstretched rate 98,619.329 Hz | D35 RTL unchanged. No address/ACK/START/STOP/cleanup transaction, no new formal or physical pass. Native-clock public-event transport scoped to visible capture events; initial runner SyntaxError retained. ../evidence/E0034-i2c-receive-reuse/README.md |
| E0035 | Complete I2C through general instructions with measured real storage | Both simulators agree on 1,160 od128 I2C records and twelve public kernel/UART/SPI groups; 1,052 SPI records equal compact10. Current public boundaries and scoped instruction proofs pass; cleanup equivalence links the measured/current RTL. Literal combined image is 211 words versus 96 serial words | Experimental only. Expanded-PC skip overflow fixed with retained counterexample. Literal full second-simulator launch failed before simulation, corrected smoke passes. Store induction timeouts retained; mapped/routed and production gates open. ../evidence/E0035-general-i2c/README.md |
| E0036 | Audit current G2 CI, close actual-store proofs and measure physical feasibility | Clean CI/source audits pass; both candidates pass 1,160 I2C records in both simulators. Every real store word and common controls pass unbounded induction: 652/1,287 assertions, checked reset-reachable alias/lane mutations, nine rejected audit corruptions. The exact eighteen-group selection passes both simulators at e2ff52e. Frozen E0020 inputs preserve generated identities. An isolated explicit-lane rewrite reduces od128 generic cells from 27,065 to 24,391 with full store equivalence | literal255 fails placement at 111.564% adjusted utilization; no routed or timing qualification. od128 maps to 39,806 cells / 564,744.3984 square micrometres but fails global routing with GRT-0228 congestion; dependent jobs are skipped and verified failure logs retained. Physical qualification, integration and publication remain open. The lane rewrite is the next bounded candidate trial, not adopted or physically measured; its literal whole-store equivalence times out. Earlier failed attempts remain retained. ../evidence/E0036-g2-store-and-ci/README.md |

| E0037 | D38 explicit byte-write candidate after od128 routing congestion | Exact screened store passes 652 unbounded assertions, 33 positive tasks, two inspected reset-reachable mutations and nine rejected audit corruptions. Other four modules and 128-word capacity unchanged. Both simulators pass all eighteen public groups with identical records; retained archive replay passes. All seven e5eef5b CI jobs pass and both new-candidate ZIPs are audited. Separate shared-read screen measures 15,211 versus 24,391 generic cells; reset-reachable complete-chip equivalence compares all 4,278 state bits and 24 public outputs | Run43241097269 fails global routing with GRT-0228 congestion; dependent jobs skipped. Verified original archives show 40,242 mapped cells / 561,244.4208 square micrometres, only 0.620% less mapped area than original od128. Failure, runtime and fixed conditions retained. Shared-read qualification is tracked separately in E0038; no routed saving or adoption. ../evidence/E0037-explicit-store-lanes/README.md |

| E0038 | D39 shared word read using unchanged real storage and public contract | Exact screened source reproduced; fresh complete-chip induction/reset base compares all 4,278 actual state bits and 24 public outputs. Both simulators pass all eighteen public groups with identical 1,052 SPI, 1,160 I2C, four boundary and 36 abort/reload records. All three read-path mutants give expected public counterexamples in both simulators; ten audit corruptions are rejected. Scoped style, 1,030-file retained replay and physical staging preflight pass. All nine b774915 CI jobs pass; both new-candidate original ZIPs are audited | Run43249867361 at 426cea1 maps to 34,683 cells / 477,788.2578 square micrometres (15.3974% less mapped area than original od128), then fails GRT-0228 global routing. Original archives, source/runtime/fixed-condition audit and failure retained; dependent jobs skipped. Isolated default-integration failures remain retained. No routed qualification, production adoption or publication. ../evidence/E0038-shared-program-read/README.md |

| E0039 | Prepare the source-matched current verification profile and falsify stale-result reuse | Both simulators pass 30 current groups and 22 historical groups. The initial 1,717-file replay preserves successful formal, the later local timeout and metadata-cache counterexample. Current-command CI at 8488738/run43267588725 passes all eight stages; original 1,532-file ZIP, 250 exact inputs, runtime identity and fresh collection checks audited. Temporal proof 108.405 seconds within unchanged 300-second budget; 114 checks pass twice | Earlier local timeout remains incomplete. D39 routing rejection, production adoption and publication remain open. ../evidence/E0039-current-verification/README.md |
| E0040 | Group the shared program read into sixteen eight-word selectors | Complete-store temporal/reset proof covers 4,109 state and 54 output bits; parent/candidate port tests pass in both simulators and reject a real high-bank alias. Generic cells rise 15,211 to 15,593 with the same 4,278 whole-chip state bits. Matched pinned mapping reproduces D39's 477,788.2578 square micrometres; banked area is 502,643.5722, 5.20216% higher. Both 63-file proof and 123-file mapping replays pass | Set aside without routing. No routed/timing or complete-chip protocol qualification for this alternative. ../evidence/E0040-banked-read-screen/README.md |
| E0041 | Remove only sixteen clock-spacing assignments on a copy of D39's post-CTS layout | Exact edit and input audits pass. First route times out at 1,200.029 seconds / iteration 40/50. The separately declared follow-up finishes in 867.548 seconds with 159,781 overflow / 152.09% Metal3 usage; output database, guides, settings and logs retained | Command success under the inherited congestion allowance is not acceptance. Stop this branch; no physical qualification. Earlier timeout and preparation failure preserved. ../evidence/E0041-clock-routing-diagnostic/README.md |
| E0042 | Preserve instruction timing with next-PC fetch, a PC0 shadow and the actual synchronous SRAM | Engine/reset and arbitrary-word real-memory proofs and observed faults pass. Both simulators pass all 30 current groups with exact records and the 44-byte bank control; historical 22-group suites pass. Matched mapping reproduces D39 and measures 4,200 standard cells plus one macro / 102,578.259 square micrometres, 78.5306% lower, with 353 flip-flops. Screen, 994-file regression, 144-file mapping and 1,359-file original CI replays pass, including actual source/runtime bindings | Two whole-chip timeouts and three preparation failures retained. Header timescale causes 106 documented mapping warnings; no latch, width or synthesis errors. Physical qualification and production promotion remain open. ../evidence/E0042-sram-prefetch-screen/README.md |
| E0043 | Integrate real SRAM power and close physical acceptance inside the fixed 8x4 tile | Earlier power/electrical failures and scoped repairs retained. Official run43303867849 fails DRC/LVS; both original ZIPs and 961 files pass failure replay. Native diagnosis detects 17 pin/power overlaps and 24 clearance failures. Core-bounded stripes pass both grids and all 43 fixed pins; 342-file and native replay pass. Vendor import clears a 232-error subcell diagnostic while detecting injected metal damage. Portable guarded staging, its 369-file archive and native replay pass; all eight configuration faults are rejected. A bounded native LVS diagnostic and its 137-file replay pass: 4,717 nets, 4,684 devices and 45 top-level pins match; final routed pin geometry passes. The old identical netlist passes all eighteen public groups and every record in both simulators; its 1,145-file replay retains the physical rejection and explicit reset-alias adapter. Corrected GDS passes the complete KLayout rule-deck diagnostic and retained audits: 332 categories, zero violations | Fresh complete guarded rerun, actual-netlist tests and official qualification remain required. Fast model set uses standard cells at -40 C and SRAM at -55 C. No production promotion. ../evidence/E0043-sram-physical-integration/README.md |

| E0044 | Bind normal verification to the exact SRAM source and vendor models | The 2,154-file preparation replay preserves current passes and the local historical timeout. Complete CI at 13660ac/run43309369604 passes all eight stages, both 30-group suites, eleven current formal stages, the ten-task historical baseline and two fresh 116-check executions. Original 1,928-file ZIP, 295 exact inputs and producing runtime pass audit and retained Linux replay | Preparation failures and local timeout remain retained. The first Windows audit rejects one derived VCD's newline rewrite; the original ZIP and passing Linux replay preserve all hashes. The current inspector now preserves bytes on both platforms; the real-witness comparison and old-code failure control pass. Physical qualification, adoption and publication remain open. ../evidence/E0044-sram-current-verification/README.md |

| E0043-contact | Pinned SRAM contact-rule disagreement | All 32 original locations measured: twelve 60 nm DigiBnd and twenty 10 nm SRAM enclosures. The explicit two-file correction clears the complete macro; 48 boundary cases and 111-file native replay pass. Portable staging and its 396-file replay pass twelve configuration and three changed-input controls | The PDF supplies DigiBnd but leaves SRAM unfinished; SRAM uses the pinned KLayout reference. Failed preparation and off-grid expectation retained. Full-layout, official precheck, submitted-netlist and production gates remain open. ../evidence/E0043-sram-physical-integration/contact-rules/README.md |

E0043 now retains guarded official run43320295442 at 2be7f5d as rejected: 36
Magic contact findings, with every other final physical condition passing.
Its 1,027 original files and 42 producing inputs pass audit. Actual geometry
resolves the findings to the same 32 isolated contacts and matches local
trial 05 on all 28 layers. This supports the D46 correction experiment; it
does not qualify the failed run or its skipped precheck/netlist jobs.

E0044 preserves the qualified D34 physical configuration independently of
future production setup. All nine historical/SRAM profiles keep identical
source/configuration bytes; the 358-file replay and 118 repository tests pass.
The two new controls reject archived-clock drift and prevent incompatible
production settings from changing old comparisons. Physical acceptance is
unchanged; official run43337581691 uses its earlier clean 232ee20 source.

E0043 native guarded full trial 05 completes all 84 stages in 9,381.393
seconds and reproduces the official 36-contact-finding rejection exactly;
its 927-file completion replay passes. Both one-hour scheduling/rule
diagnostics time out with no report; their 17-file replay preserves the
inconclusive outcomes. Fresh corrected official qualification remains open.

## Open questions

| Question | What is resolved, and what would change the answer? |
| --- | --- |
| Q1. What timing quantum and external-input latency meet useful protocol rates? | The 20 ns digital target and two input registers support the released roles under their specified peer envelopes. The externally clocked target exposes a different abort deadline. A complete target on a named requester would test that requirement. [Role and timing comparisons](reports/2026-11-24-technical-review-council.md) |
| Q2. What program-memory type/capacity fits after physical overhead? | One 256×32 macro with 128 logical words fits the qualified 8×4 design. A different physical memory or smaller complete chip needs a matched route and the same loaded workloads. [G4 physical reproduction](../evidence/E0047-g4-submission-candidate/README.md) |
| Q3. How are programs and payloads loaded/read back after fabrication? | The original port contract and continuously selected digital sequence are executable. A user-invocable controller and observed live-peer handoff are open. [HOST-T01 starting image and controls](research/council-2026-11-24/next-experiments.md#1-deliver-a-usable-cold-start-transport) |
| Q4. What electrical assumptions and synchronization delays govern each pin? | The digital sampler delay, extracted inter-register timing and several modeled threshold failures are known. A calibrated receiver-end capture and characterized flop parameters would answer different remaining questions. [Pin and STA evidence](../evidence/E0049-review-council/panel-b/README.md) |
| Q5. Which stretch protocol demonstrates the most reusable capability per cost? | G5 demonstrates timed stimulus reuse. The 1-Wire query and externally clocked SPI target distinguish two further use cases. USB and Ethernet remain proposed stretch roles with unresolved line coding and physical-interface costs. [Council alternatives and priorities](reports/2026-11-24-technical-review-council.md) |

## Rejected approaches

A registered engine-to-RX-store completion handoff was screened and rejected:
it used 394 state bits versus 385 for same-edge combinational completion and
introduced a hidden commit edge, although its generic screen used 2,512 rather
than 2,534 abstract cells. This transient working-tree ablation has no retained
standalone artifact and is not physical evidence. Protocol-specific fixed
blocks remain a useful cost baseline but are not the intended reprogrammable
competition solution. Do not retrospectively label unexplored alternatives as
experimentally rejected.

E0043 update, 2026-11-13: official run43337581691 at 232ee20 completes every
required manufacturing/electrical/timing check, including zero full Magic DRC
and LVS. Independent precheck passes nine checks but rejects power-port spans
with 148 LEF errors. Its 1,216 original files and 52 producing inputs pass
Windows/native replay, and aggregate qualification correctly rejects the run.
The actual submitted netlist equals corrected trial 05. Its completed official
netlist job passes all eighteen groups and exact records; 477 additional
original files pass Windows/native replay. Aggregate qualification still
rejects the failed precheck. Correct the exported supply interface before renewed qualification.
See [the retained failure](../evidence/E0043-sram-physical-integration/ci-232ee20-pin-failure/README.md).

D47's [bounded port repair](../evidence/E0043-sram-physical-integration/power-ports/README.md)
selects the 54 existing full-height supply rectangles, removing only 146
internal BPin rectangles. Non-pin DEF bytes and all 43 public signal pins are
identical. Original pin checking reproduces 148 errors on the old export and
passes the new one; both fresh power grids pass. The 191-file report/native/pin
replays, four malformed-port controls, two staging controls and 118 repository
tests pass. Enable the extra stage for renewed complete qualification.

The [corrected routed-netlist pair](../evidence/E0043-sram-physical-integration/guarded-netlist/README.md)
now passes all eighteen groups in Icarus/Verilator in 3,682.630/5,393.933
seconds. Every SPI/I2C/boundary/abort record matches. The 1,246-file replay
binds 194 frozen inputs, unmodified models/netlist and the four-way reset
probe. The circuit equals official 232ee20's submission; both earlier physical
rejections remain preserved. D47's fresh run43348171110 remains in progress.

<!-- G4 publication closure from retained evidence -->
G4 closes on 2026-11-14 with stable v0.1.0 at `5bdc0e6b6449a829a5da1f8f9a8060257e974843`.
Both fresh physical qualifications and complete public-download reproduction
pass. The initial platform comparison rejected checksum filename order despite
16 identical underlying assets; explicit lexical filename sorting fixes the
cause. Fresh Windows/Linux packaging then produces 17 byte-identical assets,
and the standalone distribution rebuilds 13 examples / 52 generated files.
The publication audit verifies 35 assets, 435 bundle members, unchanged
352 verification inputs, matching workbench source/version/image identities
and all nine tag workflows / 22 jobs. Official rules match the activation
observation. E0047 retains both failed attempts and final checks; its completion
audit maps all five requirements. This establishes submission readiness, not an
entry submission, silicon result, ISA minimum or owner fluency.
