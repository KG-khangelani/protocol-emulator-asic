
# Goals to submission readiness

> **The entry is the two-channel chip, 0x24** ([D136](decisions/0136-switch-the-entry-to-0x24.md)), merged on
> 27 December 2026. What remains for it is to send the competition form ([ENTRY-T01](backlog.md)). The goals below are
> about the earlier chips and experiments. [Current state](state.md)

## Codex research goals, 20 December 2026

How much of the proposed extra hardware can a different program avoid?
The [research report](reports/resident-io-frontier.md) compares resident
firmware on the production chip, exact timing bounds and isolated
physical alternatives. The [first contract](specs/resident-io.md) and
the [backlog](backlog.md) preserve the acceptance criteria. These goals
extend the completed v0.2 programme independently.

| Goal | Falsifiable outcome | State |
|---|---|---|
| G15 | Serve recurring events, including a late or missing acknowledgement, after a single public load. Compare with HALT and host restart. | Done · [E0091](../evidence/E0091-resident-io/README.md) |
| G16 | Exchange arbitrary SPI bytes under an external clock, with fast select-abort recovery and a bounded selected-stall watchdog on v1. | Done · [E0091](../evidence/E0091-resident-io/README.md) |
| G17 | Compile a streaming decision from serial data into control flow alone. Verify useful decisions beyond the single RX register and measure the program capacity limit. | Done · [E0091](../evidence/E0091-resident-io/README.md) |
| G18 | Route the archived five-opcode core at the same footprint. Measure the savings and identify a task that needs a data path. | Done · [E0092](../evidence/E0092-routed-controls/README.md) |
| G19 | Test W16 by compiling an online USB token CRC and a separate stuffed-line receiver. Account for every engine and signal needed to combine them. | Done · [E0093](../evidence/E0093-token-stream/README.md) |
| G20 | Fit a specific digital IN endpoint and a timed NAK response in one engine. Test the shared pins after both recognized and unrelated tokens. | Done · [E0094](../evidence/E0094-token-reply/README.md) |
| G21 | Test the W15 Manchester rate bound with a pipelined, extra-pin schedule and unencoded TX0. | Done · [E0095](../evidence/E0095-manchester-pipeline/README.md) |
| G22 | Generate and decode a complete 64-byte digital Ethernet test frame including FCS. Charge all specialization and payload slots. | Done · [E0095](../evidence/E0095-manchester-pipeline/README.md) |
| G23 | Test whether both older E0075 variants can meet their original electrical limits without any change to their logic or constraints. | Done · [E0096](../evidence/E0096-repaired-routes/README.md) |
| G24 | Find the smallest subset of the nine existing operations for the G16 transfer. Require a construction, a lower bound and a sensitivity test. | Done · [E0097](../evidence/E0097-four-opcode-controller/README.md) |
| G25 | Measure the physical cost of that subset, including SRAM, public loading, input synchronization and recovery. | Done · [E0098](../evidence/E0098-four-opcode-route/README.md) |
| G26 | Decide every subset under the exact G24 contract. Find all inclusion-minimal instruction sets, including alternatives to the smallest one. | Done · [E0099](../evidence/E0099-subset-frontier/README.md) |
| G27 | Move the first guaranteed input tick and locate an exact change in the minimum instruction set. | Done · [E0100](../evidence/E0100-spi-aperture/README.md) |
| G28 | Price the other minimal set on the same floorplan. Compare two five-operation designs with different capabilities. | Done · [E0098](../evidence/E0098-four-opcode-route/README.md) |
| G29 | Choose verified timing and resource tradeoffs from a workload contract. Quantify how much program memory an additional instruction can save. | Done · [E0101](../evidence/E0101-spi-profiles/README.md) |
| G30 | Suppress two false IN replies exposed by independent review while preserving the original digital response timing for all clean cases. | Done · [E0102](../evidence/E0102-checked-reply/README.md) |
| G31 | Resolve the open interval between 20 and 33 stationary samples for a target with one reliable input tick. | Done · [E0103](../evidence/E0103-spi-deadline/README.md) |
| G32 | Run a serial decision and an externally clocked SPI reply as one autonomous service. | Done · [E0104](../evidence/E0104-serial-spi/README.md) |
| G33 | Capture a bounded relative arrival window on one engine over a nominal second. Charge every pin and blind tick. | Done · [E0105](../evidence/E0105-arrival-windows/README.md) |
| G34 | Recover an exact relative tick over the same interval using synchronized copies. Attempt to falsify uniqueness and price the assumptions. | Done · [E0106](../evidence/E0106-exact-arrival/README.md) |
| G35 | Detect every two-tick event over that horizon, on one engine for a window and three for the exact tick. Find the price of reducing blind time. | Done · [E0107](../evidence/E0107-interleaved-arrival/README.md) |
| G36 | Price the registers that the physical flow retained after removing instructions. Require an edge-by-edge proof before counting a saving. | Done · [E0108](../evidence/E0108-constant-state/README.md) |
| G37 | Recover an isolated one-tick STOP from three engines, even if a counter misses it. Prove when fewer engines cannot suffice. | Done · [E0109](../evidence/E0109-single-tick/README.md) |
| G38 | Reach the general eight-feedback-pin lower bound for three such engines, outside the layout family of G35. | Done · [E0110](../evidence/E0110-eight-pins/README.md) |
| G39 | Determine the complete tradeoff between engine count and fixed binary feedback pins for the isolated arrival. | Done · [E0111](../evidence/E0111-four-capture/README.md) |
| G40 | Vary all sixteen SPI half widths independently. Separate the price of an exact update from the price of a stable reply at the requester. | Done · [E0112](../evidence/E0112-spi-window/README.md) |
| G41 | Maximize independent half widths with a held reply, full interruption recovery and a fixed halt deadline. Price the required instruction classes. | Done · [E0113](../evidence/E0113-spi-ceiling/README.md) |
| G42 | Route just the five families required by the held reply and test that layout against both the full engine and the smaller alternatives. | Done · [E0114](../evidence/E0114-held-route/README.md) |
| G43 | Can the seven-class engine execute the combined I²C transaction with the original input timing and error behavior? | Done · [E0115](../evidence/E0115-seven-i2c/README.md) |
| G44 | Compare all four SPI modes and the two UART directions on seven classes. Separate exact wire timing, capture timing and host-visible behavior. | Done · [E0116](../evidence/E0116-seven-serial/README.md) |
| G45 | Find the shortest training prefix that forces WAIT and LOOP. How many classes suffice for both that transmitter and last-tick SPI? | Done · [E0117](../evidence/E0117-uart-training/README.md) |
| G46 | Can the same SRAM support 255 words by restricting first writes? Test capacity, reset and invalid access behavior. | Done · [E0118](../evidence/E0118-dense-store/README.md) |
| G47 | Measure the full and seven-family engines on the new store with matched layout, electrical checks and public gate replay. | Done · [E0119](../evidence/E0119-dense-route/README.md) |
| G48 | Can any binary truth table on a serial byte select a retriable SPI reply in 255 words? | Done · [E0120](../evidence/E0120-byte-reply/README.md) and [gates](../evidence/E0119-dense-route/gates.json) |
| G49 | Does a two-destination timed choice fit any nine-bit decision with arbitrary data away from each center? | Done · [E0121](../evidence/E0121-timed-choice/README.md) |
| G50 | How much does that choice cost in the same technology and does it survive routing? | Done · [E0122](../evidence/E0122-choice-route/README.md) |
| G51 | How much of the centered byte task can A2 do with a more efficient arrangement of delays? | Done · [E0123](../evidence/E0123-center-layout/README.md) |
| G52 | Can a [timed transition table](specs/timed-rows.md) use only 50 engine bits and the same 255-word memory? | Done · [E0124](../evidence/E0124-timed-rows/README.md) |
| G53 | Does this different machine recover the independent command, detector, UART and last-tick SPI tasks? | Done · [E0125](../evidence/E0125-rows-standalone/README.md) and [E0128](../evidence/E0128-rows-bridge/README.md) |
| G54 | How do its logic, routing, electrical limits and functional gates compare at a matched footprint? | Done · [E0126](../evidence/E0126-rows-route/README.md) |
| G55 | Can it also perform repeated-start I²C with exact stretch deadlines? | Done · [E0127](../evidence/E0127-rows-i2c/README.md) |
| G56 | Can the complete write, repeated START and read fit into the older 128-word budget on B1? | Done · [E0129](../evidence/E0129-compact-i2c/README.md) |
| G57 | Can B1 retain an arbitrary byte for retransmission while returning an unrelated byte to the sender? | Done · [E0130](../evidence/E0130-payload-bound/README.md) |
| G58 | Does one route from scratch into TX suffice for that exchange with no extra state? | Done · [E0131](../evidence/E0131-staged-rows/README.md) and [E0132](../evidence/E0132-payload-exchange/README.md) |
| G59 | What does byte forwarding cost after routing? | First layout had one slew violation and was not kept. Layout, proof and gate replay open |
| G60 | Which independent transmitter rates and sampling disturbances can a program tolerate under a stated clock model? | Parked. Not started |
| G61 | Does the implementation fit a smaller supplied pin template and still pass the full electrical checks? | Parked. [Specified](specs/rows-size.md), no layout |
| G62 | Can a single image use a UART command to read a live I²C register and return its byte over UART? | Next after G59. [Specified](specs/live-i2c.md), no firmware |

