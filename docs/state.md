# Current state

**2026-12-26 The entry is the two-channel chip, 0x24.** The owner chose it over 0x23
([D136](decisions/0136-switch-the-entry-to-0x24.md)). It is in `src/` and `info.yaml`, and the
[`gds`](../.github/workflows/gds.yaml) workflow builds it. The chip has two complete channels, so two protocols run at
the same time, such as USB and full-duplex Ethernet. Every program has 64-byte queues, and one channel can be
loaded while the other runs. [Programs and results](../experiments/two_channel/README.md): CAN, SWD, JTAG, a USB
keyboard and host port, PS/2, I²S and more. 514 tests, 15 proofs and 310 planted faults check it. The
[staged build](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51955533834) of the same chip files
passed: 60 MHz with +0.837 ns setup slack, no electrical or layout violations, seven gate-level
replays and both prechecks. The [single-channel FPGA image](../evidence/E0134-two-channel-board/README.md)
passes 374 of 374 tests in simulation; no public board was idle.
Next: the build of the commit to judge, then the owner merges and sends the [form](submission.md#form-answers).

**2026-12-26 0x23 was ready as the entry, and stays as a fallback.** The owner first chose the USB and Ethernet chip
([D135](decisions/0135-switch-the-entry-to-0x23.md)). Commit `54b424a` holds it in `src/` and passed its
[official build](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51965859795). Commit `6b8b77f` has its
form answers. It was not merged on its own. The 0x22 files moved to
[`reference/0x22`](../reference/0x22/README.md), where their checks still run.

**2026-12-26 Demo board start-up.** Tiny Tapeout's board software gives a chip no clock
edge during its automatic reset, and the Commander app gives no reset on selection. In
simulation the 0x22 chip can then drive the shared pins until it gets a clocked reset. The
[programming guide](programming.md#start-the-selected-chip-on-the-demo-board) says how to start it, and the listing was
[checked against the board's own software](../experiments/startup_order/README.md). The 0x24 chip has a reset that needs no
clock. With the same recorded pin order it stayed off the shared pins in 300 of 300 random power-up states
and then ran like a clean one ([test](../test/test_two_channel_start.py)). Not run on a fabricated chip.

**2026-12-25 USB and Ethernet candidate, ID 0x23.** A [frame unit experiment](../experiments/frame_unit/README.md)
adds a configurable serial unit and three instructions, so programs can act as a
low-speed USB device or exchange 10 Mbit/s Ethernet frames. The [official build](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51836779007)
passes: 60 MHz with +2.424 ns setup slack, no electrical or layout violations, both
prechecks, and four gate-level replays. It [ran on two FPGA boards](../evidence/E0133-frame-board/README.md)
on 26 December, 263 of 263 tests on each, with Ethernet at one fifth of its rate. At that time the entry
stayed 0x22.

**2026-12-25 Repository audit fixes.** A read-only audit listed 20 weaknesses in the
checks. The main one: the coverage parser dropped every point whose expression holds a
Verilog literal, so expression coverage of the production RTL is 94.69% (214 of 226),
not the published 96.11%. The [correction](../evidence/E0090-verilator-coverage-and-bus-fuzzer/correction-2026-12-25.md)
has proofs that the points never hit are unreachable. The 282,271-edge comparison is unchanged. The judge
audit now runs on every pull request, and `make check`, the Python gates and the action-pin
check fail where they used to pass silently. The Studio assembler and idle pins match the
Python tools. G8 and G10 were requalified for stricter input checks
([G8](../evidence/E0085-astronomy-timestamp-demo/requalification-2026-12-25.md),
[G10](../evidence/E0087-scientific-workloads-and-v2-rfc/requalification-2026-12-25.md)); no
verdict changed. Not changed: `tools/compare_gds_records.py` stays because the E0049 record
imports it, and the duplicated SRAM flow files wait for the next requalification. No RTL,
locked input or release change.

**2026-12-24 submission form.** Jane Street's form is open. [The submission packet](submission.md) now has an answer for each question. The hosted `ttihp27a` precheck changed after the qualified November runs, so `precheck-hosted` tests the 23 December version on the unchanged GDS. All 10 checks pass in [run 51655032078](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51655032078). The version to be judged is `99596a8`; its [chip build](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51664181313) passes and matches the qualified layout except for timestamps. Still open: the owner sends the entry. No RTL or physical input change.

**2026-12-24 Research G43–G58 closed.** The routed B1 engine, two I²C programs and the
B1 exchange bound now have complete records, using gate runs the 20 December session
had finished but not filed. The [two-way byte exchange](../evidence/E0132-payload-exchange/README.md)
runs on B2 for all 65,536 byte pairs. The first G59 layout had one slow-corner slew
violation at the SRAM enable pin. Its files were not kept, so G59 restarts from layout. G60 and G61
are parked. G62 is specified. No RTL, locked input or release change.

**2026-12-24 One CI run per pull request commit.** `test`, `atlas`, `i2c-general`,
`spi-program-sensitivity`, `spi-timed-gpio` and `sram-candidate` ran twice for each
pull request commit. Their push trigger now covers only `main` and tags. A branch
without a pull request can still be checked with a manual run.

**2026-12-24 Host tests on GitHub and G8 Linux repair.** 15 of the 34 host test
files had no GitHub Actions job. The `host-tests` workflow now runs all of them.
It exposed two astronomy tests that always fail on Linux; the piped-input repair
and fresh G8 receipt are in the
[requalification record](../evidence/E0085-astronomy-timestamp-demo/requalification-2026-12-24.md).
No RTL, locked input or release change.

**2026-12-23 Judge audit prerequisites.** On a fresh clone `tools/verify_v1_release.py`
failed two of ten checks because Z3 and `web/dist` were absent and undocumented.
The README now gives the setup, `requirements-judge.txt` pins the Python side, and
the audit names each missing prerequisite while still failing. No check, evidence
record or locked input changed.

**2026-12-23 competition entry check.** Reread the competition page: the final form is not published. [The submission packet](submission.md) now lists every requirement as met or missing and holds the entry text. A scratch trial showed that changing the `info.yaml` title breaks the production lock and the G7/G11 audits until they are resealed; the title was not changed. Two overstated claims were narrowed: the comparison layouts are not signed off, and the 100 MHz floor for 10 Mbit/s Manchester applies only to the modeled one-pin program. The published v1.0.0 notes and E0075/E0076 records keep their original wording. The host release audit passes with `z3` on the path and the web app built. No RTL, physical flow or release change. Next: reread the page by 11 January and before filing.

**Resident-firmware research G15–G58 complete.**
[Report and runnable examples](reports/resident-io-frontier.md) ·
[Evidence from E0091](../evidence/README.md) · [Decisions from D95](decisions/0095-resident-control.md)

- A 126-word resident program handled 1,024 consecutive serial decisions
  and SPI replies. Two groups of 252 interrupted requests retained the
  reply through retry. The [portable player](../tools/resident_demo.py)
  packages six software demonstrations from the original public vectors.
- Under the [timed SPI contract](specs/spi-aperture.md) the minimum
  rises from four to five instruction classes at K = 3. With only tick
  29 guaranteed on a shortest bit, the [tight image](../evidence/E0103-spi-deadline/README.md)
  achieves the lower bound of 22 synchronized stationary samples.
- For [clocks that vary within a byte](../evidence/E0112-spi-window/README.md),
  v1 covers every 15–22 combination with four classes or 15–23
  with five, given the requester sampling window and early MOSI.
  Exact four-clock updates limit consecutive high choices from 15
  to two. The experimental preserving branch raises that to three.
  Its old program can falsely report DONE on an interruption.
  [D114](decisions/0114-separate-spi-clock-contracts.md) records the repair.
- With [MISO held through each high](../evidence/E0113-spi-ceiling/README.md)
  and correct from synchronized low age 2, the experimental engine
  reaches the 81-choice maximum at 7–87 clocks. It needs at least five
  classes. Its 121-word image halts on the 93rd stationary sample in
  the worst case. Even all nine v1 classes cannot serve that interval.
- [Rerouted experiments](../evidence/E0108-constant-state/README.md)
  price the minimal controllers at 48,101.6 and 51,231.4 µm² of cells.
  The [held reply layout](../evidence/E0114-held-route/README.md)
  uses 53,553.8 µm², saving 17.53% versus the full preserving engine.
  All retain the same die. The local flow omitted Magic DRC and
  KLayout XOR. The production lock is unchanged.
- The [seven-class controller](../evidence/E0116-seven-serial/README.md)
  preserves 1,052 archived SPI transactions. A new UART transmitter
  matches the signal and HALT. Its first dummy RX valid flag rises
  one clock late. The [97-word I²C program](../evidence/E0115-seven-i2c/README.md)
  completes the repeated START and read. Both simulators and the
  repaired gates agree on 294,352 public events across all three images.
- Six [UART training frames](../evidence/E0117-uart-training/README.md)
  before two live bytes force WAIT and LOOP at 434 steps per cell.
  Paired with last-tick SPI as separate programs, this gives a
  unique seven-family minimum.
- [Two isolated designs](../evidence/E0118-dense-store/README.md)
  execute 255 words in the existing SRAM. The first write to each
  word must append in order. Both simulators matched all 393,006
  public clocks. [The two repaired layouts](../evidence/E0119-dense-route/README.md)
  each save 118 flip-flops against their respective 128-word references.
  The full and seven-class designs save 16.05% and 18.43% of standard
  cells by area. Across both chips 2,571,889 clocks matched on each
  RTL simulator and the selected functional gates. Same die outline.
  Production remains 128 words.
- The [byte-to-reply compiler](../evidence/E0120-byte-reply/README.md)
  fits all binary decisions on a stable, aligned byte into 250 words
  with both retry paths. A single off-center tick can silently change
  the reply. [A3](../evidence/E0121-timed-choice/README.md) keeps
  the correct reply and deadline on all 30,720 off-center trials.
  It fits every nine-bit binary function and both retry paths in
  237 words. The same instruction runs a 27-word four-pin detector
  without serial framing. [The repaired A3 layout](../evidence/E0122-choice-route/README.md)
  keeps 219 flip-flops. Against A2 it costs 5.10% more standard-cell
  area and 20.53% more wire. The RTL simulators and functional gates
  each matched 1,485,002 public clocks.
- [Centered A2](../evidence/E0123-center-layout/README.md) can still
  serve some difficult byte functions using only the data centers.
  The worst case in the fixed layout is exactly 281 words. A fitting
  255-word image executes at PC 254 and survives all 504 interruptions.
- [Timed rows](../evidence/E0124-timed-rows/README.md) need 50 engine
  bits and 601 generic cells in the corrected B1 design. Three proofs,
  all instruction encodings, 4,288 timers and 114,313 public edges
  passed. Keep the 0x22 engine unchanged.
- [B1 standalone](../evidence/E0125-rows-standalone/README.md) needs
  67 words to recover the exact late-input transfer. Earliest
  stationary release and HALT are 18 and 19 synchronized samples.
  A 48-word program on the same engine sends sixteen training frames
  and two arbitrary live bytes.
- [A 249-row B1 service](../evidence/E0128-rows-bridge/README.md)
  fits any binary function of nine command bits. Sharing a clock
  test saves 16 rows and preserves both retries. The model and both
  RTL simulators agree on 1,779,061 public edges. The same engine
  runs a 25-row coincidence detector.
- [B2](../evidence/E0131-staged-rows/README.md) writes the old scratch
  byte to TX0 on the same edge as a new sample. Three inductions and
  539,415 public edges per RTL simulator passed. All five deliberately
  broken implementations failed on the predicted edge. The isolated
  engine still has 50 state bits. It completes the
  [two-way exchange](../evidence/E0132-payload-exchange/README.md) that
  [no B1 image can](../evidence/E0130-payload-bound/README.md). Routed cost is G59.
- For [one isolated arrival](../evidence/E0111-four-capture/README.md)
  in 50 million samples plus absence, three, four and five synchronized
  copies respectively need eight, two and zero fixed count pins under
  the terminal readout rules. Physical synchronization remains untested.

Run `python -B tools/verify_resident_research.py` to check the records.
Try the [offline lab](../experiments/spi_window/LAB.md) with
`python -B tools/spi_window.py --widths 15 23 --out build/first-retry`.
On a configured board, the next measurement is the same interrupted
transfer and fresh RX readback. Keep the submission, hardware lock,
owner checkpoints and published v0.2 record unchanged.

**2026-12-13 G10 requalification and resident-v1 restart.** The [G10 handoff](programme/handoffs/G10-status.json) was refreshed after nine focused tests and a fresh three-workload run; the original records are [archived](../evidence/E0087-scientific-workloads-and-v2-rfc/history/2026-12-07/). The read-only G11 audit passed with 78 tests, and E0077's write-up now matches the original proof runner. The [resident-program restart baseline](../experiments/event_program/warm-rearm-baseline.md) separates a host-serviced restart on frozen v1 from autonomous rearm on post-submission v2. No RTL, qualification input or release-tag changes.

**2026-12-09 PR #19 netlist ZIP codec guard (local validation).** `read_bounded_netlist`
now accepts only stored/DEFLATE members before opening content. BZIP2/LZMA
archives with understated sizes are rejected before decompressor creation;
all eight protocol-pack oracle tests pass on Python 3.9.6 and 3.14.10, and the
retained netlist digest plus all 20 production inputs remain intact. The pinned
Linux workbench is unavailable on this host; no RTL/physical rerun is claimed.

**2026-12-09 G11 verifier maintenance.** Canonical audits read report, decision, index and handoff bytes from one Git revision. Use `--working-tree` for draft checks. Draft runs cannot publish E0088.

**2026-12-09 PR #21 lone-surrogate follow-up.** Adapted records now preserve
escaped lone surrogates through compact UTF-8 handoff, with escaped bytes counted
against both resource limits. Four new regressions failed before repair; all
47 astronomy tests and a fresh G8 demo now pass. Earlier evidence is archived
unchanged and the G8 handoff is refreshed. Next: review the published repair;
the inherited G10 requalification remains a separate follow-up.

**2026-12-09 PR #21 merge sync with `main` (`038dfd2`).** Resolved the sole
text conflict by retaining both the astronomy repair and G11 verifier notes.
All 78 focused tests across astronomy and the incoming security fixes pass;
Docker `make doctor` and `make check` pass. G8's current handoff remains valid.
The handoff audit finds two stale G10 hashes (`casper_sync_adapter.py` and
`test_scientific_workloads.py`) already present on `main`; the merge preserves
those upstream changes and does not relabel historical E0087 evidence.
Next executable follow-up: requalify G10 and issue its fresh handoff.

**2026-12-09 PR #21 astronomy reader repair.** Unicode limits now count code
points in both readers, and adapter handoffs use compact UTF-8 JSON while
preserving byte and frame-gap bounds. All **43 astronomy tests pass**; a fresh
G8 demo and `v1.0.0` release audit pass. Original E0085 evidence is archived
unchanged, with current source hashes bound by the regenerated G8 handoff.
`make doctor` and `make check` pass in the locked Docker workbench. The full
programme audit passes (`74` tests, `PASS_G11_PROGRAMMABILITY_RESEARCH_REPORT`),
and the coordinator reports `ALL_GOALS_COMPLETE`. Next: review the local PR
repair diff for publication.
See the [requalification record](../evidence/E0085-astronomy-timestamp-demo/requalification-2026-12-09.md).

**2026-12-07 DV Signoff Pack Complete (`E0089` / `D92`, `E0090` / `D93`, `D94` Studio Verification Lab, [verification.md](verification.md) Overhaul & TeamCity `DVSignoffAudits`; `v1.0.0` frozen silicon unchanged).**
- **`E0089` (`D92` — 30-Mutant 3-Layer RTL Mutation Kill Matrix):** Scored 30 realistic RTL bugs across all 5 frozen `src/*.v` modules on isolated temporary copies inside `protocol-emulator-asic-workbench:2026-07-29` (`156.5 s`, `BASELINE` `0` mismatches across `26,046` directed + `8,951` fuzz vectors + `7/7` SymbiYosys Z3 proofs): **Layer 1 Directed `29/30` (`96.67%`)**, **Layer 2 40-Seed Differential Fuzzer `28/30` (`93.33%`)**, **Layer 3 SymbiYosys + Z3 Formal `24/30` (`80.00%`)**, **Combined Union `30/30` (`100.00%`, `0` survivors)** — proving non-redundant 3-layer complementarity (`M27` provably masked at public pins and caught solely by formal; `M17` caught by directed + formal; 6 engine mutants caught by simulation outside scoped formal). Host audit: `9/9` pytest tests (`test/test_rtl_mutation.py`).
- **`E0090` (`D93` — Verilator 5.051 RTL Coverage + 282,271-Edge Adversarial Bus Fuzzer):** Compiled frozen `src/*.v` with `--coverage-line --coverage-toggle --coverage-expr` inside the locked workbench (`13.41 s`), differentially verifying **282,271 Verilator↔Python edges with `0` mismatches** (`trace_sha256` byte-exact Linux↔Windows) across 40 adversarial protocol/peer stress scenarios + 240 seeded randomized full-ISA programs: **`63/63` (`100.00%`) functional covergroups** across 8 covergroups and raw Verilator `src/*.v` coverage of **`95.71%` Line (`67/70`)**, **`98.31%` Branch (`116/118`)**, **`99.78%` Toggle (`2,750/2,756`)**, and **`96.11%` MC/DC Expr (`173/180`)** with all `18` uncovered points audited down to exact Verilog lines (`0` unexplained reachable gaps). [Corrected 25 December 2026](../evidence/E0090-verilator-coverage-and-bus-fuzzer/correction-2026-12-25.md): expression coverage is `94.69%` (`214/226`) with `23` uncovered points; the original parser skipped 46 points. Host audit: `6/6` pytest tests (`test/test_dv_coverage_fuzzer.py`).
- **`D94` (Interactive Verification & DV Lab in React 19 Silicon Studio):** Added `VerificationDVView.tsx` + opt-in fault injection in `od128_engine.mjs` (`6` real `E0089` mutants selectable live in browser with first-diverging cycle inspector, XOR highlights, and dual-trace canvas; `fault='NONE'` 100% bit-exact across 13 repo programs), passing TS 7 (`0` errors), Vite 8, `24/24` Atlas, `4/4` Pages, Playwright dark/light Chromium (`0` console/page errors), and `tools/verify_v1_release.py --with-browser` (`PASS_V1_RELEASE_READINESS_AUDIT`).
- **Docs & TeamCity Sync:** Overhauled [docs/verification.md](verification.md) into a 6-pillar DV scorecard covering `E0045`–`E0090`, synchronized [docs/submission.md](submission.md) and [docs/ai-use.md](ai-use.md), and added reusable 12th Linux job `DVSignoffAudits` to [`.teamcity.yml`](../.teamcity.yml) / [docs/teamcity.md](teamcity.md).

**2026-12-07 Programmability Research Programme `v0.2` Complete (`G7`–`G11` / `E0084`–`E0088` / `D87`–`D91`; `v1.0.0` frozen silicon unchanged).**
- **Wave 3 Closure & Report (`G11` / [`D91`](decisions/0091-g11-programmability-research-report.md) / [`E0088`](../evidence/E0088-programmability-research-report/README.md)):** Published the version-specific synthesis report [`docs/reports/programmability-research-v0.2-report.md`](reports/programmability-research-v0.2-report.md) (with `R1`–`R5` matrix, consolidated `25`-workload taxonomy/provenance table, dedicated Negative Results & Falsified Assumptions dossier, R5 `v2` RFC summary, and SAAO/CASPER Peer Critique & External Collaboration Readiness Gate) and shipped the one-command verifier [`tools/verify_research_programme.py`](../tools/verify_research_programme.py) (`PASS_G11_PROGRAMMABILITY_RESEARCH_REPORT`, verifying DAG integrity, cryptographic handoffs `G7`–`G11`, live read-only `G7`–`G10` re-execution, programme pytest suite, report/rollup checks, and full `tools/verify_v1_release.py` zero-regression audit).
- **Wave 1 (`G7`–`G9`) & Wave 2 (`G10`) Verified Deliverables (`0` RTL edits on frozen `v1.0.0` `45c55f7` / `0x22`):**
  - **`G7` ([`D87`](decisions/0087-g7-v1-capability-inventory.md) / [`E0084`](../evidence/E0084-v1-capability-inventory/README.md)):** Froze [`docs/research/v1-capability-inventory.{md,json}`](research/v1-capability-inventory.md) (`21` workloads: `11` `REPRESENTABLE_ON_V1`, `3` `REPRESENTABLE_WITH_HOST_ADAPTER`, `6` `UNSUPPORTED_BY_V1_ISA`, `1` `INCONCLUSIVE`; `12` protocol/waveform families + `2` `E0070` event profiles; `27` re-assembled binaries `<= 126/128` words; `20/20` locked physical inputs, `v0.1.0`/`v0.1.1`/`v1.0.0` tags, and `42` `E0045`–`E0083` manifests verified).
  - **`G8` ([`D88`](decisions/0088-g8-astronomy-timestamp-demo.md) / [`E0085`](../evidence/E0085-astronomy-timestamp-demo/README.md)):** Delivered Track 1 (`OFFLINE_SYNTHETIC_FIXTURE`) `astro-ts-v1` offline verifier covering `6/6` verdicts with `0.0` Python↔Node R3 delta, `2/2` R2 CSV/JSON parity, conventional baseline comparison (`4` missed faults + `1` conflated drift), and `7` fail-closed negative controls; plus Track 2 (`MODEL_SIMULATION`) `25/128`-word `optical_witness_trigger.asm` verified bit-exact across `od128_sim.py` and `od128_engine.mjs`.
  - **`G9` ([`D89`](decisions/0089-g9-comparative-programmable-io.md) / [`E0086`](../evidence/E0086-comparative-programmable-io/README.md)):** Published 4-axis PIO/FlexIO/Sail comparison ([`comparative-programmable-io.md`](research/comparative-programmable-io.md), `6`-source `comparative-source-lock.json`) and Sail-inspired [`od128-isa-reference-v1.json`](specs/od128-isa-reference-v1.json) (`9` exact opcodes, `18/18` 3-way encoding parity, `196` Py↔JS conformance edges, `0` mismatches, `415` checkpoints).
  - **`G10` ([`D90`](decisions/0090-g10-scientific-workloads-and-v2-rfc.md) / [`E0087`](../evidence/E0087-scientific-workloads-and-v2-rfc/README.md)):** Evaluated `3` distinct benign domains (`WL_EDU_PULSE_DELAY_BENCH` `34/128w` `REPRESENTABLE_ON_V1`, `WL_SCI_CASPER_SYNC_ADAPTER` `24/128w` `REPRESENTABLE_WITH_HOST_ADAPTER`, `WL_BOUNDARY_CONTINUOUS_RING_STAMPER` `UNSUPPORTED_BY_V1_ISA` with `4` ISA obstructions + `3` live probes) and adopted R5 [`docs/research/v2-evolution-rfc.md`](research/v2-evolution-rfc.md) recommending **`PROPOSE_BOUNDED_V2_BRANCH`** (`0x23`) strictly **after** the **18 January 2027** submission deadline (`v1.0.0` `0x22` remains 100% frozen; fabricated silicon, flight/radiation/live-observatory accuracy, SAAO/CASPER collaboration suitability, and `G6` owner teach-back remain `NOT_EVALUATED`).

**2026-12-07 Post-`v1.0.0` Programmability Research Programme (`D86`, `G7`–`G11` parallel/chained DAG ready; `v1.0.0` frozen silicon unchanged).**
- **D86 (`G7`–`G11` Research Programme Setup):** Reviewed and revised [Programmability as a research substrate — Research specification v0.2](https://docs.google.com/document/d/1s6fgl5HiN8o1RkjdIvv0A8agxz9ShSYYFK5fIGMyyNg/edit?tab=t.0) (grounding Section 02 in verified `v1.0.0` boundaries, tightening R1–R5 acceptance/negative-control rules, splitting the astronomy case into software Track 1 vs. frozen-`v1.0.0` substrate Track 2, operationalizing the 4-axis PIO/FlexIO/Sail comparison, and restructuring Stages A–D into a 3-wave DAG) and adopted [`docs/programme/goal-graph.json`](programme/goal-graph.json), frozen specs [`docs/specs/g7`–`g11`](programme/README.md), and coordinator CLI [`tools/programme_goals.py`](../tools/programme_goals.py) + [`test/test_programme_goals.py`](../test/test_programme_goals.py). **Wave 1 (`G7`, `G8`, `G9`)** is strictly non-overlapping (pre-reserved `E0084`–`E0086`, `D87`–`D89`, zero shared-index writes) so all three goals can run simultaneously in separate sessions or sequentially via `--chain`, unlocking **Wave 2 (`G10`, `E0087`)** → **Wave 3 (`G11`, `E0088`)** via SHA-256 verified handoff receipts while keeping all 20 locked `v1.0.0` physical inputs untouched.

**2026-12-07 `v1.0.0` competition submission readiness (`D84` / [E0082](../evidence/E0082-v1-audio-lighting-protocols/README.md), `D85` / [E0083](../evidence/E0083-v1-release-readiness-audit/README.md)) & tape-out signoff suite (`D81`–`D83` / `E0079`–`E0081`).**
- **E0082 (`D84` — Retained Frozen `v0.1.0` Silicon + 12 Zero-RTL Protocol Families):** Decided to retain the exact frozen `v0.1.0` (`45c55f7`, `0x22`, `20/20` locked physical inputs) as the `v1.0.0` tape-out silicon (keeping `od128-min` & `council 2'b11` as full-flow routed 130 nm CMOS5L ablations) and qualified two additional real-world protocols in firmware alone across Icarus RTL (`9.83 s`), Verilator RTL (`23.93 s`), and the submitted `v0.1.0` CMOS5L gate-level netlist (`2a0304ae...`, `22.76 s`) with **16/16 byte-for-byte identical public-pin traces**: **Philips I²S Stereo Digital Audio** (`30` words, `1.000 MHz` zero-jitter `25/25`-clk `BCLK`, exact Philips 1-BCLK WS-to-MSB delay, arbitrary Left `TX0` / Right `TX1` PCM) and **ANSI E1.11 DMX512-A Stage Lighting** (`18` words, exact `92.00 µs` BREAK, `12.00 µs` MAB, `250.000 kbaud` `8N2`, Null Start Code `0x00` + arbitrary Dimmer Slots `TX0` / `TX1`), plus live wire-level peers in the React 19 Silicon Studio (`21` presets, `13` programs bit-exact cross-checked in JS).
- **E0083 (`D85` — One-Command Judge Verifier & `v1.0.0` Release Sync):** Added [`tools/verify_v1_release.py`](../tools/verify_v1_release.py) (`PASS_V1_RELEASE_READINESS_AUDIT`, verifying all 20 locked inputs, 16 headline evidence manifests `E0045`–`E0082`, Studio/Atlas parity, host Python, JS engine, Atlas 24, Pages 4, and Playwright Chromium UI in 15 s), prepared [`docs/releases/v1.0.0.md`](releases/v1.0.0.md), and synchronized `README.md`, `docs/submission.md`, `docs/info.md`, `docs/ai-use.md`, and `site/index.html`.
- **E0079 (Final-ODB 144-Bridge PDN, OpenROAD PDNSim 5-Scenario Stress Sweep, Severed-Bridge Ablation & DC EM):** Verified on the exact final `27.48 MB` `v0.1.0` post-route/post-fill ODB (`77bb30a71ccc0ea6...`): **`104/104`** SRAM supply pin rectangles covered (`0` shorts), all **`144`** custom Metal4 SRAM collar bridges (`72` `VPWR` + `72` `VGND`) intact, min opposite-net Metal4 spacing **`0.3 µm`**, and `92,923` `VPWR` / `92,922` `VGND` nodes mapped (`0.2380 mV` / `0.1880 mV` nominal). Under `100%` synthetic toggle surge at `1.08 V` (`4.890 mW`), combined `VPWR+VGND` sag is **`1.4990 mV` (`0.139%`)**, and surgically deleting `108/144` (`75%`) custom bridges in a scratch ODB raises combined sag by **`+24.7%`** (`1.4990 → 1.8690 mV`, VPWR `+19.3%`, VGND `+31.5%`), causally proving the custom collar. Distributed across the `36` parallel `2.1 µm` SRAM `VPWR` columns, surge DC current density is `0.05989 mA/µm` (**`16.7×`** below conservative `1.0 mA/µm` AlCu EM limit; **`33.5×`** nominal).
- **E0080 (Physical CTS Clock-Tree Graph, 3-Corner Skew, Industrial OCV Failure Cliffs & SI/Antenna):** Extracted the physical clock tree from final ODB: **`76` active CTS buffers + `28` dummy loads**, max depth `7`, driving `353` FFs + `1` SRAM `A_CLK` (`458` routed branches). 3-corner OpenSTA FF skew = **`186.08 ps`** Slow (`818.1..1004.1 ps`, SRAM `A_CLK = 873.78 ps`), **`121.80 ps`** Typ, **`81.29 ps`** Fast. Industrial symmetric OCV sweep (`±0%..±45%`) locates BOTH exact failure cliffs: **50 MHz Slow Setup cliff = `±42.24%`** (`8.4×` baseline `±5%`), **Fast Hold cliff = `±13.08%`** (`2.6×` baseline `±5%`, identifying hold as the tighter intra-die variation margin). Worst slow signal slew = **`1.6679 ns`** (`0` max-slew/cap/fanout DRV violations); process antenna repair cleared **`7` pre-repair Metal3 I/O net violations → `0`** using `12` stage-46 repair diodes (`15` total `sg13cmos5l_antennanp` in GDS).
- **E0081 (KLayout 2D Local CMP Density, 3-Chip Official IHP KLayout DRC & Adversarial Critical-Path SDF):**
  - **2D Local CMP (`18×8` `100 µm` tiles + `800 µm` IHP sliding windows):** `Activ` (`40.81%`), `GatPoly` (`36.85%`), and `Metal1` (`43.74%`) already meet IHP foundry density specs pre-fill; upper BEOL (`Metal2` `3.33%`, `Metal3` `4.08%`, `Metal4` `16.01%` peaking at `48.6%` over the 144 SRAM bridges) shows **`0` max-density overfill violations** anywhere on the die, leaving clean headroom for shuttle CMP fill.
  - **Independent Official IHP SG13CMOS5L KLayout DRC (`ihp-sg13cmos5l.drc`, `327` rule categories):** **`0` violations** across all 3 routed chips — `v0.1.0` (`422.9 s`, freshly executed in E0081), `od128-min` (`415.1 s`), and `council 2'b11` (`406.7 s`).
  - **Pure Clock-Launched Adversarial Critical-Path SDF (`A_DOUT[24] → 22 gates → _7498_/D`):** Directly toggling `dut._7498_.D` (`15` pure clock-launched transitions) yields `_7498_/D` arrival = **`12.200 ns`** Slow (breakdown at **`100.0 MHz`**, `25 MHz` earlier than E0078's simple `SET` chain; vs OpenSTA `14.818 ns` / `69.42 MHz`), **`7.240 ns`** Typ (breakdown **`166.67 MHz`**, `33.3 MHz` earlier than E0078), and **`4.520 ns`** Fast (clean through `200.0 MHz`).
- **React 19 + TypeScript 7 Silicon Studio (`web/src/studio/` → `site/studio/`):** Unified **6-tab React 19 shell** combining Live Lab, 130 nm Die X-Ray (with **3 live physical die overlays**: OpenROAD PDNSim 2D IR-drop heatmap + 144 custom Metal4 SRAM bridges, 76-buffer/354-sink physical CTS clock-tree graph, and 18×8 KLayout local CMP density heatmap), PVT Fmax & Z3, Lower Levels, **Tape-Out Signoff** (`SignoffView.tsx` with interactive OCV failure-cliff and 3-corner CTS skew-histogram canvases), and the embedded **Protocol Atlas** (`AtlasEmbeddedView.tsx` hosting Architecture, Cycles, Evidence & Progress with hash deep-links). Added matching **Showcase ↔ Atlas ↔ Silicon Studio** switchers across standalone `/atlas/` (`web/src/App.tsx`), `/studio/`, and `/` (`site/index.html`), and updated `.github/workflows/pages.yaml` to build and test both Atlas and Studio on deploy.
- **Python developer tooling:** Pyrefly 1.5.2 is configured as an optional type check for maintained Python sources; it is separate from RTL and physical qualification.
- **E0077 (Formal RTL-to-Placed-and-Routed CMOS5L Equivalence Proof):** Closed the `Yosys.EQY` gap skipped in E0047 (upstream LibreLane skips EQY on `ihp-sg13cmos5l`) by synthesizing Liberty-derived formal Verilog models for all `50` SG13CMOS5L stdcells, everting all `RM_IHPSG13_1P_256x32` SRAM boundary pins via `expose -evert`, and proving sequential + combinational equivalence (`Yosys equiv_make + equiv_induct -seq 1 + equiv_simple + equiv_status -assert`) across all three routed chips: `v0.1.0` (`532/532` proven, `0` unproven, `22.54 s`), `od128-min` (`516/516` proven, `0` unproven, `21.56 s`), and `council 2'b11` (`532/532` proven, `0` unproven, `25.71 s`), plus a negative-control single-gate mutant (`_3780_` `inv_1→buf_1`) immediately caught (`388` unproven `$equiv` cells).
- **E0078 (GDSII Mask Audit, Magic SPICE Transistors, SPEF RC, DEF Metal2–4 & 3-Corner SDF Timed Sim):**
  - **KLayout 0.30.12 (`klayout.db`):** Audited all `10` physical lithography mask layers across all three 10 MB GDS files (`v0.1.0`: `458,825` Metal1 shapes at `43.74%` density, `2,942,874` contacts, `16.01%` Metal4 density).
  - **Magic SPICE + Pinned PDK Transistor Inventory (`v0.1.0`):** `92,922` layout instances (`4.31 MB` SPICE, Netgen LVS `0` errors) = **`265,850` physical MOSFETs** (`36,306` in `4,679` active stdcells, **`59,144`** in the `RM_IHPSG13_1P_256x32` 6T SRAM CDL, `170,400` in `85,200` decap cells) totaling **`560.39 mm`** of 130 nm gate channel width.
  - **SPEF Parasitics (`6.28 MB`) & DEF Metal2–4 Tracks:** `4,687` routed nets totaling **`38.76 pF`** wire cap (`1.41 pF` clock tree) and **`737.39 kΩ`** wire resistance; extracted real Metal2 (`79.78 mm`), Metal3 (`127.89 mm`), and Metal4 (`19.31 mm`) routed wire segments across all 3 chips.
  - **3-Corner SDF Timed Gate-Level Simulation (`Icarus -gspecify`):** Annotated `4,233` timed cells / `13,788` `IOPATH`s (`0` SDF errors, including SRAM `A_CLK→A_DOUT`): Slow 50 MHz `T_co = 1.330..2.470 ns` (skew `1.140 ns`, breakdown at **`125.0 MHz`**); Typ `T_co = 0.830..1.570 ns` (skew `0.740 ns`, breakdown at **`200.0 MHz`**); Fast `T_co = 0.540..1.020 ns` (skew `0.480 ns`, clean through `200.0 MHz`).
- 2026-12-09 (PR #22, SILICON-T01). The characterization script quotes Tcl paths and passes the startup directory to Docker. OpenSTA 2.7.0 loaded a small netlist, SPEF and SDC from a directory containing Tcl syntax without executing the embedded command. E0074 remains the source for timing results.
- **E0074 (`v0.1.0` OpenSTA 2.7.0 + DEF die extraction):** Characterized the exact submitted `v0.1.0` routed netlist + 6.28 MB SPEF + 14.1 MB DEF across all 3 IHP SG13CMOS5L PVT corners: Full-chip `Fmax` = **`69.42 MHz`** slow (`1.08 V, 125 °C`), **`89.98 MHz`** typ (`1.20 V, 25 °C`, core R2R `112.16 MHz`), **`98.94 MHz`** fast (`1.32 V, −40/−55 °C`, core R2R `172.88 MHz`); fast-corner hold-uncertainty cliff = **`0.371 ns`**; primary slow-corner bottleneck identified at RTL level as `store.program_memory/A_DOUT[24]` (`5.4155 ns` SRAM access = 38.8% of active path) → 22 comb gates (`8.4573 ns`) + RC (`0.0707 ns`) → `_7498_` (`store.read_present`); typical 50 MHz power = `1.652 mW` (`0.482 mW` at 12.5 MHz); all 4,680 active placed cells + SRAM macro + 43 I/O pins extracted.
- **E0075 (Full-flow 130 nm LibreLane `SramPortsClassic` PnR + post-route GL sim):** Placed and routed BOTH top E0072 candidates on the exact 8×4 die + `256×32` SRAM macro (`0` Route DRC, `0` KLayout DRC, `0` Netgen LVS, `0` 3-corner timing/DRV violations):
  - `minimal_complete_7op` (`od128-min`, 7-op): mapped saving (`−13.47%`) compressed after real PnR to **`−5.75%` routed stdcell area** (`57,766.9` vs `61,294.1 µm²`), while cutting **routed wirelength `−12.22%`** (`199.24` vs `226.97 mm`), `−16` FFs (`337`), boosting slow `Fmax` **`69.42` → `71.73 MHz`** (+463 ps) and typ `Fmax` **`89.98` → `95.99 MHz`**, lowering 50 MHz typ power `−3.5%` (`1.594 mW`), and passing **7/7 post-route gate-level checks** (`nl_sha=4d5aabc5eec9`). **Upgrades `H3` falsification to full placed-and-routed CMOS5L silicon.**
  - `council_non_abort_waitpin` (`WAIT_PIN[25:24]=2'b11`): **inverted sign after real PnR** from `−0.82%` mapped to **`+5.28%` routed stdcell area** (`64,529.1 µm²`), **`+13.32%` wirelength** (`257.22 mm`), and **`63.82 MHz` slow `Fmax`** (critical path moved to `store.program_memory` `A_ADDR`), while still passing Verilator lint, `+0` FFs (`353`), 0 DRC/LVS/STA violations (`+4.33 ns` slow slack @ 50 MHz), and **6/6 post-route gate-level checks** (`nl_sha=ff70095b7e36`) running the 88-word dynamic-`TX0` SPI Mode-0 target with 100 ns CS-abort release.
- **E0076 (`tools/temporal_compiler.py` Z3 4.15.5 SMT compiler):** Proved exact physical-clock feasibility lower bounds (**WS2812B 800 kHz min clock = `5.00 MHz`**, UNSAT ≤ `4.75 MHz`, FabricFox `12.50 MHz` SAT with `+100 ns` margin; **Manchester 0-skew `H_min = 5` clks** → max `5.00 Mbit/s` @ 50 MHz, `6.942 Mbit/s` @ 69.42 MHz; **10BASE-T 10 Mbit/s UNSAT** at 50 / 69.42 / 89.98 MHz, ≥ `100 MHz` required) and synthesized 10 timing-certified binaries across `12.5–89.98 MHz` matching real Icarus production RTL (`src/*.v`) **10/10 edge-for-edge**.
- **React 19 + TypeScript 7 + Vite 8 Silicon Studio (`web/src/studio/` → `site/studio/`):** Built a modular strict-TypeScript React 19 application alongside Protocol Atlas (`npm run build:studio`, leaving `web/dist/` untouched), combining the bit-exact 9-op assembler + simulator (`od128_engine.mjs`, 0-mismatch against `tools/od128_sim.py` across all 11 repo programs), 7 live wire-level hardware peers, a **3-chip 130 nm Die X-Ray with real routed Metal2–Metal4 DEF wire layers** & animated critical path, PVT `Fmax`/Power/Z3 charts, and a dedicated **Lower Levels** cockpit displaying E0077 formal proofs + caught mutant, E0078 3-corner SDF timed sweep, KLayout GDSII mask densities, Magic SPICE MOSFET inventory, and SPEF top-10 capacitive/Elmore-RC nets. All 20 locked physical inputs of `v0.1.0` remain unchanged (`PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM`).

**2026-12-06 IHP CMOS5L ISA Pareto frontier (`D74` / [E0072](../evidence/E0072-isa-pareto-ablation/README.md)) & full-ISA simulator + Z3 formal proofs (`D75` / [E0073](../evidence/E0073-full-isa-sim-and-formal/README.md)).** Mapped 10 isolated complete-chip ISA variants on the pinned IHP 130 nm SG13CMOS5L PDK (`reference` reproduces E0049's `44,717.8158 µm²` / `353` FFs exactly): `minimal_complete_7op` (`od128-min`, removing `SHIFT_BURST` + `SHIFT_STEP`) falsifies `H3` by cutting logic `−13.47%` (`−6,024.75 µm²`, `−16` FFs) while keeping all 10/10 protocol families within 128 words (verified functionally in Icarus: UART TX 16w, PS/2 RX 25w, Manchester CDR RX 73w, I²C 97w); `gpio_only_5op_floor` bounds the full serial-shifter cost at `13,230.42 µm²` (`14.04%` of total chip area, 55 FFs); and `council_non_abort_waitpin` (`WAIT_PIN[25:24]=2'b11`) breaks the formally proved Abort-Coupling Obstruction at `+0` FFs / `−368.74 µm²`, unlocking an 88-word full-duplex dynamic-`TX0` SPI Mode-0 target with 100 ns CS-abort release. Added zero-dependency host simulator `tools/od128_sim.py` (VCD export; 0 mismatches across 30,053 Icarus/Verilator RTL edges and 9,087 submitted-netlist edges) plus SymbiYosys + Z3 unbounded k-induction proofs of T1/T2/T3 + 5 covers + caught mutant on unchanged `src/m1_engine.v`. All 15 Chromium Playwright Atlas tests also passed after the `SET` decode fix; `v0.1.0` frozen hardware and all 20 locked inputs remain unchanged.

**2026-12-06 self-clocking Manchester TX/CDR RX & Atlas `SET` decode fix (`D73` / [E0071](../evidence/E0071-manchester-cdr/README.md)).** Qualified two zero-RTL firmware programs on the unchanged frozen `v0.1.0` core (`20/20` locked physical inputs verified identical): `manchester_tx.asm` (92 words, 1.000 Mbit/s arbitrary-`TX0` G.E. Thomas Manchester with exact 0-clock half-bit skew and constant-time HALT at edge 539 using non-destructive mid-shift `WAIT_PIN(on_timeout=skip)`, `LOOP(count=0)`, and bidirectional pad self-sensing) and `manchester_rx.asm` (65 words, single-wire per-bit CDR tracking +19.0% fast `H=21` to −13.8% slow `H=29` clock drift with zero external clock wire and automatic Manchester coding-violation rejection). All 24 public-pin cases (TX, RX/CDR, 8 negative controls, and 4 end-to-end TX→RX self-loopbacks) matched byte for byte across Icarus RTL (7.05 s), Verilator RTL (39.48 s), and the submitted `v0.1.0` CMOS5L gate-level netlist (`2a0304ae...`, 11.45 s). Separately caught and fixed a silent `SET` bit-field swap (`oe`/`value`) in `web/src/model.ts` and locked `test/test_atlas_model.mjs` directly against `tools/assembler.py` (24/24 Atlas tests + 4/4 Pages checks passing).

**2026-12-03 CI monitoring.** TeamCity has separate jobs for firmware tests, frozen inputs, firmware examples, event compiler tests, event bundles and SPI evidence. [Run graph and artifact guide](teamcity.md)

**2026-12-03 programmability.** Bounded event profiles now compile to loadable firmware. A detector fixture and a redundant feed fixture matched independent pin expectations across three digital backends. They use 14 and 13 of 128 words respectively. [Program guide](../experiments/event_program/README.md) · [E0070](../evidence/E0070-event-program/README.md)

**2026-12-03 SPI verification.** A depth-three tree missed the worst
release in both held-out commands at a budget of 20 tests. Three known
worst-case schedules reproduced on both RTL simulators and the submitted
netlist. Keep the full sweep and use the three traces for quick engineering
replays. [Experiment and commands](../evidence/E0069-spi-test-selection/README.md)

Updated **2026-12-02**. **Submission readiness, CI health, and shuttle-policy audit refreshed; `v0.1.0` frozen hardware unchanged.**
- **GitHub Pages published (`6491dbd`, run [46951263120](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/46951263120)):** Published the static judge-ready showcase at [https://kg-khangelani.github.io/protocol-emulator-asic/](https://kg-khangelani.github.io/protocol-emulator-asic/) paired with the unmodified interactive Protocol Atlas at [`/atlas/`](https://kg-khangelani.github.io/protocol-emulator-asic/atlas/) via SHA-pinned `.github/workflows/pages.yaml`, `tools/build_pages.mjs`, and `test/test_pages_site.mjs`. Verified locally (23 Atlas unit tests, 15 Atlas Playwright tests, 3 Pages tests, Chromium light/dark desktop+mobile QA, `check_project.py`) and on the live HTTPS deployment (HTTP 200, theme sync into `/atlas/`, zero console/network errors).
- **Path 1 firmware versatility pack qualified (`D70` / [E0068](../evidence/E0068-protocol-versatility-pack/README.md)):** Added three new zero-RTL protocols on the unchanged frozen `v0.1.0` core — `ws2812b_tx.asm` (18 words, 800 kHz pulse-width NZR), `jtag_tap_scan.asm` (60 words, 1 MHz IEEE 1149.1 4-wire TAP scan), and `ps2_rx.asm` (24 words, real-time 12.5 kHz externally clocked open-drain RX). All 24 positive and negative public-pin cases passed with byte-for-byte identical trace hashes across Icarus RTL (14.8 s), Verilator RTL (28.0 s), and the submitted `v0.1.0` CMOS5L gate-level netlist (`2a0304ae...`, 26.1 s), with a dedicated CI workflow (`.github/workflows/protocol-pack.yaml`) and guide ([docs/protocol-pack.md](protocol-pack.md)).
- **Atlas CI restored (`baf6cae`):** Fixed hypothesis-summary parsing in `tools/export_atlas.mjs`, regenerated `web/src/data/atlas.json`, and updated data/Playwright tests (23/23 unit tests + 15/15 Chromium checks passing locally; CI had been failing since Nov 25).
- **Shuttle-policy & rule audit (`335cfe1`):** Rechecked the Jane Street announcement on 2026-12-02 (byte-identical HTML to Nov 14/24; final form still forthcoming in [rule-reviews/2026-12-02.json](research/rule-reviews/2026-12-02.json)) and audited our `SramPortsClassic` / `sram_magicrc.tcl` setup against `TinyTapeout/ttihp-cmos5l-sram-example@15ac9bc`, `tt-gds-action@ttihp27a`, and `tt-support-tools@01145c3` ([shuttle-policy-audit-2026-12-02.md](research/shuttle-policy-audit-2026-12-02.md)). Root-level LibreLane plugins, custom `PDN_CFG`, full-height Metal4 port trimming, and KLayout-as-authority DRC align with Tiny Tapeout's official CMOS5L SRAM pattern; `ttihp27a` has zero hardening/precheck/PDK changes since our qualified pin.
- **Front-door docs & owner defense walkthrough (`004e2d8`, `4e58309`):** Streamlined [README.md](../README.md), refreshed stale status in the Tiny Tapeout datasheet ([docs/info.md](info.md)) and [docs/submission.md](submission.md), and added the end-to-end [`od128-sram-defense.md`](learning/od128-sram-defense.md) guide without altering `docs/learning/progress.json`.
- **Bench scope capped under [D69](decisions/0069-prioritize-submission-readiness-and-live-demo.md):** Calibrated iCE40 FPGA pad-turnoff instrumentation (`SPI-TARGET-T04`, `BENCH-T01` analog branch current, `I2C-BENCH-T01` threshold crossings) is deferred rather than blocking submission readiness or spending on scope gear that characterizes an FPGA surrogate rather than IHP 130 nm silicon. G1–G5 are complete; G6 remains pending owner teach-back. Hard deadline: **2027-01-18** (package check **2027-01-11**).

### Prior 2026-11-26 FabricFox and local-bench checkpoint

**Both physical SPI inputs still read the previous bit at all 24 opposite-bias reselections on FabricFox board 4.** The FPGA had commanded MISO off and every fresh transaction decoded correctly. Calibrated receiver measurements and the two real 1-Wire sensor power configurations remain open (electrical pad-turnoff characterization deferred under D69).
G1–G5 are complete. G6 is deferred until requested by the owner under
[D52](decisions/0052-engineering-first-powered-loader.md). Hard deadline: **2027-01-18**.

The Pico-only sensor test is ready for the two local devices. An RP2350B
read both programmed ROMs in both power-response modes and decoded 17
slots at the tapped pin. A late change from zero to one was rejected
after the waveform had been saved. The standalone command can match
the two real ROMs to the FPGA trials when the parts arrive.
[E0066 fixture results and local commands](../evidence/E0066-pico-sensor-reference/README.md)

In 100 SPI trials, the output-enable witness fell 392 ns after the selected
aborts. Four matched clock controls each recorded 200 GPIO28 transitions
with the clock running, zero while parked, and 200 after restart. The receiver
level on this branch cannot identify when the FPGA stopped driving it. The
next handoff test needs driven and released reference currents on a measured
load. [E0065 measurements, raw captures and replay](../evidence/E0065-spi-branch-bias/README.md)

A local bench can use the three existing FPGA images. All 26 project pads reach
J2/J3 on a Lattice ICE40UP5K-B-EVN. Two decoded-header simulations passed the
UART, SPI, I²C and modeled 1-Wire trials using the original Pico's GPIO map.
All four Pico sensor-test modes cross-compiled. Physical receiver measurements
await the wired boards, two sensors and calibrated branch instruments.
[E0063 wiring, results and acquisition commands](../evidence/E0063-local-breakout/README.md) · [Western Cape stock and quotes](research/western-cape-bench.md)

In the council's reference circuit, the standard probes on the locally
listed Siglent scope can leave current above the uncertainty-adjusted
release band for 59–77 ns after instantaneous turnoff at 13–17 pF per node.
The 480 ns remote SPI case had only 56 ns of digital clearance at its
tightest. Obtain known immediate and delayed traces on the loaded fixture
before judging physical pin release. [E0067 probe estimate and controls](../evidence/E0067-probe-loading/README.md)

Four complete sessions on FabricFox board 4 gave 16 successful I²C reads
and eight timeouts. At the nominal 12.5 MHz FPGA clock every timeout reached
HALT 4.00016 ms after SCL release, within one 160 ns sample period of the
deadline. A first restart failed because SDA was low when the native target
was re-enabled. Resetting the receiver between trials allowed both boundary
repeats to finish. Keep the 96-word image selected and check bus idle with
the target connected before retrying. [E0064 timing, failure and raw captures](../evidence/E0064-i2c-target-stretch/README.md)

At 50 MHz the 108-word candidate moved commanded SDA changes from 20–40 ns to
500–520 ns after falling SCL in the original transaction. Both images kept
the same SCL, transaction boundaries and HALT timing in all 172 matched cases.
The 171-clock adverse control returned the right byte while violating the
data-valid limit. [E0058 digital evidence and replay](../evidence/E0058-i2c-guard/README.md)

In nine further sessions the FPGA command showed 76 SCL transitions for
each of 36 reads and 20 for each of 18 missing addresses. GPIO19 had the
same counts. GPIO27 recorded 3,482 sub-500 ns intervals while the FPGA
held SCL released. Moving the native I2C1 peripheral to GPIO18/19 gave
12/12 complete raw decodes at those actual SDA/SCL pins across two captures.
The competing physical explanations require simultaneous voltages and a known
load. Use GPIO18/19 for the digital fixture and keep the 96-word release selected.
[E0060 physical crossover, timings and raw data](../evidence/E0060-i2c-receiver/README.md)

The 85-word 1-Wire image produced a 500 µs reset on all four physical trials
that started with DQ high. With DQ already low, both trials issued no reset.
All six halted with the error marker and sent zero command slots. Eight
modeled sensor responses passed at the same 12.5 MHz FPGA target. The
RP2350 peer subsequently decoded both command bytes in all twelve physical
17-slot trials. It accepted eight, returned both bit values, and withheld its
zero in four controls. In those controls the FPGA read the pulled-up bus as a
one. Measurements with externally powered and parasite-powered DS18B20s and
calibrated SPI MISO and UART turnoff remain open.
[E0061 physical controls and RTL positives](../evidence/E0061-onewire-board-controls/README.md) · [E0062 physical commands and replies](../evidence/E0062-onewire-peer/README.md) · [Western Cape bench sources](research/western-cape-bench.md)

In the first 12.5 MHz FPGA study, the native RP2350B target returned all 12 requested
bytes and all six missing-address controls produced NACK. Neither firmware
image passed the unfiltered clock-edge check at the original GPIO27 observation point.
[E0059 waveforms and decision](../evidence/E0059-remote-i2c/README.md) · [Western Cape bench sources](research/western-cape-bench.md)

The 126-word SPI target recovered from aborts and clock stalls on board 4
at a bounded requester rate. At the original 160 ns handoff and 2 µs
timeout the 12.5 MHz board missed both requirements.

On the physical board, the first fourfold-slower requester returned 384/384
fresh bytes and reached a released timeout in 5.544–5.984 µs in all 32
stalls. In ten aborts MISO still showed the preceding bit just before CS rose.
Moving that edge 32 ns later gave 384/384 complete passes. The MISO
output-enable witness fell 264–416 ns after abort. At the fastest scaled
rate, a 424 ns gap gave at least 8 ns digital clearance on the tested grid.
Two runs at 480 ns gave at least 56 ns. All 64 slower standalone aborts
also released with SCK held fixed high or low. At the original requester
timing, 0/384 complete handoffs and 0/32 selected-stall timeouts passed.
The RP2350 sampled the MISO pad and a second pin carrying the FPGA's actual
enable signal. The next electrical test needs a calibrated drive-state
measurement on the target branch.
[E0057 board measurements, gap sweep and raw captures](../evidence/E0057-remote-spi/README.md)

In the 50 MHz digital models, the selected firmware passed the 736 original schedules and 1,952 additional
phase, timing and data trials. All 384 original reselections returned the correct
fresh byte after releasing MISO in 61–99 ns. All 32 selected-clock pauses reached
a released timeout in 1.383–1.493 µs. The largest release time on the extended
abort grid was 140 ns against a 160 ns test deadline. Two instruction words
remain free. The result supports the two literal mode-0 replies on the existing
VM. Receiver-end timing still needs an equipped fixture.
[E0056 firmware, measurements and reproduction](../evidence/E0056-spi-target-watchdog/README.md)

Both named FabricFox boards were online on 25 November SAST. The public
interfaces and wiring identified no calibrated probe on the UART target
branch. The earlier SPI comparison ran 736 shared schedules per program.
The revised VM released MISO in 61–99 ns and delivered every fresh reply.
It failed all 32 cases where the clock paused but chip select stayed low.
The original VM passed those timeouts and failed all 384 full reselections.
The one-state-machine PIO target passed normal transfers and failed full
reselections. Thirty selected submitted-netlist traces matched the VM RTL.
[E0055 measurements and instrument access](../evidence/E0055-spi-target-comparison/README.md)

The RP2350's crystal clock drove the transmitter. The FPGA's internal oscillator
clocked the receiver while GPIO16 stayed high. Both boards passed with a fixed
27,649-baud preset before any adjustment. Three complete sessions, including a
fresh repeat, delivered all 15 valid pairs and rejected all six malformed pairs.
The clock and data were captured together. The largest observed host bound was
216 µs against a shortest conservative budget of 353.648 µs. [E0054 physical results and retained failures](../evidence/E0054-separate-oscillators/README.md)

In the preceding shared-oscillator study, twenty valid batches passed and four malformed batches were rejected across
24 physical trials at −2.0095%, nominal and +2.0216% transmitter baud. At
the fast point the pad capture measured 4,254 receiver clocks between frame
starts and the largest host bound was 112 µs against 340.32 µs allowed.
The remote instrument search found no verified target-branch probe. [E0053 results, raw digital captures and instrument access](../evidence/E0053-uart-baud-offsets/README.md)

In the earlier exact-rate trial the container used the Welland public lab to load the E0051 configuration
onto two iCE40UP5Ks. Both read back the 32-byte receiver and delivered
`96 69` and `3C A5` at the 12.5 MHz target, about 28,802 baud. Either faulty
stop bit prevented delivery. The largest observed host-service bound was
109 µs against 347.2 µs allowed. Commanded release and driven high gave the
same weak-bias readings on both fixtures. [E0052 physical evidence](../evidence/E0052-remote-uart/README.md) · [E0051 offline reproduction and failed 50 MHz route](../evidence/E0051-fabricfox-uart/README.md)

The [cold-start command](programming.md#cold-load-the-selected-chip-in-simulation)
at `550065b` verifies all 32 program bytes on a continuously selected device,
hands the shared pins to the UART peer and receives `96 69`. The clean
Verilator RTL and Icarus submitted-netlist comparisons matched all 55 G3
and twenty applicable G5 cases, including the same 75 raw traces across
backends. The controller rejected all four injected faults before reporting a
successful launch, and a fresh cold load passed.
All twenty qualified physical inputs match both releases. [E0050](../evidence/E0050-powered-cold-loader/README.md)

The next physical milestone is to resolve the target's drive state and
turnaround time with a calibrated target-branch measurement.
The [submission packet](submission.md) now distinguishes the release macro
plan from the continuously selected command. Review the final form by the
11 January package checkpoint and again before filing.

The [24 November technical review council](reports/2026-11-24-technical-review-council.md)
and [E0049](../evidence/E0049-review-council/README.md) checked the two releases,
the submitted G4 netlist and the limits of the programmable architecture.
Keeping the user design powered through the staged load reproduces all 55 G3
records, 1,160 I²C cases and twenty applicable G5 cases under their stated digital
conditions. A new SPI target exposes a stalled-clock abort failure. The
[D51 disposition](decisions/0051-review-council-next-steps.md) ranks a
user-invocable powered cold transport first for engineering, with an equipped
receiver-end test first when a suitable bench window and actual peer exist.

[D50](decisions/0050-bounded-firmware-waveform-replay.md) freezes one triggered
digital stimulus and a controlled two-clock edge shift, with zero RTL changes.
The [G5 contract](specs/g5-waveform-replay.md) fixes the programs, literal trace,
21 public cases and two-working-day budget before execution.
[E0048](../evidence/E0048-waveform-replay/README.md) now qualifies all cases in
both simulators and a clean clone, with five expected rejections. The trace
moves only the selected edge by two clocks, and the complete G3 guard passes.
All 366 producing inputs and five rehashed bad-evidence controls pass audit.
Native Windows/Linux compiled bytes agree. The documented standalone bundle
also passes on both platforms, with four byte-identical release assets.
[v0.1.1](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v0.1.1)
now publishes the software milestone. All 22 public assets, the original
publisher execution, matching registry identity and ten tag workflows / 23
jobs pass [publication audit](../evidence/E0048-waveform-replay/publication/README.md).
The [completion audit](../evidence/E0048-waveform-replay/completion-audit.json)
closes all three G5 checks within the frozen cap. G4's 35 assets, tag, release
title/body and historical evidence are unchanged.

**G1-G4 COMPLETE.** [Stable v0.1.0](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v0.1.0)
publishes release source `5bdc0e6b6449a829a5da1f8f9a8060257e974843` and the matching verified workbench image.
[E0047](../evidence/E0047-g4-submission-candidate/README.md) retains two clean
official production builds at frozen physical source `45c55f7`. Each passes
all required physical/electrical checks, ten prechecks and eighteen actual-netlist
public groups. Windows/Linux replay and nine corruption controls per run pass.
Netlists, geometry except standard timestamps, timing/area, recorded stages and
public records reproduce; all twenty physical inputs remain unchanged.

Fresh program-tool CI binds all 352 verification inputs and 53 compiled files.
Windows/Linux packaging produces 17 byte-identical assets; the standalone
bundle rebuilds thirteen examples into 52 identical files. All 35 public assets,
435 bundle members and matching release/source/image identities are verified.
All nine tag workflows / 22 jobs pass. The [publication audit](../evidence/E0047-g4-submission-candidate/publication/README.md)
and [completion audit](../evidence/E0047-g4-submission-candidate/completion-audit.json)
close all five G4 checks. The rejected checksum-order comparison and local Docker
startup failures remain retained; isolated Linux CI supplied the required replays.

The [submission packet](submission.md) and current architecture/ISA, toolchain,
verification and AI-use guides are ready. The announcement was rechecked on
2026-11-24: response timestamps changed, but its HTML matches November 14
byte for byte. The [comparison](research/rule-reviews/2026-11-24.json) records
the observation; the final form is still forthcoming. The current submission
packet now includes G5's qualified waveform example and software release.
No competition entry has been sent. G5 supplies the qualified optional
firmware example; G6 owner fluency remains pending.

G3 delivers a versioned assembler,
inspectable timing listings and public load/readback/run examples around the
unchanged qualified instruction contract. [E0046](../evidence/E0046-program-toolchain/README.md)
retains thirteen byte-compatible examples, 55 identical public cases in each
simulator (15 expected rejections), 53 identical Windows/Linux artifacts and
147 passing repository tests. The [guide](programming.md) provides the actual
commands and pin-level plan. Clean clone and run43393826878 at `0297655` now
pass the same checks; all 351 producing inputs and the original CI archives
pass audit. Alpha.7 publishes 23 anonymously verified assets and the matching
workbench image. All 73 toolchain bundle members, both original CI archives,
platform-independent packaging and standalone example rebuilds pass. All nine
tag workflows / 22 jobs pass. The [completion audit](../evidence/E0046-program-toolchain/completion-audit.json)
closes G3 on 2026-11-13. Final submission readiness and owner fluency remain separate.

E0045 retains complete
run43348171110 at clean 94a3082: GDS, all ten prechecks and all eighteen public
netlist groups pass. Its six original ZIPs contain 1,713 files; the audit retains
55 exact producing inputs and passes on Windows and pinned Linux. Five deliberate
corruptions are rejected. The submitted netlist exactly matches the corrected
two-simulator pair; every SPI/I2C/boundary/abort record is unchanged. All required
physical conditions pass, with 5.5958856909900625 ns setup and
0.12079138031701087 ns hold slack at the 20 ns target.

D48 now adopts all 20 qualified physical input files byte for byte. Clean
actual-default-command run43361418837 at 75c1e7d passes all eight stages,
both thirty-group RTL suites, current and historical formal checks, and two
fresh 127-test executions. Its original 1,922-file ZIP, 329 producing inputs
and actual immutable container identity pass audit; the retained Linux replay
reproduces every result and member hash. Physical regeneration reproduces the
exact adopted files. Alpha.6 publishes the qualified milestone: all 28 assets
were downloaded anonymously and hashed, 1,369 curated members match the
release commit, public image/source/version identities match, and all eight
tag workflows pass. The [completion audit](../evidence/E0045-g2-sram-qualification/completion-audit.json)
closes every G2 requirement. D47 exposes
54 existing full-height supply rectangles and preserves every conductor,
instance and public signal pin. D46's exact two-file rule alignment and original
complete checker remain explicit. Earlier run43337581691 still fails its 148
pin-span checks, and run43320295442 still fails its 36 original Magic findings;
their complete original records are unchanged.

The atlas now displays the qualified 353-register-bit/8,192-SRAM-bit production
source and 128 logical words. All 23 data/model tests, fifteen desktop/mobile
browser tests and the application build pass. Missing/changed qualification
records and raw source-byte changes are rejected. E0045/adoption retains the
local results; UI0002 preserves the preceding unqualified preview.

## Retained progression (historical checkpoints)

Engineering goal **G1 COMPLETE**: current-rule physical qualification and the
P/compact10 decision, covering M3-T01/M3-T02/M5-T01. **G2 is active**: shared-core
UART/SPI/I2C qualification. D37/E0035 advances experimental od128: both simulators
agree on 1,160 complete I2C records and pass the twelve existing public UART/SPI/
kernel groups, with 1,052 unchanged SPI records. Current boundary tests and
scoped instruction proofs pass; cleanup equivalence connects the measured and
current RTL. E0036 audits the clean 31ebf82 CI archives: both candidates now
pass the full I2C matrix in both simulators, including literal255's previously
missing full second run. E0036 now audits all actual-store words: 652/1,287
assertions pass unbounded induction, with checked reset-reachable mutations.
All five clean d3c340f CI gates now pass and their downloaded artifacts are
audited, including one complete 100-task store run. The exact eighteen-group
physical selection passes both RTL simulators. Under the unchanged pinned
8x4 flow, literal255 fails placement with
111.564% adjusted utilization. od128 maps to 39,806 cells / 564,744.3984 square
micrometres, then fails global routing with GRT-0228 congestion. Its precheck
and netlist jobs are skipped; E0036 retains the verified archives and logs.
Physical qualification, integration and publication remain open; production
is unchanged. Historical experiment generators now use a hash-checked E0020
archive, preserving every existing candidate's source bytes before production
integration. This input relocation changes no chip behavior.

E0044 now also freezes D34's physical base from qualified G1 source 29f4b73.
All nine physical profiles retain identical source/configuration bytes; the
358-file replay and all 118 repository tests pass. Two controls prove future
production settings cannot change the comparisons and changed archive bytes
are rejected. Current production configuration and physical locks are unchanged.

D38/E0037 starts the separate `od128-lanes` trial. Its exact store now passes
all 652 assertions, both checked reset-reachable mutations and nine audit
controls. Both simulators pass all eighteen public groups with identical
reference records, and the retained evidence replay passes. All seven e5eef5b
CI jobs pass and both new-candidate archives are audited. The pinned physical
run43241097269 at 869ee34 fails global routing with GRT-0228 congestion.
The verified original archives show 40,242 mapped cells / 561,244.4208 square
micrometres: only 0.620% less mapped area than the original od128, despite
the roughly 10% generic cell reduction. Precheck and netlist jobs are skipped.
E0037 retains the exact failure, runtime/source/configuration audit and logs.
Original candidates and failures stay frozen.

A separate bounded shared-read screen reduces D38's generic cells from 24,391
to 15,211 with unchanged state. Conditional store equivalence and subsequent
reset-reachable complete-chip equivalence pass: every actual state bit and all
24 public output bits are compared. D39/E0038 now reproduces that exact source
as `od128-shared`. Its fresh complete-chip proof/reset base passes, and both
simulators observe all three deliberate read-path faults against a passing
baseline. Both simulators now pass all eighteen public groups with identical
reference records. The retained 1,030-file replay, ten audit-corruption controls
and physical staging preflight pass. All nine b774915 CI jobs pass and both
shared-candidate original ZIPs are audited. Physical run43249867361 at 426cea1
maps to 34,683 cells / 477,788.2578 square micrometres, 15.3974% less mapped
area than original od128, but fails global routing with GRT-0228 congestion.
E0038 retains verified original archives, runtime/source/configuration identities
and the failure; precheck/netlist jobs are skipped. Investigate the remaining
routing bottleneck while preserving capacity, behavior and physical gates.
Integration and publication remain open.

D41/E0040 completes the bounded banked-read screen. All 4,109 store state
bits and 54 outputs pass temporal equivalence and an independent reset base;
both simulators pass port-driven checks and expose the deliberate high-bank
alias. Whole-chip generic cells rise from 15,211 to 15,593, with unchanged
state. The matched pinned mapped screen reproduces D39's earlier cost exactly;
the banked candidate increases area by 5.20216% to 502,643.5722 square micrometres.
Set it aside without a routed trial. E0041 retains a 1,200-second clock-spacing
diagnostic timeout at extra iteration 40/50, with no final congestion result.
The separately declared 2,400-second follow-up completes in 867.548 seconds,
but has 159,781 overflow and 152.09% Metal3 usage. Stop the clock-spacing-only
branch. The pinned PDK's synchronous SRAM is the next implementation lead;
its loading/fetch timing and reset semantics need explicit design and proof.
Physical qualification stays open.

D42/E0042 implements the isolated 0x22 SRAM candidate: 128 logical words,
explicitly clocked program-byte reads, reset-valid bits, a word-zero shadow
and next-PC fetch. The compositional engine proof covers all 128 state and
128 original output bits; two whole-chip 120-second timeouts remain retained.
The complete vendor 8,192-bit digital memory passes arbitrary-logical-word
induction, four coverage witnesses and a checked stale-lane counterexample.
Both simulators pass store-port checks and expose all four deliberate faults.
The 22 historical default groups still pass in both; 114 repository checks
pass, and the retained engine/store replay passes. Both simulators now pass
all 30 SRAM groups and every unchanged reference record, plus the 44-byte bank
control. Icarus takes 922.396 seconds; Verilator takes 457.304 seconds. The
994-file regression replay passes. Matched pinned mapping reproduces D39's
477,788.2578 square-micrometre reference exactly. SRAM uses 53,089.7598 of
standard cells plus the real 49,488.4992 macro: 102,578.259 total, 78.5306% lower.
Its mapped netlist has one real SRAM and 353 flip-flops; connections and exact
library areas are audited. All 144 retained mapping files replay successfully.
There are no latch, width, mapping or synthesis errors; the macro header's
timescale causes 106 documented lint warnings. Next, remove that irrelevant
header directive and declare/test physical power and layout integration.
All three clean-checkout SRAM CI jobs and the original-archive audit now pass:
1,359 retained files bind actual proofs, both 30-group suites, exact source,
unchanged records and each producing job's loaded runtime. No routed/timing, precheck or actual
netlist qualification is claimed. Production remains unchanged.

D43/E0043's native power trial fails: 104 SRAM supply rectangles have no
routed overlap, with external stripes ending 0.480 micrometres short. The
separately declared repair adds exactly 144 short outer-edge Metal4 segments,
preserving instance/placement/net/pin identity and the internal blockages.
All supply rectangles then overlap the correct net and both fresh power-grid
checks pass. The 260-file replay rebuilds the exact database hash and reruns
both checks. The header timescale cleanup also removes all lint warnings
without changing any of the five RTL files. Two explicit added stages now pass
a fresh 31.625-second pilot and reproduce the exact repaired database; all
80 original stages remain in order. The first full run clears routing but has
nine extracted SRAM-input slew violations. Enabling the existing post-route
repair changes no cells and leaves the same failure. Both are rejected and
their remaining checks deliberately stopped, with outcomes retained. A 0.4 ns
diagnostic fails its stricter target. Nine local native input buffers clear
the fresh typical estimated violations and pass full connectivity comparison;
two actual wiring faults are detected. The 1,744-file replay passes. A third
fresh full run with these buffers clears all extracted slew/capacitance/fanout
limits at all three declared model sets, with positive setup/hold margins,
zero routing DRC and zero antenna violations. Later manufacturing checks and
the complete local actual-netlist tests remain pending. The portable official
setup reproduces the exact power database in 39.324 seconds, rejects six
resolved-configuration faults and passes its 742-file retained replay. Doctor
and all 114 repository checks pass. Launch and audit the separate `gds-sram`
workflow under the original pinned inputs and limits.
All three 95120d8 SRAM CI jobs
and their three original ZIPs pass the complete semantic/source/runtime audit.
Full physical qualification remains open.

D44/E0044 adds the exact SRAM source/model profile to normal verification.
Lint, generic synthesis, RTL harness smoke and all 116 repository checks pass.
All eleven current formal stages pass, including the new prefetch invariant
and its inspected wrong-bit counterexample. Two preparation failures are
retained and corrected. The combined formal command then times out on the
historical engine proof at its unchanged 300-second limit; no aggregate PASS
is written. The 2,154-file replay verifies the current results and rejects
that incomplete aggregate. Complete `sram-current` CI passes at
13660ac/run43309369604: all eight stages, the separate historical baseline
and both fresh 116-check executions pass. The original 1,928-file ZIP,
295 exact inputs and actual runtime pass audit and retained Linux replay.
The current counterexample inspector now preserves waveform bytes on Windows
and Linux. E0044 retains the real-witness comparison and old-code failure
control; both fresh retained replays pass with identical observations.
Official `gds-sram` run43303867849 at 2bd2688 fails with 58,327 Magic DRC
reports and an LVS pin mismatch followed by a JSON-escaping error; precheck
and netlist jobs are skipped. Diagnosis identifies 17 real public-pin/power
overlaps, so the local full trials are rejected and deliberately stopped.
The pinned vendor SRAM import settings also remove 232 false subcell reports
while preserving detection of an injected Metal2 defect; full-chip checks
remain required after the power fix. The local routed Icarus run passes all
18 groups and exact public records. Verilator's first functional attempt fails on loader state.
A cell-level probe identifies its unsupported delayed-reset alias and a
separate simulation adapter matches 1,025 original-cell observations, while
a stuck-reset control produces 249 mismatches. The identical-netlist follow-up
passes all eighteen groups. Both simulators reproduce all 1,052 SPI, 1,160 I2C,
four boundary and 36 abort records; the 1,145-file replay passes. This is the
old trial 03 netlist, whose physical layout is rejected. The corrected
submitted netlist, manufacturing checks and publication remain open;
production is unchanged.

D45 now retains and replays the original 961-file failed official archive
pair and 342 diagnostic files. Native core-bounded stripes pass a fresh
38.405-second power pilot, both grid checks and all 43 unchanged fixed public
pin rectangles. Native replay detects all 24 old clearance violations
(17 overlaps) and passes the corrected geometry and both fresh grids.
The complete guarded rerun preserves every original acceptance check.
The portable guarded staging rehearsal passes in 41.669 seconds, reproduces
the exact fixed-pin database and rejects eight actual configuration faults.
Its 369-file archive and native replay pass; the official workflow now uses
that setup. Complete manufacturing, official precheck and submitted-netlist
qualification remain required.

Trial 05's separate native LVS diagnostic passes in 60.813 seconds: 4,717
matching nets, 4,684 matching devices, all 45 top-level pins and zero LVS
errors/illegal overlaps. Its 137-file archive and native replay pass; all 43
public pins also remain clear of power in the final routed database. This is
the original DEF/LEF and black-box macro comparison. Official run43320295442
at 2be7f5d is now rejected with 36 Magic contact findings; its electrical,
timing, power, pin-clearance and LVS conditions pass. Precheck/netlist jobs
are skipped. Its 1,027 original files and 42 frozen inputs pass audit. Native
geometry shows exactly the same 32 contact locations as the isolated diagnosis,
with four split report rectangles, and matches local trial 05 on all 28 layers.
The subsequent corrected manufacturing build passes; its independent
power-port precheck rejection is recorded at the top of this document.

The corrected trial 05 GDS also passes the pinned complete KLayout CMOS5L
rule-deck diagnostic in 550.779 seconds: the native report has 332 rule
categories and zero violations. Retained Windows and native Linux audits
verify the original precheck command, exact GDS, report and pinned rule hashes.
This uses the physical image's KLayout 0.30.12; the full official precheck
environment, its other nine checks and Magic DRC remain separate gates.

D46 diagnoses all 32 isolated-macro Magic contact findings against actual
GDS geometry. The pinned references permit the twelve 60 nm DigiBnd and
twenty 10 nm SRAM enclosures; Magic's corresponding limits disagree.
The foundry PDF supplies the DigiBnd rule but leaves SRAM unfinished; the
SRAM value comes from the pinned KLayout deck. An explicit two-file correction
clears the complete macro in 450.990 seconds. All 48 boundary cases and the
111-file native replay pass, including unchanged other-stage behavior and
wrong-reference rejection. The first off-grid expectation and preparation
failures remain retained. Complete-layout diagnostics are running. The
completed original-rule official result and all-layer geometry comparison
now justify enabling the rehearsed correction for fresh official qualification.
The optional portable alignment now passes a 78.771-second rehearsal with the
exact original corrected pin database. Twelve bad configurations, three
changed checker inputs and the 396-file native replay pass. Both initial
20-minute full-layout diagnostics remain incomplete; separately declared
one-hour follow-ups also time out after reaching full DRC, with no report.
Their receipts and 17-file replay preserve the inconclusive outcomes. Do not
extend these attempts; finish the already running corrected official flow.
Original qualification limits remain unchanged.

Native full trial 05 now completes all 84 stages in 9,381.393 seconds within
its original 10,800-second bound. It is rejected with the same byte-identical
36-finding report as the earlier official run; every other final physical
metric matches. Its 927-file completion replay passes without changing the
original generic failure receipt. The corrected routed netlist is now under
both simulators in a frozen 194-file workspace, each with a 10,800-second
limit and the previously validated Verilator reset-model adapter.

The official workflow now stages `--guarded --align-magic`, preserves all
84 stages and retains the actual startup/helper and rule identities. The
original guarded run remains rejected. A complete corrected run, all ten
official prechecks and the actual submitted-netlist tests remain required.
Fresh official run43337581691 is executing from clean source 232ee20; staging
passes. Later baseline-preservation changes do not alter that producing source.

An isolated production-integration probe passes 18 of the unchanged default
22 groups; four fail on obsolete eight-word/encoding assumptions, with three
direct-engine width warnings. E0038 retains that failed probe. Complete the
current-profile integration gates in specs/g2-production-integration.md;
production remains unchanged until the physical gate passes.

D40/E0039 prepares that source-matched profile. Both simulators pass all 30
current groups with exact reference records and the additional high-bank
control. Both still pass the 22 original groups on the historical source.
The initial source-bound current formal run and complete ten-task historical
formal run pass. The later normal-command temporal proof times out at 300
seconds; seven other stages pass and no aggregate PASS is written. The
1,717-file replay retains both outcomes. An isolated metadata-cache defect is
reproduced and fixed by always rerunning repository checks during collection.
All 114 checks pass after repair. The complete current-command CI now passes
at 8488738/run43267588725: the original 1,532-file ZIP, 250 exact inputs and
all eight stages are audited. Its current temporal proof takes 108.405 seconds
within the unchanged 300-second limit; collection reruns all 114 checks fresh.
The earlier local timeout stays retained. This prepares integration without
promoting the rejected layout.

The standard 869ee34 CI exposed a missing build-folder setup in a unit test.
6ec83ae fixes it; all 106 checks pass in a fresh snapshot and replacement test
CI run43242671340 passes. D39 adds a source-identity rejection check; all 107
checks at that revision pass. These fixes change no chip source or physical input.

Earlier G2 evidence: D36/E0032 freezes the I2C contract and independent
oracle: 19 groups pass with 3,902 reference/control observations and 53 retained
witnesses. Clock ownership, open drain, ACK/NACK, timing, stretching, final-edge
priority, cleanup, stale results and explicit aborts are checked. This is no
I2C DUT qualification. E0033's unchanged compact10 passes ten scoped public
records per simulator, with identical traces: a ten-word inline cleanup kernel
releases/HALTs within two clocks of expiry, while waits inside LOOP or without
timeout skip fault holding SDA. A literal write-wire list uses 122 words; the
real store rejects length eleven. That baseline qualified no complete transaction.
E0034 reuses SHIFT_STEP for receive in nine words, with zero TX pulling SCL
low while capturing SDA. Both simulators agree on 268 records: all bytes,
eight stretch positions and four rejected controls. Rate is 98,619.329 Hz;
that kernel omitted complete I2C framing and timeout cleanup. E0035 now compares
complete general branching/storage schedules and advances the smaller serial
option for the remaining store-proof and physical gates.
The owner requested commits throughout the work. See [six execution goals](goals.md) and
[D32](decisions/0032-goals-to-submission-readiness.md). Deferred learning task: **M0-T01**,
[GitHub issue #1](https://github.com/KG-khangelani/protocol-emulator-asic/issues/1).

**Physical decision: D35 selects compact10 as the experimental integration baseline.**
At frozen source 29f4b73, official run43173116485 passes GDS, every required
routed metric, all ten prechecks and all twelve real-netlist public groups.
The netlist reproduces 1,052 E0030 SPI records, including four expected
input-hold rejections. The reports and consumer logs identify the same submitted
layout/netlist archive and pinned PDK. Compact10 uses 76,230.2 square
micrometres of routed standard-cell area (6.30955% utilization); worst setup/hold
slack is +4.438054/+0.122590 ns under the declared 20 ns, three-corner model.

P/run43173112351 saves 13.1456% routed standard-cell area, but fails one
fanout limit: seven functional loads plus four antenna diodes against a limit
of eight. Its dependent jobs are skipped. The default-flow 30/37 fanout
failures and the jumper-only diagnostic's two antenna failures are preserved.
No threshold or clock was relaxed. Both complete chips include their loaders,
stores and support logic; P has eight words and compact10 ten. Their resolved
configuration, timing constraints and GDS tool/action identities match. This
does not reduce the fixed 8x4 die or demonstrate a maximum clock frequency.

[D35](decisions/0035-select-compact10-physical-pilot.md) and
[E0031](../evidence/E0031-8x4-physical-comparison/README.md) record the decision,
full source/artifact identities and compatibility limits. The manual GDS
workflow now defaults to the qualified compact10 pilot. The lock and evaluation
contract identify its exact result; production RTL remains unchanged. G1's
physical, comparison and publication gates are complete. The
[requirement-by-requirement audit](../evidence/E0031-8x4-physical-comparison/completion-audit.json)
records closure.

D31/E0030 still selects P within its isolated functional/generic comparison:
3,146 cells/412 state bits versus compact10 3,589/477. Its scoped instruction,
refinement and eight-word actual-program proofs do not prove compact10's
ten-word banked loader. Each candidate retains one declared failure in the
old twenty-group legacy suite. Compact10's loading/protocol coverage is
simulation evidence. SPI input-hold assumptions, historical formal timeouts
and negative controls remain explicit.

The [D34 functional audit](../evidence/E0031-8x4-physical-comparison/ci/d34/verification.json)
verifies the frozen source's full regression, all seven timed gates, 671
timed-comparison checksums and six unchanged E0030 public record sets. Its
[workbench publication](../evidence/E0031-8x4-physical-comparison/d34-workbench-verification.json)
has verified image/source identity and public access. Historical 6x4/M0
evidence and the separate pending owner-fluency gate remain unchanged.

Publication maintenance: [versioned research releases and the verification workbench
package](releases.md) are built by `.github/workflows/publish.yaml`. Workbench
updates publish after the locked verification ladder; version tags additionally
run focused SPI gates and publish release notes with digest/checksum assets.
Research release [v0.1.0-alpha.5](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v0.1.0-alpha.5)
publishes D35/E0031 at 19b7b16. Publication run43189132115 passes the locked
ladder, existing SPI controls and timed-GPIO comparison. All 28 asset downloads
and checksums are verified, including nine original physical archives and
425 curated evidence files identical to the release commit. The image digest,
source identity, version/source tags and anonymous access are verified. The
manifest/config bytes are hashed; layer permissions and declared sizes were
checked without downloading layer bodies. All six tag workflows pass.
See [publication verification](../evidence/E0031-8x4-physical-comparison/release-verification.json)
and the [tag regression audit](../evidence/E0031-8x4-physical-comparison/ci/alpha5/verification.json).
The main workbench update at the same source is
[verified separately](../evidence/E0031-8x4-physical-comparison/alpha5-main-workbench-verification.json).
Alpha.4 remains the historical functional/generic P comparison; its narrower
selection does not override D35's physical result.

Supporting app task: **UI-T01 source-backed Protocol atlas**. Direction APPROVED
on 2026-10-05 with dark mode, softer surface contrast and fewer borders.
PR9 was merged on 2026-10-14 at `ae13f6bfcfd3fe21cd937768bc9e1151f441379c`.
Its three post-merge workflows passed, including 18 source/model and 15 Chromium
checks; the exact integration record is on
[PR9](https://github.com/KG-khangelani/protocol-emulator-asic/pull/9).
The following October checkpoints are historical. This SPI slice changes no
visualizer source/data and claims no fresh local browser or device-access pass.
The bounded app candidate was delivered at `2160aeb` on 2026-10-05. Its original
build, 16 source/model and 13 Chromium results remain historical in
[UI0001](../evidence/UI0001-protocol-atlas/README.md) and its
[qualification record](../evidence/UI0001-protocol-atlas/qualification.json).
On 2026-10-14, synthetic failure fixtures exposed a PASS summary overriding
failed required CI outcomes and unverified records retaining positive workload
claims/metrics. Scoped exporter/view guards now reject those claims. Local
source fixtures pass 11/11; the production build, six focused Chromium cases
(two rerun after final mobile changes) and a production preview smoke across
four views at desktop/mobile sizes pass. Initial failures are retained; see the
[dated smoke record](../evidence/UI0001-protocol-atlas/smoke-20261014.json).
The owner authorized publication of the pending documentation and guard fixes
into then-draft [PR9](https://github.com/KG-khangelani/protocol-emulator-asic/pull/9),
which was subsequently explicitly authorized and merged.
The published head and fresh remote CI outcomes are tracked there; local passes
do not qualify a remote head. A local production preview was checked on
KhanCreate; access from the user's own device remains unverified. This is UI
evidence only and promotes no chip/learning gate. PR8 integration is tracked separately below.

Research question: What is the smallest computational substrate that can
efficiently express useful digital communication protocols under hard temporal constraints?

## Established

- **2026-12-09 Pages security.** The [Pages regression test](../test/test_pages_site.mjs) checks that both jobs require a push to `main`, checkout uses the triggering commit, and only deployment receives write permissions. See PAGES-T01.
- E0027 freezes a four-mode SPI pin/timing contract and independent oracle.
  Seven boundary/mutation tests and6,176 positive reference cases pass.
  Delaying SAMPLE can absorb one WAIT under an explicit input-hold premise:
  modes0/2 fit8 words with correct idle-clock setup, while the examined phase1
  schedule uses10. Both simulators pass36 public cases each (26 accepted,
  10 expected rejections), with identical records. The new held images are
  checked on six payloads per mode/order; full four-mode RTL remains unqualified.
  Naive mode2 can return the correct byte while violating idle-before-CS;
  edge-only inputs falsify delayed capture. D28 keeps these boundaries separate.
  Clean implementation a3bfcea passes the expanded SPI CI gate; its artifact
  ZIP/source hashes and byte-identical local/remote records were verified.
  See [E0027](../evidence/E0027-four-mode-schedule-screen/README.md).

- E0026 qualifies actual-program sensitivity: unchanged baseline induction
  passes; wrong-public-MOSI and missing-first-input-premise controls produce
  reachable counterexamples at the intended assertions. Both simulators pass
  six public transactions each with identical records; early-SAMPLE firmware
  keeps correct external timing but returns0xd3/0xb4 for wire0x69 and is rejected.
  One terminal cover times out at180s; another is interrupted with no result.
  Initial simulator-import/source-drift failures are retained. D27 moves the
  next slice to a four-mode timing contract, without RTL promotion.
  Clean implementation0eaa54c passes the complete sensitivity CI gate
  (run43102775075); the retained artifact ZIP digest and every source hash
  were checked. See [E0026](../evidence/E0026-program-sensitivity/README.md).

- PR10 merged at `483df67` and all its post-merge workflows passed. PR8 merged
  at `7b2f746` after full PR CI passed at `996b967`; the merged tree is identical
  to that tested head. Newer SPI, atlas and evidence changes are preserved.
  The expanded SPI compatibility guard now requires all 20 legacy cases.
  Its earlier stale-count failure and a separate local formal timeout are
  retained; remote core formal passed. Current integration results are in
  [the integration addendum](../evidence/E0019-uart-rx-host-service/integration-20261111.md).

- E0025 resolves E0024's written actual eight-word normal-transaction claim by
  k-induction with proved loading/per-loop state invariants. The real loader,
  all256 program bits, data store, synchronizer and executor remain in the
  model; no input assumption is added and the original public driver/goals
  are preserved. One depth12/180s local attempt passes at induction step9,
  with base0..11. Four finite preflight witnesses pass after a retained generated
  declaration-order correction. D26 distinguishes this proof from bounded
  tests, formal covers, arbitrary firmware and physical/full-SPI qualification.
  E0024's timeouts remain unchanged historical INCONCLUSIVE observations.
- E0024 checks the actual public-loaded compact eight-word mode-0 program
  against independent external-pin timing expectations. Both simulators pass
  the original response envelope and a separately labelled ideal digital
  aperture/noise envelope. The actual synchronizer's scheduled transport rules
  pass induction; this is not a firmware/loader proof. Direct/reduced444-step
  full-chip SAT attempts time out and remain INCONCLUSIVE. D25 keeps these
  boundaries separate. An all-ones control exposed and repaired only the
  experimental acceptance guard's missing response-deadline check. Candidate
  and production RTL remain unchanged; no full-SPI/physical/learning promotion.
- E0023 qualifies the actual compact-copy public loader, program/data stores,
  synchronizer and executor together. Induction proves written integration
  safety with only initial chip reset; publicly loaded symbolic-byte witnesses
  check completion and final-capture-edge abort. Dual-simulator tests cover all
  40 abort cuts, old-result retention and reset/readback. Loader entry resets
  execution but preserves an old completed RX/valid; payload writes invalidate
  valid only, and chip reset erases storage. D24 retains a timeout, fixture error
  and expected falsification witnesses. Candidate and production are unchanged;
  no complete-SPI/physical/learning promotion follows. Exact-head CI is on PR11.
- E0022 proves written compact-executor phase properties by k-induction
  (configured depth8, successful step6) and legacy-only refinement (depth12,
  step10), assuming an initial sampled reset and the stated legacy fetch
  exclusion. All10 phase/3 legacy covers are reachable within depth40; two
  deliberate mutants retain expected FAIL counterexamples at steps4/14. No
  candidate or production RTL change was needed. D23 keeps this partial core
  qualification separate from integrated-chip, complete-SPI and physical claims.
  Initial UNKNOWN/status-parser failure and all witnesses remain in E0022.
- E0021 implements isolated compact and ten-word/banked phase candidates under
  the unchanged external oracle. Both pass four groups per simulator, including
  519 public-loaded transactions each. Whole-chip generic counts are baseline
  2,793 cells/410 bits, compact 3,107/412 and banked 3,403/477. Compact retains
  eight words and passes all 17 legacy groups; banked passes 16 and retains the
  declared length-nine compatibility failure. D22 selects compact for formal
  qualification, with production `src/` unchanged. Earlier failures and E0020's
  counterexample remain retained. PR11 later merged at `1383158`; this
  comparison itself makes no four-mode/physical/learning promotion.
- The 2026-11-03 continuation freezes a partial SPI host mode-0 contract and
  independent waveform oracle without importing PR8. Public-pin-loaded
  eight-word schedules generate exact 1 MHz-target SCK/CS/MOSI, but the late
  schedule reads `0xb4` instead of target `0x69` at a declared response with
  55 ns input setup. Icarus and Verilator reproduce this; the broad seed
  hypothesis is FAIL, not a full-SPI PASS. An isolated DRIVE/SAMPLE reference
  handles the latest response in the same 403 edges but uses ten words; the
  real eight-word/five-bit-byte-address loader rejects that capacity. E0020
  retains the counterexample, focused checks and reference-only cost limits.
- Official CMOS5L template retrieved; all 22 imported file blobs verified.
- Local Git `main` initialized with template import history.
- Public GitHub repository released after E0004 audit: https://github.com/KG-khangelani/protocol-emulator-asic
- Codex instructions, specifications, ledger, backlog and reproducibility commands created.
- M0 GPIO counter, cocotb tests and CI prepared.
- Local static checks pass; see `evidence/E0001-bootstrap/`.
- GitHub CI passed static, GPIO RTL regression, generic synthesis and docs build;
  see `evidence/E0002-ci/` for the tested source revision and result links.
- The E0002 CI ZIP is durably archived in the repository with a matching
  GitHub-reported SHA-256.
- Publication controls are enabled: GitHub secret scanning, push protection,
  Dependabot security updates and private vulnerability reporting.
- Docker Desktop is available locally: when opened, observed signed version
  4.92.0 runs Engine 29.8.0 on Linux/amd64, and E0015 passes all nine locked
  local evidence stages at a clean source revision. The owner clarified that
  Docker had simply been closed; no repair or runtime failure is claimed. Native
  Windows `make`, Icarus and Yosys remain absent by design.
- A locked Linux/amd64 Docker workbench provides exact-version checks, Verible
  lint, simulation and generic Yosys synthesis from Windows. E0005 records its
  initial Icarus validation; the current candidate also passes the same two
  tests locally with Verilator.
- The M0 formal suite locally proves the public-pin reset, count, wrap, hold,
  fixed-output, and ignored-input properties, reaches the wrap in a cover
  witness, and rejects an increment-by-two mutant.
- Locked fast GitHub run 36119276357 independently reproduces the full seven-stage
  ladder on a clean checkout: doctor, static, lint, Icarus, Verilator, formal,
  and generic synthesis all pass. E0007 durably retains the manifest, both JUnit
  results, formal logs, synthesis netlist, tool identities, and limitations.
- The first official CMOS5L run produced a GDS, positive setup/hold slack,
  zero reported route/Magic DRC and LVS errors, and passed every Tiny Tapeout
  precheck. See `evidence/E0003-cmos5l-first-run/`.
- The missing gate-level UDP model was added to `test/Makefile`; corrected
  official run 36111852179 passes GDS, both gate-level tests, and all nine
  prechecks. E0006 retains its metrics, hashes, raw summaries, and limitations.
- E0003 and E0006 have identical physical metrics and GDS geometry records.
  Their whole-file hashes differ because GDS timestamp records changed; this
  distinction is documented rather than reported as byte-for-byte reproduction.
- A scheduled read-only upstream canary reports when Tiny Tapeout's live CMOS5L
  action branch moves without changing the qualified pins. Its first remote run
  reports CURRENT and retains the observation in E0008.
- A fresh public-repository clone on Windows 11 passes the seven-stage locked
  ladder through the PowerShell wrapper with no native EDA commands on PATH.
  E0009 also confirms the physical-input byte hashes match Linux CI after LF
  checkout canonicalization.
- Clean repository-pinned physical run 36118046477 passes GDS generation, both
  gate-level tests, and all nine prechecks. E0010 records the exact source,
  action, support-tools, LibreLane, PDK, job, artifact, and report identities.
- E0006 and E0010 are two complete official physical-flow passes under the same
  resolved environment. Their metrics and 393,577-record GDS structures match;
  their exact GDS hashes differ only in 32 timestamp records. The technical M0
  physical gate is satisfied.
- `workbench.ps1 LearnM0` provides a read-only guided inspection of the archived
  RTL, fast verification, physical evidence, claim boundaries, and teach-back
  prompt. Its verification mode is part of the static check; it cannot mark
  owner fluency automatically.
- `workbench.ps1 LearnWaveform` reruns the real M0 Icarus regression as readable
  VCD, checks every rising edge against the transition table, rejects an
  intentionally corrupted edge, and prints the key reset/count/wrap/hold/resume
  rows without requiring a GUI waveform viewer.
- Clean GitHub run 36128227539 qualifies that learning command: both tests pass,
  all 1,561 rising edges match the declared M0 rule, and the intentional
  corruption is rejected. E0012 retains the exact waveform, log, JUnit report,
  manifest, hashes, and proof boundary; it does not satisfy owner teach-back.
- `workbench.ps1 LearnStatus` now exposes one conservative M0-M5 learning
  record: technical and fluency gates are separate, every criterion starts as
  `NOT_DEMONSTRATED`, and automation is forbidden from promoting human fluency.
- `workbench.ps1 LearnStatus` and `LearnM0` now have a Docker-independent,
  read-only host-Python path. Clean Windows job 108202843341 runs both lessons
  without invoking Docker; the companion locked Linux job retains all nine
  passing evidence stages. E0014 records the source, output, runner, jobs,
  artifact, annotations and claim boundary.
- With Docker Desktop opened, local run E0015 independently passes doctor,
  static, learning-status validation, lint, both simulators, the readable
  waveform, formal proof/cover/mutation, and generic synthesis. It does not
  rerun or replace the qualified E0006/E0010 physical results.
- Clean GitHub run 36130223560 passes all nine retained evidence stages and
  rejects a deliberately unearned fluency promotion. E0013 records the exact
  source, log, manifest, container identity and limitation; M0 fluency remains
  pending because validator integrity is not human understanding.
- Fast CI now pins Node 24-native setup-buildx v4.4.1 and build-push v7.4.0
  release commits. E0011 records a clean seven-stage pass, unchanged locked
  workbench image identity, successful artifact upload, and zero check
  annotations after the Node 20 warning was removed.
- GitHub now reports the pytest Dependabot alert as fixed after dependency-graph
  refresh recognized pytest 9.0.3; it was not manually dismissed.
- The pre-M1 architecture landscape now compares fixed RTL, PIO-style engines,
  the temporal-sequencer hypothesis and tiny CPUs against exact locked upstream
  sources. It makes no architecture selection and treats external result claims
  as `NOT_EVALUATED` until reproduced.
- The architecture evaluation contract now fixes complete-chip accounting,
  shared microkernel/protocol workloads, two-axis result labels, falsification
  gates and a non-weighted selection rule before candidate measurements exist.
  This completes R0 research without opening M1 or selecting an ISA.
- A proposed SET/WAIT/HALT execution contract now provides reviewable cycle
  tables, reset/enable priority, PC/GPIO/terminal-state behavior, and explicit
  verification obligations. Its Python model now serves as the independent
  oracle for the implemented M1 candidate; no M1 physical claim exists.
- By explicit owner decision, engineering now progresses independently from
  learning checkpoints; M0 fluency remains `PENDING` and unpromoted.
- The M1 candidate implements bounded SET/WAIT/HALT execution, safe FAULT,
  enable/reset priority, a provisional four-word preload, and independently
  checked pin traces. Local Icarus, Verilator, formal and generic synthesis pass.
- The constant preload is replaced by an eight-word public-pin store with byte
  writes, length commit, readback and bounded fetch. Local Icarus and Verilator
  each pass `P-RELOAD` for distinct programs A and B; store formal checks pass.
- Generic synthesis reports 1,879 abstract cells including 300 state elements,
  up from 225 cells for the preload candidate. This is a storage-cost screening
  result, not CMOS5L area or fit.
- The next M1 candidate adds a two-stage `uio_in` synchronizer and bounded
  `WAIT_PIN`. Both simulators pass five tests; engine/store/synchronizer formal
  proofs and covers pass; the wrong-WAIT mutant is rejected. Generic synthesis
  reports 1,985 abstract cells and 321 state elements. The shared loader/input
  pins require two disabled sampling edges before input-dependent execution.
  These are local pre-physical results, not `K-INPUT-WAIT` completion.
- Exact-head CI passes the synchronized input-wait milestone at `14a93b4`.
- A three-word, 96-used-bit public-pin-loaded `K-INPUT-WAIT` kernel now takes
  both event and timeout paths and reaches HALT at PC2 within six accepted
  execution edges. Reset erases it, the same image is reloaded/read back, and
  an independent public-pin trace distinguishes the paths. Both simulators and
  the full locked ladder pass locally. Generic synthesis reports 1,971 abstract
  cells and 322 state elements; this is screening, not physical evidence.
- Exact-head CI passes K-INPUT-WAIT at `f383744`.
- K-BOUNDED-LOOP was selected before K-SHIFT-8 because repetition is shared by
  every target protocol while shifting still lacks payload/readback contracts.
  A four-word public program passes counts 0, 1, 2 and 255 on both simulators;
  count 255 produces 510 body edges and HALTs on accepted edge 512. Formal
  checks cover loop setup, rewind, final exit, reset/freeze and invalid nesting.
  Generic synthesis after review fixes reports 2,175 abstract cells and 341 state elements: +204
  cells and +19 state bits over K-INPUT-WAIT, exactly matching the declared
  loop active/start/end/count state at the state-bit level.
- Independent review found and the candidate now fixes two release blockers:
  six-bit LOOP target arithmetic faults before a target above PC31 can alias by
  wrap, and cocotb initialization no longer requires direct-engine handles in
  `GL_TEST`. A lightweight GL-shaped RTL smoke verifies the harness boundary;
  it is not gate-netlist or physical-flow evidence.
- Exact-head CI and independent review passed the M1-T07 fixes; PR 2 was merged
  to `main` at `b3b73e6fc63b2b22c9f9bd2314fd9e7a97b6266a`.
- A post-merge evidence audit found that the 11 ns GL-shaped smoke overwrote
  `test/tb.fst`, which the collector then labelled as the full `rtl_icarus`
  waveform. M1-T08 gives the smoke a distinct FST, checkpoints
  the full regression before the smoke, rejects checksum or label drift, and
  archives each artifact under its actual producing stage. Exact-head CI and
  independent review passed; PR 3 was merged to `main` at
  `2326022cc9d8ff0135448341ca5d942a5bcfbe91`.
- K-SHIFT-8 acceptance is frozen before implementation in
  `specs/k-shift-8.md`. D15 composes an eight-bit transfer from one-bit
  SHIFT_STEP operations inside the existing bounded LOOP. A three-word public
  program sends and receives bytes in either bit order in ten accepted edges;
  TX payload and RX result/valid use public loader registers.
- The complete 11-stage locked evidence collector passes locally for the
  K-SHIFT-8 working-tree candidate: eleven tests on each simulator, 16 independent
  model checks, waveform provenance, lint, formal proof/cover/mutation and
  generic synthesis. Generic synthesis reports 2,534 abstract cells and
  385 state elements: +359 cells and +44 state bits over K-BOUNDED-LOOP. The 44
  state bits exactly decompose into 17 data-store bits and 27 in-progress shift
  bits. These are simulation/formal/structural screens, not physical evidence.
- Independent review found no apparent RTL defect but blocked release on two
  verification gaps: integrated same-edge RX visibility was only observed after
  HALT, and RTL/formal did not cover SET/WAIT preservation or byte extremes.
  The candidate now reads RX before another edge, compares interleaved and
  extreme traces against the model on both simulators, and formally holds shift
  state across every non-shift transition. Independent re-review is clean at
  implementation head `d1ddc8a`; both push- and PR-triggered exact-head CI runs
  pass. PR 4 was subsequently merged normally at
  `081a8b14a68ff58d46c3b75d53b7138dbea79433`; its post-merge test and docs
  workflows pass.
- P-UART-TX-8N1 acceptance is frozen in `specs/p-uart-tx-8n1.md`. The candidate
  uses an eight-word SET/WAIT/LOOP/SHIFT_BURST program and two public payload
  slots to emit distinct back-to-back frames. The model enumerates all 256
  complementary pairs at exact period 434; Icarus and Verilator check every
  byte in both slots at period two plus four retained exact-period pairs.
  Fourteen tests on each simulator, 18 model checks, lint, formal proof/covers/
  mutation, storage/synchronizer proofs and generic synthesis pass locally.
  Generic synthesis screens at 2,783 abstract cells and 410 state bits, a
  +249/+25 delta from K-SHIFT-8 after removing two redundant mode flags.
  Independent review is clean; implementation head `b0555df` passes push and
  PR CI plus docs. E0016 retains local and clean-source CI evidence. Only the
  frozen digital UART-TX workload is qualified; no physical or complete-UART
  claim is made. Final reviewed head `229c97c` passes push/PR CI and docs;
  PR 5 was then merged normally at `80975edabdc82ca8511ad09e2bacf79ebdf3b27f`.
  Post-merge test and docs workflows pass; E0016 retains the integration record.
- The next bounded milestone freezes the proposed UART-RX schedule in
  `specs/p-uart-rx-8n1.md`. An eight-word existing-instruction witness samples
  two frames at their centers and faults on absent start, high at start center,
  or bad stop. The independent mathematical waveform/schedule and existing
  model agree locally (E0017); no production RTL changes occur. Raw RX-valid
  precedes stop validation, and the single result register overwrites frame
  one. UART-RX RTL qualification and lossless delivery remain NOT_EVALUATED.
- D18 fixes a two-frame all-or-nothing batch that delivers only the last byte.
  A generic runtime selector exposes existing data registers on dedicated
  `uo_out` without resetting execution or driving RX. Public-pin checks match
  the independent frame/schedule oracle on Icarus and Verilator: both raw
  capture edges, final delivery, bad first/second stop, missing first/second
  start, high start center and disable/reset/reload. Raw-valid is not acceptance.
  The initial aggregate run passes functional/formal/generic screens but fails
  lint syntax and the stale single-module provenance validator; E0018 preserves
  these failures. The corrected frozen-tree aggregate and independent re-review
  pass. Clean implementation head `181cfa1` passes push/PR CI and docs; E0018
  retains the clean manifest and qualification record. [PR7](https://github.com/KG-khangelani/protocol-emulator-asic/pull/7)
  tracks final-record exact-head CI and normal integration. Generic screening is
  2,793 abstract cells/410 state bits (+10 cells, no new state versus TX).
  Complete retained-two-byte/continuous receive and physical closure remain open.
- D19 freezes an explicitly host-serviced two-frame batch, not continuous RX.
  Cache raw byte one tentatively, accept the pair only after known-image HALT
  and terminal readback, and discard the cache on FAULT/control interruption.
  A settled synchronous polling/read schedule with H+L<=10P preserves byte one
  before overwrite; one-edge weakening has an indistinguishable late-reader
  counterexample. Local and clean CI pass all eleven stages at `9379d68`
  (E0019), with independent review clean and 20 groups per simulator.
  [PR8](https://github.com/KG-khangelani/protocol-emulator-asic/pull/8) tracks final-record
  exact-head CI and integration. No production RTL/state/interface
  change occurs, and external two-byte host storage is outside CHIP_COMPLETE.

## Blocked or unverified

- 2026-12-09 · PR #12 binds transferred programme receipts to [TeamCity producer digests](teamcity.md). Live pipeline verification is pending.
- [The Protocol atlas contract](specs/protocol-atlas.md) has a delivered bounded
  app candidate, with scoped source/reference and Chromium qualification in
  UI0001. Broader screen-reader, Safari/Firefox/iOS and deployed-hosting coverage
  remain NOT EVALUATED. At the original pre-implementation documentation
  checkpoint on 2026-10-05, the app and browser checks did not yet exist; that
  historical status is preserved in D20 and superseded by its delivery addendum.
  Private concept/reference assets remain excluded, and UI delivery does not
  establish chip evidence or access from an unverified user device.
- PR8's bounded host service is integrated at `7b2f746`. Earlier SPI experiments
  intentionally excluded it; their source identities and limits remain
  historical. Post-merge tests/builds passed, but artifact creation failed
  during GitHub's 11 November Actions outage. One retry was queued per failed
  workflow: all three retries now pass completely on the same merge source.
  The E0019 recovery record retains their identities and the earlier failures.
  These are separate from pre-merge CI and from D48/E0045's current production
  qualification. E0046 now qualifies the programming tools under G3.
- E0021's earlier coupled-shift schedules fail the declared SPI response
  envelope; their recorded failures remain. Current production instead uses
  D48's qualified 128-word SRAM source and the frozen four-mode SPI/I2C contracts.
  Broader input timing, analog signaling and unrestricted peripheral
  compatibility remain unqualified. The open M0 issue still has stale technical
  checklist items; archived closure does not prove owner fluency.

- The M0 owner fluency checkpoint has not yet been completed; technical closure
  alone does not satisfy the project's equal learning goal.
- The official composite action's internally tagged dependencies remain a
  recorded trust boundary. The upstream canary reports change but never upgrades
  the qualified environment automatically.
- E0051 establishes a routed FPGA build, and E0052 establishes physical UART
  reception on two boards. Calibrated line release, frequency limits and
  fabricated-silicon behavior remain open. Devcontainer validation also remains open.

## Next executable actions

- G1 is complete. Keep its source identities, qualified compact10 result and
  rejected P attempts intact; no new physical run or further tuning is needed.
- G2 is complete. Preserve the qualified SRAM source, original archives,
  alpha.6 publication and all rejected trials; requalify material design changes.
- G3 is complete. Preserve the versioned assembler, public loading plans,
  independent examples and alpha.7 evidence; a larger compiler still needs a
  demonstrated use case.
- G4 is complete. Preserve v0.1.0 and its qualified inputs; watch for the
  final submission form and recheck rules before a separately authorized entry.
- G5 is complete and published in v0.1.1. Keep its qualified waveform example
  in the packet. REMOTE-T01 measured real host latency and two-frame delivery.
  BENCH-T01 now needs a calibrated high/low/released discriminator on the
  target branch. [Bench protocol](research/council-2026-11-24/next-experiments.md#3-measure-one-claimed-external-interface)
- SPI-TARGET-T02 closed the combined firmware timing objective. The next
  SPI measurement needs a named requester's actual handoff deadline and
  a fixture that can observe the target branch at the receiver. Use the
  140 ns worst modeled release to budget that measurement.
  [Watchdog results and scope](../evidence/E0056-spi-target-watchdog/README.md)
- Supporting UI: maintain the integrated PR9 behavior. Its old draft-review
  next action is closed; broader platform/device coverage remains separate.
- Resume the owner M0 teach-back only at the owner's explicit request under D52.

## Handoff boundaries

M0's technical gate has passed and owner fluency remains pending. Production is
the exact D48/E0045-qualified SRAM core, interface 0x22 and 128 logical words.
Publicly loaded UART TX/bounded RX, all four SPI modes in both bit orders and
Standard-mode I2C share the same RTL. UART framing/delivery/host-service limits,
SPI input hold and I2C electrical/cleanup assumptions remain explicit. Continuous
autonomous UART, unrestricted protocol interoperability, analog-bus validation,
Fmax and fabricated-silicon results remain absent. G3's assembler is complete:
clean clone and CI, standalone packaging, all 23 public downloads, image identity
and all nine alpha.7 tag workflows are verified in E0046.
G2 is complete: clean default-command CI, retained replay and alpha.6 publication
are verified. G1, rejected
experiments and historical formal evidence remain frozen. The original OpenKnowledge records
named in `source-pack.md` were not modified or synchronized by this setup.
