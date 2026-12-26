# Submission packet

Updated 2026-12-26: the entry is now the USB and Ethernet chip, interface 0x23.
The [form answers](#form-answers) are for 0x23. The requirement check below and everything after the
answers were written for the earlier 0x22 chip. **No entry has been sent.** The [submission form](https://docs.google.com/forms/d/e/1FAIpQLSedL7exSkltl9oOoXaoSXMcSUmv0WwTRk4mNAC9xCSn_HaEyQ/viewform)
opened on 24 December. Answers for each of its questions are under
[Form answers](#form-answers), and the open items are under [Requirement check](#requirement-check).

## Requirement check

Checked 2026-12-24 against the [competition page and FAQ](https://blog.janestreet.com/protocol-emulator-asic-competition/).
The deadline is 18 January 2027, 11:59pm Anywhere on Earth, which is 19 January 2027, 11:59 UTC.

| Requirement on the page | Status | Where |
|---|---|---|
| Public, open-source repository with RTL and tests | Met | [Repository](https://github.com/KG-khangelani/protocol-emulator-asic) is public under [Apache-2.0](../LICENSE); [RTL](../src/), [tests](../test/) |
| IHP CMOS5L through Tiny Tapeout, at most 8x4 tiles | Met | [`info.yaml`](../info.yaml) sets `8x4`; the routed design uses about 9.17% of the core |
| Passing GDS and precheck from the Tiny Tapeout flow | Met | Runs [43543626249](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/43543626249) and [43543629839](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/43543629839); their Actions artifacts expire 2027-02-12, and copies are attached to [v0.1.0](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v0.1.0) |
| Gate-level simulation (strongly recommended) | Met | 18 public-netlist groups pass in each run, [E0047](../evidence/E0047-g4-submission-candidate/README.md) |
| Reprogrammable after fabrication | Met | Programs load through the public pins, [programming guide](programming.md) |
| UART, SPI and I2C as the starting protocols | Met | [Example catalog](../programs/od128-sram-v1/README.md) |
| Architecture and instruction-set documentation | Met | [Architecture](architecture.md), [ISA](isa.md) |
| Assembler or toolchain with example programs | Met | [Assembler](../tools/assembler.py), [thirteen examples](../programs/od128-sram-v1/README.md) |
| Write-up of the verification approach | Met | [Verification account](verification.md) |
| Description of AI use in the write-up | Met | [AI-use account](ai-use.md) |
| External parts documented | Met | [Host and electrical requirements](#external-host-and-electrical-requirements) |
| One entry per team | Owner to observe | The form can be sent again to update the entry; only the latest version before the deadline is judged |
| Final submission form | Open since 2026-12-24 | [Form](https://docs.google.com/forms/d/e/1FAIpQLSedL7exSkltl9oOoXaoSXMcSUmv0WwTRk4mNAC9xCSn_HaEyQ/viewform); every question was read without sending anything |
| Hosted `ttihp27a` precheck on the exact GDS | Met for the retained GDS | The hosted precheck changed after the qualified runs. The 23 December version passes all 10 checks on the unchanged GDS in run [51655032078](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51655032078), started by [`precheck-hosted`](../.github/workflows/precheck-hosted.yaml). The judged build has the same layout with new timestamps, so its own file was not put through that version |
| Passing GitHub Actions run for the judged version | Met | [Run 51664181313](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51664181313) built `99596a8` on 2026-12-24: build, precheck and netlist tests pass. Its GDS (SHA-256 `a5984dd5…7364`) differs from the qualified `2ae494dd…5a17` only in timestamps, by `tools/compare_gds_records.py`; the netlist is identical |
| Entry sent | Missing: owner action | Paste the [form answers](#form-answers) into the form |

USB low-speed and 10 Mbit Ethernet are stretch goals on the page. The 0x23 chip runs
both; the 0x22 chip supported neither. A video or demo is not required.

Open points for the owner:

- The Tiny Tapeout `ttihp27a` action moved to `cb8b422` on 23 December. Since the
  qualified runs it has a newer LibreLane (3.1.0) and IHP PDK, and the precheck now
  also checks that pins and labels sit over their metal, that LEF shapes stay inside
  the macro, and that cell names use allowed characters. The qualified workflow keeps
  its fixed November versions.
- Selected designs must be submitted to the March 2027 shuttle by Tiny Tapeout's
  deadline. The form asks the entrant to agree to the
  [Tiny Tapeout terms](https://tinytapeout.com/terms/), last updated 14 December 2026.

## Form answers

Read from the form on 2026-12-24. Rewritten on 2026-12-26 for the 0x23 chip
([D135](decisions/0135-switch-the-entry-to-0x23.md)). Five answers have a 100-word limit; these fit it.
File paths are in the repository at the judged commit.

### Team info (owner fills in)

Team name (your own name if working alone), main contact, email address, each
member's name, status and affiliation, and the country for the demo board.

### Tapeout details

**What's your project called?**

> Protocol Emulator ASIC

**What's the URL of your public GitHub repo?**

> https://github.com/KG-khangelani/protocol-emulator-asic

**Which commit SHA or release tag should we judge?**

> 54b424a556da47c631181fb2f875ac5d86d43538

### Your chip

**What does your chip do, and what makes it unique? (max 100 words)**

> A small programmable timing engine with one configurable serial unit beside it. Programs set pins, count clock edges, wait for inputs, repeat blocks and shift bits. The serial unit does what software is too slow for: NRZI or Manchester coding, clock recovery, bit stuffing and CRC. It knows no protocol. A 123-word program makes it a low-speed USB device; a 22-word program sends and receives 10 Mbit/s Ethernet frames at once. Existing programs, such as UART, SPI and I2C, keep their timing in clock cycles. Up to 255 32-bit instructions sit in one SRAM macro and load through public pins.

**Which protocols have you demonstrated? (max 100 words)**

> In simulation: low-speed USB device (endpoint 0, enumeration with retries), 10 Mbit/s Ethernet frames in both directions, UART, SPI host and target, I2C controller, 1-Wire, WS2812B, JTAG, PS/2 receive, Manchester, I2S and DMX512. On two iCE40 boards at 12 MHz: USB at its real rate, Ethernet framing at one fifth of its rate, and UART (evidence/E0133-frame-board). A host controller loads programs and supplies USB descriptors or Ethernet data. To see USB and Ethernet run, use `python test/test_frame_unit.py` (needs Verilator). Register map and instructions: docs/specs/frame-unit.md.

**Which 2-3 capabilities are you most proud of? (max 100 words)**

> 1. One generic serial unit serves both USB and Ethernet; only the program and 18 configuration bytes differ (docs/specs/frame-unit.md).
> 2. The Ethernet receiver works with ±15 ns of jitter on every edge; 10BASE-T asks for ±13.5 ns. It samples on both clock edges, so 60 MHz is enough (experiments/frame_unit/README.md).
> 3. Old programs still run unchanged. The v1 instructions are proved equivalent to the earlier engine, and 22 programs match its model on every clock.
>
> Untested: silicon, and real USB or Ethernet equipment.

**How did you verify your design? (max 100 words)**

> Simulated USB hosts and Ethernet partners judge only the public pins, with damaged packets, lost replies, clock error and jitter. Two simulators must agree on every recorded clock, and the built gate-level netlist must give the same pins. Five formal proofs cover the old instructions, the program store and the queue rules. The tests were tested too: 57 hardware faults were injected; the first run found 51, and new tests catch the other six. Two independent AI reviews found about 30 weaknesses, now fixed or documented. To rerun: `python test/test_frame_unit.py`; the gds workflow repeats the tests, proofs and netlist runs.

**If you used AI tools, how did you convince yourself of the design's correctness and consistency with the spec? (max 100 words)**

This one speaks for the owner. Edit it until it is true of what you did yourself.

> AI tools wrote most of the RTL, tests and documentation (docs/ai-use.md), so I relied on checks rather than AI explanations. The tests act as the USB host or Ethernet partner and build their signals separately from the chip's programs. Two simulators and the built netlist must give the same pins, and formal tools prove that the earlier instructions still behave the same. The chip also ran on FPGA boards. Injected faults must be caught. One limit remains: the tests and properties were also AI-assisted, so a shared wrong assumption could survive. Failed attempts are summarised in experiments/frame_unit/README.md.

**Where can we read about your design?**

> Architecture, registers and new instructions: https://github.com/KG-khangelani/protocol-emulator-asic/blob/main/docs/specs/frame-unit.md
> Results and limits: https://github.com/KG-khangelani/protocol-emulator-asic/blob/main/experiments/frame_unit/README.md
> Earlier engine, kept inside this chip: https://github.com/KG-khangelani/protocol-emulator-asic/blob/main/docs/architecture.md
> Its instruction set: https://github.com/KG-khangelani/protocol-emulator-asic/blob/main/docs/isa.md
> USB and Ethernet programs with their small assembler: https://github.com/KG-khangelani/protocol-emulator-asic/tree/main/experiments/frame_unit
> Assembler and programming guide for the earlier engine: https://github.com/KG-khangelani/protocol-emulator-asic/blob/main/docs/programming.md
> FPGA runs: https://github.com/KG-khangelani/protocol-emulator-asic/blob/main/evidence/E0133-frame-board/README.md
> Unusual techniques: program SRAM with next-address prefetch (https://github.com/KG-khangelani/protocol-emulator-asic/blob/main/docs/decisions/0042-screen-synchronous-sram-with-prefetch.md) and custom SRAM power connections (https://github.com/KG-khangelani/protocol-emulator-asic/blob/main/docs/decisions/0043-qualify-sram-physical-integration.md).

### Tiny Tapeout

**Did the Tiny Tapeout flow and the hosted ttihp27a precheck pass on the exact GDS you're submitting?**

> Yes, built on GitHub Actions

The linked run includes both the November precheck and the 23 December version, on the same GDS.

**Link to the passing GitHub Actions run for the submitted version.**

> https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/51965859795

### Flow, licenses and shuttle

**Did you change anything in the flow that we or Tiny Tapeout should know about?**

> Yes. The program memory is one IHP SRAM macro (RM_IHPSG13_1P_256x32_c2_bm_bist), and it needs changes to the standard flow:
> - Five steps are added to LibreLane's Classic flow by librelane_plugin_sram.py. All 80 original steps stay in place. These connect and check the SRAM power pins, handle its input buffers, and export only the full-height power stripes.
> - A sixth step, relief.tcl, loaded by librelane_plugin_zz_relief.py, puts buffers on the SRAM pins and on long wires, then routes again.
> - The first antenna repair uses metal jumpers only.
> - src/signoff.sdc sets the final timing check to 60 MHz (16.666 ns), while placement and routing aim at 15 ns.
> - src/sram_pdn.tcl replaces the default power-grid script.
> - sram_magicrc.tcl aligns two Magic contact rules with the KLayout rules that precheck uses. Magic DRC and LVS stay on. Reason: docs/decisions/0046-align-magic-contact-rules-with-pinned-references.md
> - The build uses fixed versions: LibreLane 3.1.0.dev4 with a pinned container image, tt-gds-action 5e7361f and tt-support-tools 9d13ff3.
> Before the layout, the build prints the SHA-256 of every input that differs from our earlier 0x22 chip and checks the shared ones against tools/production-profile.json.

**Which open-source licenses cover your design and documentation?**

> Apache-2.0 covers both the design and the documentation: https://github.com/KG-khangelani/protocol-emulator-asic/blob/main/LICENSE
> The SRAM macro comes from the IHP Open PDK, also Apache-2.0. Third-party notices: https://github.com/KG-khangelani/protocol-emulator-asic/blob/main/THIRD_PARTY_NOTICES.md

**If selected, could you help with any small, non-functional fixes needed for the March 2027 shuttle?**

Owner chooses Yes, No or Not sure.

**Any timing constraints we should know about?** (optional)

The question can mean chip timing or your availability. This covers the chip; add any
dates in February or March 2027 when you are away.

> The chip needs a 60 MHz clock for USB and Ethernet. Worst slack at 60 MHz is +2.424 ns setup at the slow corner and +0.071 ns hold at the fast corner. Placement and routing aim at 15 ns.

### Featuring your work (owner fills in)

Whether Jane Street may feature the project, how to be credited, who wants to hear
about jobs there, any comments, and agreement to the Tiny Tapeout terms.

## Release status on 7 December 2026

**G1–G5, `v0.1.0`/`v0.1.1`, `v1.0.0` release-readiness audit (`E0083`), 12 zero-RTL protocol/waveform families (`E0068`, `E0071`, `E0082`), formal RTL↔routed-netlist EQY (`E0077`), full-flow routed 130 nm Pareto ablations (`E0075`), Z3 SMT compiler (`E0076`), and tape-out physical signoff (`E0074`, `E0078`–`E0081`) are verified on the unchanged frozen `v0.1.0` (`45c55f7`, `0x22`) hardware.** Post-release FabricFox FPGA trials (`E0052`–`E0066`) add live physical-hardware demonstrations at 12.5 MHz without altering the 20 SHA-256 locked silicon inputs (`PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM`). One-command audit: `python tools/verify_v1_release.py` (after the [README setup](../README.md#run-the-judge-audit)).

<!-- G4 physical qualification from retained E0047 records -->
This packet collects the design, software and evidence for the Jane Street
Protocol Emulator ASIC competition. No competition entry has been submitted.
The completion decision belongs to [E0047](../evidence/E0047-g4-submission-candidate/README.md)
and the five checks in [G4](goals.md#g4---close-and-publish-the-final-design).

## Entry information

| Field | Prepared material |
|---|---|
| Project | Protocol Emulator ASIC |
| Public repository | [KG-khangelani/protocol-emulator-asic](https://github.com/KG-khangelani/protocol-emulator-asic) |
| Current production interface | `od128-sram-v1`, runtime identity `0x22` |
| Physical allocation | IHP CMOS5L, 8x4 Tiny Tapeout tiles, 20 ns clock target |
| Frozen G4 physical source | [`45c55f7cd95db2a883b0ffb5e864decd62d53601`](https://github.com/KG-khangelani/protocol-emulator-asic/tree/45c55f7cd95db2a883b0ffb5e864decd62d53601) |
| Competition release | [v1.0.0](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v1.0.0), tag commit `9ed293edfa8f4121d50b93b861c76d496788db1b`, published 2026-12-07; same frozen physical inputs as v0.1.0 |
| Physical release | [v0.1.0](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v0.1.0), source `5bdc0e6b6449a829a5da1f8f9a8060257e974843`; [publication audit](../evidence/E0047-g4-submission-candidate/publication/README.md) |
| Additional firmware example | [v0.1.1](https://github.com/KG-khangelani/protocol-emulator-asic/releases/tag/v0.1.1), source `022834146efcb5f388a4d6ec23b3b705a0df7ef8`; [G5 publication audit](../evidence/E0048-waveform-replay/publication/README.md). The v0.1.0 physical reference is unchanged. |
| Workbench package | [Public container package](https://github.com/KG-khangelani/protocol-emulator-asic/pkgs/container/protocol-emulator-asic-workbench); `ghcr.io/kg-khangelani/protocol-emulator-asic-workbench@sha256:a22fc6626bc4f61b52cd6a32793cec86f718f0943d078ad03cfbf8dc7932af88` |

The final documentation/release revision can follow the physical producer
revision. E0047 verifies all twenty frozen physical inputs and the reviewed program
bytes against the release commit; the publication audit binds those
identities to the actual public downloads.

## Design description

One reloadable temporal engine expresses UART, SPI and I2C through ordinary
programs. The same datapath sets GPIO values and directions, counts accepted
clock edges, waits for synchronized input levels, repeats bounded blocks and
shifts bytes. A general timeout branch abandons an incomplete operation so
firmware can perform cleanup. Open-drain output is a serial drive option.
The RTL contains no separate UART, SPI or I2C controller.

The production chip exposes 128 logical 32-bit words in one 256-by-32 SRAM
macro, alongside 353 register bits. SRAM and next-address prefetch made the
larger program store physically viable while preserving the selected
instruction schedules. Public loading and clocked readback let a host verify
the complete image before execution. The versioned assembler emits machine
bytes, decoded JSON, timing listings and a pin-level loading plan.

Thirteen readable examples cover UART transmit and bounded two-frame receive,
all four SPI modes in both bit orders, and I2C write, read and repeated-START
transactions. They use G2's reviewed machine words. This demonstrates useful
reprogramming on one core; it does not establish the smallest possible ISA or
support for every peripheral. See the [architecture](architecture.md),
[instruction set](isa.md), [programming guide](programming.md) and
[example catalog](../programs/od128-sram-v1/README.md).

G5 demonstrates reuse beyond those protocols: two 20-word programs generate
an externally triggered, irregular three-line waveform. One delays a selected
edge by two clocks and compensates before the next transition. Both simulators
and a clean clone reproduce the public-pin records, including trigger,
timeout, readback and cleanup controls. No RTL changes were needed. The
[example guide](waveform-replay.md) explains its value and timing limits;
[E0048](../evidence/E0048-waveform-replay/README.md) retains the qualification,
failed attempts and verified distribution. This is digital simulation evidence,
with no physical fixture or analog-fault claim.

Building on the same frozen `v0.1.0` RTL and submitted gate-level netlist (`2a0304ae...`), three subsequent firmware campaigns expand the demonstrated zero-RTL matrix to **12 distinct protocol and modulation families** with byte-for-byte identical public-pin traces across Icarus RTL, Verilator RTL, and the submitted `v0.1.0` CMOS5L gate-level netlist:
- **[D70](decisions/0070-qualify-firmware-protocol-versatility-pack.md) / [E0068](../evidence/E0068-protocol-versatility-pack/README.md):** **WS2812B / NeoPixel** pulse-width NZR (18 words, 800 kHz), **IEEE 1149.1 JTAG TAP** 4-wire scan (60 words, 1 MHz), and externally clocked open-drain **PS/2 RX** (24 words, 12.5 kHz with parity & watchdog; 24/24 cases). See [protocol versatility pack guide](protocol-pack.md).
- **[D73](decisions/0073-qualify-self-clocking-manchester-and-fix-atlas-set-decode.md) / [E0071](../evidence/E0071-manchester-cdr/README.md):** Self-clocking **Manchester TX** (92 words, 1.000 Mbit/s 0-skew arbitrary `TX0`) and single-wire **Per-Bit CDR RX** (65 words, Hi-Z +19.0%/−13.8% clock-drift recovery + TX→RX loopback; 24/24 cases).
- **[D84](decisions/0084-qualify-i2s-dmx512-and-freeze-v1-silicon.md) / [E0082](../evidence/E0082-v1-audio-lighting-protocols/README.md):** **Philips I²S Stereo Digital Audio Master** (30 words, 1.000 MHz zero-jitter `BCLK`, exact Philips 1-BCLK WS-to-MSB offset, arbitrary Left `TX0` / Right `TX1` PCM) and **ANSI E1.11 DMX512-A Stage Lighting TX** (18 words, exact `92.00 µs` BREAK, `12.00 µs` MAB, `250.000 kbaud` `8N2`, Null Start Code `0x00` + arbitrary Dimmer Slots `TX0`/`TX1`; 16/16 cases).

In parallel, **[E0074](../evidence/E0074-postroute-silicon-characterization/README.md)–[E0081](../evidence/E0081-cmp-density-critpath-sdf-drc/README.md)** added lower-level verification and signoff checks on the frozen `v0.1.0` candidate, and a narrower set on the two routed comparison layouts `od128-min` and `council 2'b11`. The comparison layouts are not signed off: E0075's report did not measure their slew, capacitance and fanout limits, and a later recheck ([E0092](../evidence/E0092-routed-controls/README.md)) found violations on both. The submitted `v0.1.0` layout has none ([E0080](../evidence/E0080-cts-ocv-si-antenna-signoff/README.md)). The checks cover formal RTL↔routed-netlist equivalence (`Yosys` `532/532` proven + single-gate mutant caught, `E0077`), 3-corner OpenSTA `Fmax` (`69.42 / 89.98 / 98.94 MHz`, `E0074`), Z3 SMT timing lower bounds (`E0076`), Magic SPICE transistor inventory (`265,850` MOSFETs / `560.39 mm` gate width, `38.76 pF` SPEF, `E0078`), final-ODB 144-bridge PDN + OpenROAD `PDNSim` `100%` surge (`1.499 mV`) + 75%-severed-bridge causal ablation (`+24.7%` IR penalty, `E0079`), `76`-buffer CTS skew (`186.1 ps` slow) + OCV failure cliffs (`±13.08%` Hold / `±42.24%` Setup, `E0080`), local 2D CMP density (`0` overfill), 3-chip official `327`-rule IHP KLayout DRC (`0` violations), and pure clock-launched adversarial `_7498_/D` SDF timing (`12.20 ns` slow, `E0081`). Dedicated DV closure adds an automated **30-mutant 3-layer RTL mutation kill matrix** (`30/30` = `100.00%` union across directed `29/30`, 40-seed fuzzer `28/30`, and SymbiYosys + Z3 formal `24/30`, [E0089](../evidence/E0089-rtl-mutation-kill-matrix/README.md)) and **Verilator 5.051 RTL coverage + constrained-random adversarial bus fuzzing** (`95.71%` line, `98.31%` branch, `99.78%` toggle, `94.69%` MC/DC expr with `0` unexplained reachable gaps; `63/63` functional covergroups; `282,271` zero-mismatch edges, [E0090](../evidence/E0090-verilator-coverage-and-bus-fuzzer/README.md)). All results — including live in-browser RTL fault injection ([D94](decisions/0094-studio-verification-and-fault-injection-lab.md)) — are inspectable in the live React 19 [Silicon & Protocol Studio](https://kg-khangelani.github.io/protocol-emulator-asic/studio/) and auditable in one command via [`tools/verify_v1_release.py`](../tools/verify_v1_release.py) ([E0083](../evidence/E0083-v1-release-readiness-audit/README.md)).

The design process retained losing alternatives. G1's timed-GPIO P candidate
reduced routed standard-cell area but failed its fanout limit. G2's larger
register-backed stores failed placement or routing; the SRAM approach passed
the original physical gates. Those decisions and failures remain in
[D35](decisions/0035-select-compact10-physical-pilot.md),
[E0036](../evidence/E0036-g2-store-and-ci/README.md),
[E0042](../evidence/E0042-sram-prefetch-screen/README.md) and
[E0045](../evidence/E0045-g2-sram-qualification/README.md).

### Architectural tradeoffs and framing

`od128-sram-v1` is deliberately scoped as a **compact, single-stream deterministic temporal sequencer** rather than a general-purpose MCU or multi-engine PIO array:

- **What it optimizes for:** Cycle-exact, deterministic pin timing directly inspectable from an assembly listing; zero protocol-specific RTL blocks; compact silicon footprint (~9.17% of the 8×4 die including the 256×32 SRAM macro); and fully audited, twice-reproduced physical closure.
- **Explicit tradeoffs left on the table:** No streaming TX/RX FIFOs (two TX payload bytes and one completed RX byte), no subroutines or data-dependent branches (so multi-phase transactions like combined I²C write+read take 96 words and a two-command SPI target takes 126 words), and only 128 of the SRAM macro's 256 physical words are addressed by the 0x22 interface. Compared against FIFO-equipped or multi-engine peer designs reviewed in the [24 November technical review council](reports/2026-11-24-technical-review-council.md), freezing `v0.1.0` traded continuous autonomous streaming and concurrency for deterministic verification and clean tapeout readiness well ahead of the deadline.

## Material for review

The current reading of the rules is in [Requirement check](#requirement-check).
Before that, the page was compared on **2026-12-02**, when its HTML was identical to
the November 14 and November 24 observations ([record](research/rule-reviews/2026-12-02.json)).
The 2026-12-23 reading used a copy retrieved that day by a fetch service, so its
bytes were not compared with the earlier digest.

The [2026-12-02 Tiny Tapeout CMOS5L shuttle-policy audit](research/shuttle-policy-audit-2026-12-02.md)
additionally checked our frozen physical flow against `TinyTapeout/ttihp-cmos5l-sram-example@15ac9bc`,
`TinyTapeout/tt-gds-action@ttihp27a`, and `TinyTapeout/tt-support-tools@01145c3`.
Root-level LibreLane plugins, custom `PDN_CFG`, full-height Metal4 power-port trimming, and
KLayout-as-authority DRC match Tiny Tapeout's own CMOS5L SRAM pattern; upstream `ttihp27a`
changes since our qualified pin affected only `docs`, `custom_gds`, and `viewer` actions.
Shuttle intake confirmation (artifact vs. re-hardening, D46 `MAGICRC` disclosure, and whether
to refresh the locked `info.yaml` title `"Protocol Emulator ASIC - G2"`) is queued for the
final submission form.

The judging guidance emphasizes reprogrammability, verification and a clear
write-up. Our review path is the shared engine and its protocol examples,
G5's additional firmware use, then the measured design decisions and evidence
below. This is our presentation choice, not a new competition requirement.

| Published requirement | Repository material | G4 closure condition |
|---|---|---|
| Public source, RTL and tests | [RTL](../src/), [tests](../test/), [license](../LICENSE), [programming tools](programming.md) | Verify the final public source and download identities. |
| Tiny Tapeout GDS and precheck | [Production workflow](../.github/workflows/gds.yaml), [fresh G4 qualification](../evidence/E0047-g4-submission-candidate/README.md) | Both runs pass every required physical, precheck and public-netlist gate; original archives and frozen replays are retained. |
| Architecture and instruction set | [Architecture](architecture.md), [ISA](isa.md), [Tiny Tapeout datasheet](info.md) | Check the guides against the frozen implementation. |
| Programming tools and examples | [Assembler](../tools/assembler.py), [programming guide](programming.md), [thirteen examples](../programs/od128-sram-v1/README.md) | Verify clean CI, standalone distribution and deterministic packaging. |
| Verification approach | [Verification guide](verification.md), [research ledger](research-ledger.md), [evidence index](../evidence/README.md) | Retain original archives, frozen replay and failed controls. |
| Description of AI use | [AI-use account](ai-use.md) | Preserve a candid account of assistance and independent-check limits. |

Gate-level simulation is recommended in the FAQ and is a required project
gate. Both fresh runs execute the actual submitted netlist. They were registered
before interpretation and use separate clean checkouts of the same frozen source.

| Role | Official run | Retained qualification |
|---|---|---|
| Candidate | [43543626249](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/43543626249) | [Complete audit](../evidence/E0047-g4-submission-candidate/ci-43543626249/README.md): 6 original ZIPs, 10 prechecks, 18 public-netlist groups, Windows/Linux replay and 9 rejected corruptions. |
| Reproduction | [43543629839](https://github.com/KG-khangelani/protocol-emulator-asic/actions/runs/43543629839) | [Complete audit](../evidence/E0047-g4-submission-candidate/ci-43543629839/README.md): 6 original ZIPs, 10 prechecks, 18 public-netlist groups, Windows/Linux replay and 9 rejected corruptions. |

Each reports +5.595886/+0.120791 ns setup/hold slack at 20 ns and
61,294.1 square micrometres of routed standard-cell area, separate from SRAM.
Only 764 bytes across 191 BGNLIB/BGNSTR timestamp records differ; all 995,697 GDS records have the same structure and all geometry records agree.
Netlist, timing/area, recorded stage states and public observations agree.
The flow has 85 configured entries, 77 executed top-level stages, 2 nested antenna stages and 8 frozen gate-disabled entries.
See the [reproduction record](../evidence/E0047-g4-submission-candidate/reproduction.json).

G2 continuity is recorded separately: its original geometry agrees after
timestamp normalization, with matching netlist, physical inputs, metrics
and public records. Its historical qualification and adoption are preserved.

## External host and electrical requirements

The official FAQ describes 3.3 V demo-board I/O and permits external pull-ups,
transceivers and level shifting. Match the attached hardware to those I/O
levels; the chip's internal timing results do not qualify board voltage,
pad settling, pull-up sizing, bus capacitance or cable behavior.

The host loads the program after power-up with the project selected. It owns
the clock, holds reset low through a rising edge, and isolates the external
protocol partner. The host drives the shared pins only for writes. It releases
all eight before selecting a read. The released macro-port test plan exercises
two enable-low flush edges in its simulation harness.

For a continuously selected project, the additional `ColdLoad` command keeps
enable high throughout. Once every byte and both payload registers have passed
readback, the controller parks the clock low and releases its data pins. It
selects `E7`, reconnects the peer at idle, gives two `E7` clocks, settles at
`67`, settles at `00`, then starts the runtime clock. The digital UART peer
delivered `96 69` under the released host's framing checks. This command is
available in the post-release checkout at `550065b`. [Command and scope](programming.md#cold-load-the-selected-chip-in-simulation) · [E0050](../evidence/E0050-powered-cold-loader/README.md)

A post-release FabricFox v2 configuration also read the image back and
delivered both UART bytes in decoded-package simulation at 12.5 MHz. The
50 MHz FPGA route failed timing. Subsequent live campaigns on physical Welland
FabricFox iCE40UP5K + RP2350 boards (12.5 MHz) exercised four protocol families
on real hardware without changing the frozen `v0.1.0` RTL:

- **UART ([E0052](../evidence/E0052-remote-uart/README.md)–[E0054](../evidence/E0054-separate-oscillators/README.md)):** Two boards delivered valid two-byte pairs and rejected framing faults at exact rate, ±2% programmed baud offsets, and independent physical oscillators (FPGA internal HFOSC vs. RP2350 crystal) within host-service bounds.
- **SPI target recovery ([E0056](../evidence/E0056-spi-target-watchdog/README.md), [E0057](../evidence/E0057-remote-spi/README.md), [E0065](../evidence/E0065-spi-branch-bias/README.md)):** A 126-word firmware image passed 384/384 scaled abort-and-reselect handoffs and 32/32 stalled-clock timeouts on board 4 (and 2,688 50 MHz digital schedules); unscaled 50 MHz deadlines missed on the 12.5 MHz FPGA as expected.
- **I²C controller ([E0058](../evidence/E0058-i2c-guard/README.md), [E0060](../evidence/E0060-i2c-receiver/README.md), [E0064](../evidence/E0064-i2c-target-stretch/README.md)):** Native RP2350B target reads on GPIO18/19 gave 12/12 clean raw decodes, 16 stretched-clock reads succeeded, and 8 withheld/late replies halted cleanly at the 4.00016 ms timeout boundary.
- **1-Wire master ([E0061](../evidence/E0061-onewire-board-controls/README.md), [E0062](../evidence/E0062-onewire-peer/README.md), [E0066](../evidence/E0066-pico-sensor-reference/README.md)):** Passed 6 absent/stuck bus controls and 12 physical 17-slot exchanges (`CC B4` + power-mode slot) with a scripted RP2350 peer; standalone Pico sensor acquisition is prepared for real DS18B20 units.

These board runs validate live physical execution on an iCE40UP5K surrogate;
analog receiver margins and fabricated IHP 130 nm pad electricals remain separate.

| Workload | Demonstrated digital boundary |
|---|---|
| UART | The examples use 434 accepted edges per bit, approximately 115,207 baud at the 50 MHz target. RX is a bounded two-frame batch with one raw-result register. Host service must meet `H >= 1`, `L >= 1`, `H + L <= 10P`; acceptance waits for framing validation and successful terminal state. Raw-valid is not a frame verdict or FIFO. See the [host-service contract](specs/p-uart-rx-host-service.md). |
| SPI | The examples use a 25-edge half-period and both bit orders in modes 0-3. MISO must satisfy the declared held-response envelope; edge-only responses are deliberate failing controls. See the [SPI contract](specs/p-spi-host-4mode.md). |
| I2C | One controller uses open-drain SCL/SDA with external pull-ups. The qualified write/read/repeated-START cases include ACK/NACK, stretching and bounded timeout cleanup under the [digital Standard-mode contract](specs/p-i2c-controller-100k.md). Analog rise/fall behavior and broad peripheral interoperability are untested. |

The 50 MHz clock is the qualified physical-flow target, not measured Fmax.
Netlist tests are functional zero-delay simulation; routed timing is a separate
analysis. The fast model set combines -40 C standard cells and -55 C SRAM.
Calibrated receiver-end release, fabricated-silicon captures and continuous
autonomous UART service remain open.

## Reproduce and finish the packet

From the selected release checkout, with Docker running, use the locked
workbench commands described in the [verification](verification.md) and
[programming](programming.md) guides:

```powershell
.\tools\workbench.ps1 All
.\tools\workbench.ps1 Evidence
.\tools\workbench.ps1 Programs
.\tools\workbench.ps1 ProgramTest
```

Linux uses `./tools/workbench.sh` with the same action names. Each retained
physical qualification directory describes its exact replay command and scope.
The reproduction helper compares both original layouts and the separate G2
reference after those retained audits have run.

<!-- G4 publication closure from retained evidence -->
Publication is verified for stable `v0.1.0` at release source `5bdc0e6b6449a829a5da1f8f9a8060257e974843`. All 35 public assets, 435 bundle members and the matching workbench image/source identities pass; all nine tag workflows / 22 jobs pass. Windows and Linux produce 17 byte-identical assets, and the standalone bundle rebuilds all thirteen examples into 52 identical files. See the [publication audit](../evidence/E0047-g4-submission-candidate/publication/README.md) and [completion audit](../evidence/E0047-g4-submission-candidate/completion-audit.json).

The official page was last read on **2026-12-23** and had no final form. Read it
again at the package review and before entry.
The January 11 package review and January 18, 2027 filing deadline are tracked
in the [backlog](backlog.md). The original G4 packet and its
completion record remain preserved at the v0.1.0 release.