## Submission goals and earlier milestones

Updated 2026-12-07. Decisions include [D32](decisions/0032-goals-to-submission-readiness.md), [D49](decisions/0049-freeze-g4-submission-candidate.md), [D50](decisions/0050-bounded-firmware-waveform-replay.md), the [D51 council disposition](decisions/0051-review-council-next-steps.md), [D69](decisions/0069-prioritize-submission-readiness-and-live-demo.md), [D84](decisions/0084-qualify-i2s-dmx512-and-freeze-v1-silicon.md)–[D85](decisions/0085-adopt-v1-release-readiness-verifier.md), and the `v0.2` Programmability Research Programme [D86](decisions/0086-adopt-programmability-research-programme-v0.2.md)–[D91](decisions/0091-g11-programmability-research-report.md).
[D52](decisions/0052-engineering-first-powered-loader.md) prioritized engineering; [D69](decisions/0069-prioritize-submission-readiness-and-live-demo.md) now caps FPGA-surrogate analog pad-turnoff instrumentation and focuses remaining pre-deadline effort on shuttle confirmation, clean documentation, owner fluency (`od128-sram-defense.md`), and optional low-cost live demo capture. G6 checkpoints update only upon the owner's demonstrated explanation.

Build a useful, reprogrammable chip with evidence another person can reproduce.
G1-G5 are complete. The qualified shared-protocol core, assembler, loading
plans and reproducible examples are published in verified stable v0.1.0.
The v0.1.1 software release adds the G5 waveform example. The
[council review](reports/2026-11-24-technical-review-council.md) prioritized
a powered cold-start transport. [E0050](../evidence/E0050-powered-cold-loader/README.md)
qualifies the command on production RTL and the submitted netlist. The
FabricFox v2 configuration reproduced in Docker and delivered both UART bytes
on two physical boards at 12.5 MHz. A second campaign verified delivery with
the transmitter 2.0216% fast and 2.0095% slow at three launch delays. Both boards
also delivered the fixed-preset pair with the receiver on its own FPGA oscillator
and the transmitter on the RP2350 crystal. The next electrical measurement is the
time from the handoff command to release at the target. [E0051 offline build](../evidence/E0051-fabricfox-uart/README.md) · [E0052 physical delivery](../evidence/E0052-remote-uart/README.md) · [E0053 programmed offsets](../evidence/E0053-uart-baud-offsets/README.md) · [E0054 separate oscillators](../evidence/E0054-separate-oscillators/README.md)
The submission packet is ready; no competition entry has been sent.
The council's matched SPI target comparison now has 736 digital schedules
per implementation. A 120-word VM program passed all 384 abort/reselect
trials but failed all 32 selected-clock pauses. The hardware candidate
remained v0.1.0 at that time. [D57](decisions/0057-compare-spi-target-firmware.md) · [E0055](../evidence/E0055-spi-target-comparison/README.md)
The 126-word successor met both gates on the existing VM and left two
instruction words free. All 384 fresh replies and all 32 selected-clock timeouts
passed. The wider sweep measured a worst digital release of 140 ns. The SPI
hardware decision now depends on a named requester's electrical timing
requirement. [D58](decisions/0058-combine-spi-abort-and-watchdog.md) · [E0056](../evidence/E0056-spi-target-watchdog/README.md)

FabricFox board 4 now bounds that comparison at a routed 12.5 MHz. Moving
the abort 32 ns later gave 384/384 complete handoffs at fourfold-slower
requester timing. All 32 scaled clock stalls timed out. At the original
requester rate the board missed every complete handoff and selected-stall
deadline. The next physical gate is a calibrated MISO drive-state measurement
on a named requester and load. [D59](decisions/0059-exercise-spi-recovery-on-fabricfox.md) · [E0057](../evidence/E0057-remote-spi/README.md)

The active engineering objective is receiver-end qualification. The I²C
timing guard preserved the duration of all 172 paired digital requests.
The GPIO18/19 target connection gave 12/12 raw physical decodes across
two captures. Extra clock transitions followed GPIO27 after the native
peripheral moved. Keep the released 96-word image selected. Measure SDA
and SCL at a known load and characterize SPI MISO and UART turnoff with
calibrated driven and released reference captures. The physical 1-Wire
bench passed six absent/stuck controls and eight accepted 17-slot exchanges
with an RP2350 peer. Four rejected-command controls produced a pulled-up one.
The optional device trial still needs one externally powered and one parasite-
powered DS18B20, tested separately.
[Digital I²C gate](../evidence/E0058-i2c-guard/README.md) · [Receiver crossover](../evidence/E0060-i2c-receiver/README.md) · [1-Wire controls](../evidence/E0061-onewire-board-controls/README.md) · [1-Wire physical replies](../evidence/E0062-onewire-peer/README.md) · [Local bench sources](research/western-cape-bench.md)

The sensor-only Pico command can establish both device identities and
power responses before the FPGA arrives. It matched all 11,652 sampled
slots through completion or rejection in the physical scripted-peer trials.
Use the real-device transcripts as references for the subsequent FPGA
power queries. [E0066 procedure and evidence](../evidence/E0066-pico-sensor-reference/README.md)

The proposed local receiver is an original RP2040 Pico wired to the J2/J3
headers of a Lattice ICE40UP5K-B-EVN. The three retained FPGA images passed
the header simulation. Next, verify the assembled fixture's continuity and
clock, acquire the two real power queries, and capture calibrated voltages
and drive-state references for the three primary protocols. [D65](decisions/0065-check-the-local-breakout-at-its-headers.md) · [E0063](../evidence/E0063-local-breakout/README.md)

The native RP2350B target has now exercised the physical I²C stretch and
timeout paths. Both images finished delayed reads and halted on a withheld
or late byte. A late byte left SDA low after the FPGA released both
commands. Verify the connected receiver is idle before retrying. The guard
selection still depends on the calibrated crossing and load measurements.
[E0064 captures and replay](../evidence/E0064-i2c-target-stretch/README.md)

The physical SPI receiver retained the last bit at all 24 opposing-bias
reselections. GPIO28 changed 200 times in each running-clock control window
and zero times in the corresponding parked windows. For the next SPI
measurement, calibrate both ends of the target branch sense resistor and
start with the 480 ns handoff. [D67](decisions/0067-test-miso-bias-at-both-receiver-inputs.md) · [E0065](../evidence/E0065-spi-branch-bias/README.md)

## Priorities and planning targets

Dates below are internal planning targets, not measured completion promises.
The external deadline is 2027-01-18; aim to have the submission package ready on
2027-01-11, leaving a week for corrections.

| Goal | Outcome | State | Target | Existing work |
|---|---|---|---|---|
| G1 | Qualify the current physical setup and decide whether timed GPIO P is worth adopting | **COMPLETE 2026-11-12** | 2026-11-20 | M3-T01, M3-T02, M5-T01 |
| G2 | Demonstrate UART, four-mode SPI and I2C through programs on one core | **COMPLETE 2026-11-13**; qualified SRAM adopted, default CI and publication audited | 2026-12-11 | M1-T03, M2-T01, M3-T01 |
| G3 | Make programs easy to assemble, load, inspect and reproduce | **COMPLETE 2026-11-13**; clean-clone/CI qualification and alpha.7 publication verified | 2026-12-18 | M4-T01 |
| G4 | Deliver a reproducible final chip release and submission package | **COMPLETE 2026-11-14**; two fresh physical runs, final release and public package verified | Candidate freeze 2027-01-04; package 2027-01-11 | M5-T01 |
| G5 | Demonstrate one useful capability beyond the initial protocol set | **COMPLETE 2026-11-15**; firmware-only waveform, clean reproduction and v0.1.1 publication verified | Within D50's two-working-day cap | G5-T01 |
| G6 | Make the design and its limits explainable by the owner | Deferred by owner under D52 | Resume upon explicit request | M0-T01 and later learning gates |
| G7 | Stage A: Versioned `v1.0.0` capability inventory & immutability audit | **COMPLETE 2026-12-07** ([D87](decisions/0087-g7-v1-capability-inventory.md), [E0084](../evidence/E0084-v1-capability-inventory/README.md)); `21` workloads (`12` families + `2` event profiles + `6` unsupported + `1` inconclusive), `27` binaries, `20/20` locked inputs & `42` manifests verified | Post-`v1.0.0` Wave 1 | `G7-INV-T01` (`E0084` / `D87`) |
| G8 | Stage B: Offline astronomy timestamp verifier, dual-reader portability & `v1.0.0` trigger boundary | **COMPLETE 2026-12-07** ([D88](decisions/0088-g8-astronomy-timestamp-demo.md), [E0085](../evidence/E0085-astronomy-timestamp-demo/README.md)); Track 1 `6/6` verdicts (`0.0` Py↔JS R3 delta, `2/2` R2 CSV parity, baseline comparison); Track 2 `25/128w` optical witness bit-exact (`0` RTL edits) | Post-`v1.0.0` Wave 1 | `G8-ASTRO-T01` (`E0085` / `D88`) |
| G9 | Comparative programmable-I/O study (PIO, FlexIO, Sail) & executable ISA reference spec | **COMPLETE 2026-12-07** ([D89](decisions/0089-g9-comparative-programmable-io.md), [E0086](../evidence/E0086-comparative-programmable-io/README.md)); 4-axis study + 6-source lock + Sail-style `od128-isa-reference-v1.json` (`9` ops, `18/18` encodings, `196` Py↔JS edges, `0` mismatches) | Post-`v1.0.0` Wave 1 | `G9-COMP-T01` (`E0086` / `D89`) |
| G10 | Stage C: Multi-domain scientific/educational workloads & R5 `v2` evolution RFC | **COMPLETE 2026-12-07** ([D90](decisions/0090-g10-scientific-workloads-and-v2-rfc.md), [E0087](../evidence/E0087-scientific-workloads-and-v2-rfc/README.md)); `3` distinct benign domains verified bit-exact (`0` RTL edits); R5 RFC adopts `PROPOSE_BOUNDED_V2_BRANCH` post-18-Jan-2027 only | Post-`v1.0.0` Wave 2 | `G10-WORK-T01` (`E0087` / `D90`) |
| G11 | Stage D: Version-specific research report, programme verifier & shared-index rollup | **COMPLETE 2026-12-07** ([D91](decisions/0091-g11-programmability-research-report.md), [E0088](../evidence/E0088-programmability-research-report/README.md)); `v0.2` report published, `tools/verify_research_programme.py` + negative controls passing, shared-index rollup closed (`ALL_GOALS_COMPLETE`) | Post-`v1.0.0` Wave 3 | `G11-REP-T01` (`E0088` / `D91`) |

```mermaid
flowchart LR
    G1["G1: Physical decision"] --> G2["G2: Shared-core protocols"]
    G1 --> G3["G3: Usable toolchain"]
    G2 --> G4["G4: Reproducible submission package"]
    G3 --> G4
    G2 -. bounded optional experiment .-> G5["G5: Novel capability"]
    G5 -. include only if qualified .-> G4
    G6["G6: Deferred until requested"]
    G4 --> G7["G7: v1.0.0 capability inventory (Wave 1A)"]
    G4 --> G8["G8: Astronomy timestamp demo (Wave 1B)"]
    G4 --> G9["G9: PIO/FlexIO + Sail ISA spec (Wave 1C)"]
    G7 --> G10["G10: Stage C workloads & R5 RFC (Wave 2)"]
    G8 --> G10
    G9 --> G10
    G10 --> G11["G11: Stage D report & rollup (Wave 3)"]
```

## G1 - Establish physical feasibility before more optimization

The official November 9 update confirms 8x4 tiles. D33 updates the checked-in
configuration and freezes the [comparison](specs/g1-cmos5l-physical-comparison.md);
D34 adds a shared correction for the measured fanout violations. D35/E0031
qualifies compact10's experimental physical pilot and rejects P's remaining
fanout failure. Historical evidence retains 6x4.
See [S1](sources.md) for the rule observation. Configuration is not qualification.

Completion checks:

- [x] Record a reviewed 8x4 configuration and immutable CMOS5L flow inputs;
  update metadata, configuration, checks and the evaluation contract together.
  Preserve the archived 6x4 source identities and results.
- [x] Compare the complete P and compact10 chips with the same library, corner,
  flow, pin assumptions and 50 MHz target. Include their real loader, stores
  and support logic; retain each variant's actual capacity.
- [x] Record mapped area, timing, storage cost and functional/formal compatibility.
  Run an official routed pilot of the selected candidate with precheck and
  appropriate gate-level public-pin tests. Report setup/hold, physical checks
  and utilization; unresolved failures remain failures.
- [x] Publish a supported adopt/reject/revise decision with source hashes and
  retained artifacts. A mapped saving alone is not a routed saving; route both
  variants before claiming a routed cost comparison.

A negative result still resolves the P decision, but physical feasibility stays
open until a candidate passes its gate. If P loses its advantage, retain the
simpler viable alternative. Revisit clock or capacity through a documented,
matched comparison instead of silently relaxing a failing condition.

**Completed 2026-11-12.** D35 selects compact10's qualified experimental pilot
and rejects P under the frozen D34 flow. Both candidates were routed with
matched conditions; their costs, capacities, compatibility and failures remain
in E0031. Compact10 passes every required routed metric, ten official prechecks
and twelve public netlist groups with 1,052 unchanged SPI records.

[Alpha.5](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v0.1.0-alpha.5)
publishes D35 and the original archives. All 28 release assets were downloaded
anonymously and verified, including nine original physical archives and the
curated evidence snapshot. The matching image/source identity and public
access pass; all six tag workflows pass.
[Publication verification](../evidence/E0031-8x4-physical-comparison/release-verification.json)
and the [completion audit](../evidence/E0031-8x4-physical-comparison/completion-audit.json)
record the evidence. G2 builds on this qualification; further P tuning remains deferred.

## G2 - Prove useful protocols on the same programmable machine

Activated by the owner on 2026-11-12. Commit and push cohesive verified steps
to main as work progresses. This goal includes combined protocol regression and
fresh physical qualification before production promotion; a contract or oracle
alone does not complete it.

Latest checkpoint: E0045's D47 run at `94a3082` passes GDS, all ten prechecks
and all eighteen public-netlist groups. Windows/native replays verify 1,713
original files and 55 producing inputs; five corruption controls are rejected.
UI0002 preserves the pre-adoption atlas checks. D48 now adopts all twenty exact
physical inputs; 127 repository tests, style, generic synthesis, exact physical
regeneration and 23 data/fifteen browser tests pass locally. Clean actual-
default-command run43361418837 passes all eight stages at 75c1e7d; its original
1,922 files, 329 producing inputs and frozen Linux replay pass audit. Milestone
publication is now verified: alpha.6 has 28 anonymously checked assets,
1,369 curated files identical to the release commit, matching public image
identity and all eight tag workflows passing.

**Completed 2026-11-13.** The [completion audit](../evidence/E0045-g2-sram-qualification/completion-audit.json)
maps every requirement and all nine mandatory workloads to retained evidence.
G3 is now complete in E0046; the owner-learning gate remains separate.

The following paragraphs retain earlier checkpoints and their then-open gates;
the latest checkpoint above gives the current status.

The [frozen I2C contract](specs/p-i2c-controller-100k.md) and D36/E0032 independent
oracle pass 19 groups with 3,902 reference/control observations. This includes
all bytes, ordinary addresses, stretching, final-edge priority and bounded
cleanup. It qualifies no RTL; compact10 remains the integration baseline.

E0033 measures ten identical public records per simulator on unchanged compact10:
bounded inline cleanup fits ten words, waits inside LOOP retain held-SDA faults,
and a literal write-wire list needs 122 words against a real ten-word store.
These are scoped kernels and a capacity screen, not complete I2C transactions.

E0034 confirms nine-word existing SHIFT_STEP receive reuse, with 268 identical
records per simulator (all bytes, eight stretch positions, four negatives).
The measured 98,619.329 Hz kernel has no full I2C framing/cleanup qualification.

D37/E0035 advances experimental od128: 96 words for combined write/read versus
211 literal words, with actual 128/255-word stores. Both simulators agree on
1,160 od128 I2C records and the twelve existing public kernel/UART/SPI groups;
all 1,052 SPI records match compact10. Current boundaries, scoped instruction
proofs and cleanup equivalence pass. The initial whole-memory induction
timeouts remain inconclusive. E0036 closes the 31ebf82 CI audit with all three G2 jobs and
verified archive/source identities; both candidates pass the full I2C matrix
in both simulators. Its complete partitioned store proofs now pass every word's
transition/read relation and common controls (652/1,287 assertions), with
checked reset-reachable mutations. The exact eighteen-group selection passes
both simulators at e2ff52e. literal255 fails fixed-footprint placement at
111.564% adjusted utilization. od128 maps to 39,806 cells / 564,744.3984 square
micrometres, then fails global routing with GRT-0228 congestion; dependent
precheck/netlist jobs are skipped. E0036 retains the verified failure.
All five d3c340f CI gates and their downloaded artifacts are now audited,
including a complete 100-task store run with both variants and checked controls.

That checkpoint led to G3's usable program toolchain, completed below.
The historical checkpoints below retain their original conditions and failures.
Run43348171110 at clean 94a3082 now passes the complete physical audit.
D47's earlier 191-file report/native/pin-checker replays,
four native fault controls, two staging controls and 118 repository tests pass.
The original checker rejects the old export and accepts the repaired one;
all wires and signal pins remain identical and both grids pass. Run43337581691 at 232ee20 passes
the full corrected manufacturing build and nine prechecks, but fails the
power-port check with 148 LEF errors. Its 1,216 original files and 52 producing
inputs pass Windows/native replay; aggregate qualification rejects the run.
The completed official netlist job passes all eighteen groups and exact
records; its 477 additional original files pass Windows/native replay. Both
local simulators also pass the identical corrected netlist in
3,682.630/5,393.933 seconds. Its 1,246-file replay retains 194 frozen inputs
and the qualified reset-model probe. Production remains unchanged. Earlier guarded
run43320295442 at 2be7f5d is rejected with 36 Magic contact findings; all other
final physical conditions pass. Its 1,027 original files and 42 frozen inputs
pass audit. Geometry resolves the findings to the same 32 isolated contact
locations and matches local trial 05 on all 28 layers. The local identical trial 03
netlist pair now passes all eighteen groups and every reference record; its
1,145-file replay passes while preserving that layout's physical rejection.
Complete normal `sram-current`
CI now passes at 13660ac/run43309369604: all eight stages, the historical
baseline and two fresh 116-check executions. The original 1,928-file ZIP,
295 exact inputs and producing runtime pass audit and retained Linux replay.
D44/E0044's earlier local historical timeout at its unchanged 300-second
limit remains incomplete in the 2,154-file preparation replay. D45's original
961-file failure replay and 342-file diagnostic replay pass; native replay
rejects the old pin geometry and passes all 43 corrected pins and both grids.
The fresh guarded full run retains every original physical gate.
Portable guarded staging reproduces the same database in 41.669 seconds;
its 369-file archive, native replay and eight bad-configuration controls pass.
The official workflow now stages this setup for fresh complete qualification.
The bounded native LVS diagnostic and its 137-file replay pass: 4,717 nets,
4,684 devices and all 45 top-level pins match; routed pin geometry also passes.
The corrected GDS also passes the complete KLayout rule-deck diagnostic,
with 332 report categories and zero violations; both retained audits pass.
Magic DRC and fresh official qualification remain open; run43320295442 is
retained as rejected, with its dependent precheck/netlist jobs skipped.
D46's scoped contact-rule correction now clears all 32 isolated-macro
findings. Actual geometry, 48 boundary cases and the 111-file native replay
pass; complete corrected full-layout checks and fresh qualification remain
required. The original official result and geometric match now justify the
rehearsed correction's use in a new official run. Production is unchanged.
Portable alignment passes its 396-file native replay, twelve configuration
controls and three changed-input controls. Both one-hour whole-layout
follow-ups time out without a report; their 17-file replay preserves this.
The original 20-minute attempts remain incomplete. Native full trial 05
completes within its 10,800-second limit with the same 36-finding failure;
its 927-file replay passes. Both simulators are testing the corrected routed
netlist with frozen inputs and the previously qualified model setup.
Fresh official run43337581691's manufacturing pass and power-port rejection
are described above. E0044's later
physical-baseline relocation preserves all nine configuration/source profiles;
its 358-file replay and 118 repository tests pass. Production stays unchanged.
The
buffered run clears all extracted electrical limits and has positive setup/hold
margins at all three declared model sets. Portable staging reproduces the exact
power database; six corruption controls and its 742-file retained replay pass.
Clean SRAM CI
and its 1,359-file semantic/source/runtime replay pass. The two explicit D43
power stages pass a fresh 31.625-second pilot with the exact repaired database;
all 80 original stages remain in order. The
first two full trials clear routing but fail nine extracted SRAM-input slew
limits and are retained as rejected. Nine local buffers clear fresh typical
estimated violations and preserve actual connectivity; two rewired controls
are caught. The 1,744-file electrical-trial replay passes. The
native power trial fails, but 144 short edge connections pass both fresh grids
and the exact-database replay. The complete 30-group simulator pair
and exact records pass; matched mapped footprint is 78.5306% below D39,
including the actual macro. The retained regression and mapped replays pass.
D42 declares clocked program-byte readback as interface 0x22; instruction
timing, logical capacity and the UART/SPI/I2C expectations remain unchanged.
Preserve the pinned 8x4 limits, G1's pilot and all rejected trials. Integration
and publication remain required.

D38/E0037 now qualifies that rewrite locally: all 652 store assertions,
checked controls and both simulators' eighteen public groups pass; all required
reference records are identical. The retained evidence replay and physical
staging preflight pass. All seven e5eef5b CI jobs pass and both new-candidate
archives are audited. Physical run43241097269 at 869ee34 fails global routing
with GRT-0228 congestion. Its 40,242 mapped cells / 561,244.4208 square
micrometres save only 0.620% mapped area versus original od128; precheck and
netlist jobs are skipped. E0037 retains the verified failure. A separate shared-read screen saves 37.64%
generic cells from D38 with reset-reachable complete-chip equivalence, but
the physical gate remains. D39/E0038 reproduces that source; fresh whole-chip
proof/reset and all three read-path mutation controls pass in both simulators.
Both simulators pass all eighteen public groups with identical reference
records; retained replay, ten audit-corruption controls and staging preflight
pass. All nine b774915 CI jobs pass and both new-candidate ZIPs are audited.
Physical run43249867361 at 426cea1 maps to 34,683 cells / 477,788.2578 square
micrometres, 15.3974% below original od128, but fails GRT-0228 global routing.
The original archives, runtime/source/fixed-condition audit and failure are
retained in E0038. Dependent precheck/netlist jobs are skipped. The isolated
default-integration probe exposes four obsolete test expectations; those must
be handled explicitly before production promotion and publication.

D40/E0039 now handles those expectations through an explicit source profile:
30 groups pass in each simulator, while all 22 original groups still pass on
the historical source. Initial current and complete historical formal runs
pass. The later normal-command temporal proof reaches its 300-second wall
limit; seven other stages pass, with no aggregate PASS. The 1,717-file replay
preserves this distinction. A reproduced metadata-cache omission is fixed by
running repository checks fresh; all 114 checks pass. Complete current-command
CI passes at 8488738/run43267588725; its original 1,532-file ZIP and 250 exact
inputs are audited with all eight stages passing. Physical acceptance remains open.

D41/E0040 retains a complete-store-equivalent banked read with passing
reset and both simulators' port/mutation controls. Generic cells increase
2.5113% with the same real storage. A matched pinned mapping reproduces D39's
parent cost exactly and finds 5.20216% more area for the banked candidate; set
it aside without routing. E0041 retains the clock-spacing diagnostic's first
1,200-second timeout at iteration 40/50. Its separately declared 2,400-second
follow-up changes the same sixteen assignments on a copied database and
completes with 159,781 overflow / 152.09% Metal3 usage. Stop this branch and
investigate the PDK's SRAM under an explicit loading/fetch contract. Subsequent
functional/formal and physical qualification remain required before adoption.

D42/E0042 now passes the isolated engine/store screen. All 128 engine state
bits and 128 original outputs pass compositional equivalence and reset; both
whole-chip 120-second timeouts remain retained. The complete vendor memory
passes arbitrary-word induction, four coverage witnesses and a checked
partial-mask fault. Both simulators pass store-port checks and all four
deliberate fault controls; the historical 22-group suites remain passing.
The retained screen replay passes. Both simulators now pass all 30 SRAM groups
with exact reference records and the 44-byte bank control; the 994-file replay
passes. Matched mapping reproduces D39 exactly and measures 102,578.259 total
square micrometres including SRAM, 78.5306% lower. The actual mapped netlist
has one macro and 353 flip-flops; its 144-file replay passes. No routed/timing,
precheck or real-netlist acceptance is claimed yet.

Completion checks:

- [x] Freeze the I2C controller contract and independent oracle before extending
  the ISA. Cover 100 kHz operation, 7-bit addressing, write/read, repeated START,
  ACK/NACK, open-drain release, clock stretching and bounded timeout.
- [x] Pass the [mandatory workload matrix](research/evaluation-contract.md) on
  one candidate revision: pin traces, input wait, shifting, bounded loops,
  public-pin reload, UART TX/RX, four-mode SPI and I2C.
- [x] Retain UART framing/phase/error and host-service boundaries. State which
  received bytes are available and when; continuous autonomous delivery remains
  unqualified until separately implemented and tested.
- [x] Check both SPI bit orders and all four modes with explicit input timing
  assumptions. Preserve held-response successes and edge-only negative controls.
  Do not advertise broad SPI compatibility from a narrower input contract.
- [x] Load the different protocol programs through public pins without changing
  the RTL. Pass both simulators, relevant formal properties and meaningful
  wrong-program/adversarial-input controls; retain seeds and counterexamples.
- [x] Promote the chosen candidate only with the combined regression and fresh
  physical evidence for that revision. Earlier isolated or M0 results do not
  qualify the promoted chip.

The checked functional/formal requirements began with E0035/E0036 and are now
reproduced on the exact E0042 SRAM source, with E0044's complete normal-command
audit and E0045's fresh physical qualification. The stated protocol limits
remain. D48 adopts the exact qualified files; clean full default-command CI and
its retained replay pass. Alpha.6 publication, downloads, exact image/source
identity and all tag workflows are verified. G2 is complete within these limits.

A protocol that needs a new dedicated RTL path falsifies the current flexibility
hypothesis. First test whether a general instruction or a stated scope change
resolves it, with a measured cost and an explicit decision.

## G3 - Make the chip practical to program

Activated 2026-11-13 after G2 completion. The [toolchain contract](specs/g3-program-toolchain.md)
targets the unchanged qualified `od128-sram` core and interface 0x22. Preserve
all twenty physical inputs and historical program bytes. Commit verified steps
to main; the first deliverable is a versioned assembler and inspectable listing.

Local implementation passes: thirteen examples match the frozen G2 words,
both simulators agree on all 55 public cases (15 expected rejections), and 53
generated files match between Windows and Linux. [E0046](../evidence/E0046-program-toolchain/README.md)
retains the original outputs and all 147 passing repository tests. Clean
clone and Windows/Linux CI at `0297655` now pass; their original records,
351 producing inputs and all artifact/trace identities pass the retained audit.
**Completed 2026-11-13.** All four engineering checks below pass.
[Alpha.7](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v0.1.0-alpha.7)
has 23 anonymously verified assets, 73 verified toolchain bundle members and a
matching public image; all nine tag workflows and their 22 jobs pass. Windows
and Linux produce identical packages, and the standalone distribution rebuilds
all thirteen examples. The [completion audit](../evidence/E0046-program-toolchain/completion-audit.json)
maps every requirement to retained evidence. G4 remains queued; owner fluency
and all original hardware/protocol limits are unchanged.

Completion checks:

- [x] Provide a small assembler with readable instructions, symbols, capacity
  checks, deterministic encoding and useful invalid-program diagnostics.
- [x] Emit a cycle/schedule listing that makes timing assumptions inspectable.
- [x] Provide documented load, readback and run steps, plus versioned UART, SPI
  and I2C examples for the selected ISA.
- [x] From a clean clone, build the examples and reproduce their public-pin
  traces using the pinned workbench and the independent oracle.

Start with an assembler. Build a larger temporal IR/compiler only if a concrete
programming problem justifies it. Compatibility changes need an ISA version and
migration note, not silently changed example bytes.

## G4 - Close and publish the final design

Activated by the owner on 2026-11-14. [D49](decisions/0049-freeze-g4-submission-candidate.md)
and the [acceptance contract](specs/g4-submission-candidate.md) freeze the exact
qualified core before two clean official runs. E0047 records their original
archives, reproduction, current documentation and verified final package.
Commit and push cohesive verified steps throughout. Actual submission and
owner fluency remain separate.

<!-- G4 publication closure from retained evidence -->
**Completed 2026-11-14.** Stable v0.1.0 publishes release source `5bdc0e6b6449a829a5da1f8f9a8060257e974843`.
Both fresh official physical runs, Windows/Linux audit replays, nine
corruption controls per run, standalone examples and all 35 public assets
pass. All nine tag workflows / 22 jobs pass; source/image identity and
the unchanged current rules are verified. The [completion audit](../evidence/E0047-g4-submission-candidate/completion-audit.json)
maps all five checks to retained evidence. Actual entry submission and
owner fluency remain separate.

Completion checks:

- [x] Freeze a candidate by January 4 and run the official 8x4 CMOS5L GDS flow,
  timing checks, precheck and real netlist simulation for the final core.
  Gate-level tests must exercise the actual public loading/protocol paths.
- [x] Reproduce the result from a clean checkout with pinned tools. Retain source
  revisions, commands, timing/area reports, checksums and relevant failures.
- [x] Publish the final verified release and matching workbench package; verify
  download checksums, image/source identity and public access. Update research
  releases after qualified milestones; a planning-only change needs no release.
- [x] Prepare a readable architecture/ISA guide, examples, verification and
  AI-use account, measured tradeoffs, external host/electrical assumptions and
  unresolved limitations. Every positive claim points to evidence.
- [x] Recheck submission rules and assemble the ready-to-submit repository link
  and supporting material by January 11.

This goal ends at submission readiness. Actual competition submission, hardware
spending and fabricated-silicon results remain separate owner decisions.
If a required gate is still failing, report that gap and revise scope explicitly.

## G5 - Reserve a bounded opportunity for a useful breakthrough

Activated 2026-11-15 after G4 completion. [D50](decisions/0050-bounded-firmware-waveform-replay.md)
freezes a triggered three-line waveform and one two-clock edge shift.
The [contract](specs/g5-waveform-replay.md) and E0048 define all observations,
rejection controls and the conservative sixteen-hour elapsed cap for the two
working days. No execution result is claimed at activation.

The [retained original run](../evidence/E0048-waveform-replay/ci-66743b6/README.md)
now qualifies both programs, all 21 cases per simulator, clean reproduction
and the unchanged G3 program suite. Only the selected output edge moves;
twenty physical inputs are unchanged. The successful example is documented.
Windows/Linux packaging and standalone checks pass. All 22 public v0.1.1
assets, original publisher execution, matching registry identity and ten tag
workflows / 23 jobs pass verification. **Completed 2026-11-15** within the
frozen cap; the [completion audit](../evidence/E0048-waveform-replay/completion-audit.json)
maps all three requirements to retained proof. G4's physical source, release
and history remain unchanged; G6 and competition entry remain separate.

Default experiment: use firmware alone to replay an irregular digital waveform
or inject a controlled timing fault. This tests whether the same substrate is
useful beyond the protocols used to design it.

- [x] Before running, choose one use case, a control program, expected pin trace,
  measurement and a two-working-day total investigation budget.
- [x] Demonstrate it through public-pin-loaded programs with zero new RTL, an
  independent trace check, and explicit timing/input limits.
- [x] Keep a successful example and explain its value; retain a failed result
  and stop if the budget expires or mandatory closure slips.

Only start after G2 passes. Decide by December 18; defer if prerequisites are
late. This experiment is optional and does not delay G4. Storage macros or a
different substrate become candidates only if measured area/timing identifies
the corresponding bottleneck. USB/Ethernet, extra engines and further packing
are deferred unless new evidence materially changes the plan.

## G6 - Build independent understanding alongside the chip

When the owner explicitly resumes G6, use the [learning loop](goal.md) and record only demonstrated
fluency:

- [ ] The owner can trace a program from source to pin events and distinguish a
  simulation result, a formal claim, mapped area and routed timing.
- [ ] The owner can rerun one relevant check, predict a small change, inspect the
  outcome and explain a retained failure or assumption.
- [ ] The owner can explain the chosen architecture, the rejected alternative,
  its limits and the final release's provenance in plain language.

Automation may prepare lessons and validate records. Only the owner's
explanation and follow-up reasoning can satisfy these checks. Pending fluency
does not stop engineering under [D8](decisions/0008-decouple-engineering-learning.md).

## G7–G11 - Post-`v1.0.0` Programmability Research Programme (`v0.2`)

**Completed 2026-12-07 (`ALL_GOALS_COMPLETE`).** Adopted under [D86](decisions/0086-adopt-programmability-research-programme-v0.2.md) from [Programmability as a research substrate — Research specification v0.2](https://docs.google.com/document/d/1s6fgl5HiN8o1RkjdIvv0A8agxz9ShSYYFK5fIGMyyNg/edit?tab=t.0) and synthesized in [`docs/reports/programmability-research-v0.2-report.md`](reports/programmability-research-v0.2-report.md). All five goals preserve `v1.0.0` (`45c55f7`, `0x22`, `20/20` locked physical inputs) as an immutable historical baseline verified by [`tools/verify_v1_release.py`](../tools/verify_v1_release.py) and [`tools/verify_research_programme.py`](../tools/verify_research_programme.py).

- **Wave 1 (Parallel, zero-overlap — COMPLETE 2026-12-07):**
  - **G7 (Stage A — COMPLETE):** [g7-v1-capability-inventory.md](specs/g7-v1-capability-inventory.md) · [`v1-capability-inventory.md`](research/v1-capability-inventory.md) · [`E0084`](../evidence/E0084-v1-capability-inventory/README.md) · [`D87`](decisions/0087-g7-v1-capability-inventory.md) (`G7-status.json` verified).
  - **G8 (Stage B — COMPLETE):** [g8-astronomy-timestamp-demo.md](specs/g8-astronomy-timestamp-demo.md) · [`experiments/astronomy_timestamp/README.md`](../experiments/astronomy_timestamp/README.md) · [`E0085`](../evidence/E0085-astronomy-timestamp-demo/README.md) · [`D88`](decisions/0088-g8-astronomy-timestamp-demo.md) (`G8-status.json` verified).
  - **G9 (Comparative + Sail Spec — COMPLETE):** [g9-comparative-programmable-io.md](specs/g9-comparative-programmable-io.md) · [`comparative-programmable-io.md`](research/comparative-programmable-io.md) · [`od128-isa-reference-v1.json`](specs/od128-isa-reference-v1.json) · [`E0086`](../evidence/E0086-comparative-programmable-io/README.md) · [`D89`](decisions/0089-g9-comparative-programmable-io.md) (`G9-status.json` verified).
- **Wave 2 (Chained after `G7` + `G8` + `G9` — COMPLETE 2026-12-07):**
  - **G10 (Stage C — COMPLETE):** [g10-scientific-workloads-and-v2-rfc.md](specs/g10-scientific-workloads-and-v2-rfc.md) · [`experiments/scientific_workloads/README.md`](../experiments/scientific_workloads/README.md) · [`v2-evolution-rfc.md`](research/v2-evolution-rfc.md) · [`E0087`](../evidence/E0087-scientific-workloads-and-v2-rfc/README.md) · [`D90`](decisions/0090-g10-scientific-workloads-and-v2-rfc.md) (`G10-status.json` verified).
- **Wave 3 (Final chained rollup after `G10` — COMPLETE 2026-12-07):**
  - **G11 (Stage D — COMPLETE):** [g11-programmability-research-report.md](specs/g11-programmability-research-report.md) · [`programmability-research-v0.2-report.md`](reports/programmability-research-v0.2-report.md) · [`tools/verify_research_programme.py`](../tools/verify_research_programme.py) · [`E0088`](../evidence/E0088-programmability-research-report/README.md) · [`D91`](decisions/0091-g11-programmability-research-report.md) (`G11-status.json` verified). Fabricated 130 nm silicon, flight/radiation/live-observatory accuracy, SAAO/CASPER collaboration suitability, proposed `v2` (`0x23`) hardware deltas, and owner teach-back `G6` remain explicitly `NOT_EVALUATED`.

## Keeping the goals honest

Keep one active engineering goal. Within it, use one bounded experiment with a
question, frozen conditions, success/failure criteria and retained artifacts.
After each milestone or a material failure, update this file, [state](state.md),
the [backlog](backlog.md) and the [research ledger](research-ledger.md).
Reassess dates and priority when evidence changes; do not convert a missed gate
into a pass. This plan itself supplies no new hardware qualification.
