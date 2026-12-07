# D89: Adopt G9 Four-Axis Comparative Programmable-I/O Study & Sail-Style Executable ISA Reference Specification (`E0086`)

- **Date:** 2026-12-07
- **Status:** Adopted (research, specification, and conformance tooling; `0` RTL or frozen `v1.0.0` hardware changes)
- **Goal / Wave:** `G9` (Wave 1C — Programmability Research Programme v0.2, [D86](0086-adopt-programmability-research-programme-v0.2.md), [G9 spec](../specs/g9-comparative-programmable-io.md))
- **Requirements Addressed:** `R1` (Programmability), `R3` (Portability), `R4` (Evidence integrity)
- **Evidence:** [`evidence/E0086-comparative-programmable-io/result.json`](../../evidence/E0086-comparative-programmable-io/result.json) (`PASS_G9_COMPARATIVE_AND_ISA_SPEC`)

## Context

Section 05 of the Programmability Research Specification v0.2 requires two concrete, falsifiable artifacts before Wave 2 (`G10` multi-domain workloads and R5 `v2` evolution RFC):

1. A source-pinned comparative study evaluating frozen `od128-sram-v1` (interface `0x22`, silicon commit `45c55f7cd95db2a883b0ffb5e864decd62d53601`) against **Raspberry Pi PIO** (`S9`) and **NXP FlexIO** (`AN12174`) across four explicit rubric axes, strictly separating `MEASURED` repo data (`E0045`–`E0083`, notably `E0055`'s matched PIO vs. VM SPI-target comparison) from `UPSTREAM_OTHER_TECH` vendor claims without premature superiority claims.
2. A **RISC-V Sail-inspired machine-readable ISA reference specification** decoupled from RTL and simulator code, paired with an automated cross-implementation conformance checker and negative controls proving R3 portability across `tools/assembler.py`, `tools/od128_sim.py`, and `web/src/studio/od128_engine.mjs`.

## Decision

1. **Pin comparative upstream references in a dedicated lockfile ([`docs/research/comparative-source-lock.json`](../research/comparative-source-lock.json)):**
   - Kept strictly separate from `docs/research/source-lock.json` (which remains frozen and checked by `tools/check_project.py` for `{S9..S12, S13, C1..C3}`).
   - Pins six `UPSTREAM_OTHER_TECH` source families observed on `2026-12-07`: `CMP-PIO-1` (cross-referencing `S9`, RP2040 Datasheet Ch. 3, and E0055's pinned `wokwi/rp2040js` `cab5fae8`), `CMP-FLEXIO-1` (NXP `AN12174` Rev. 0), `CMP-SAIL-1` (`riscv/sail-riscv` commit `158417ba`, release `0.17`, `BSD-2-Clause`), `CMP-SHOC-1` (Coppejans et al. 2013 PASP DOI `10.1086/672156` & SAAO TopsWiki), `CMP-SEXTA-1` (Barry et al. 2015 PASA DOI `10.1017/pasa.2015.15`), and `CMP-CASPER-1` (`casper-astro/mlib_devel` `0b8150e7`, `casper-astro/casperfpga` `f083e0ba`, Hickish et al. 2016 arXiv:1611.01826).
2. **Adopt the four-axis comparative evaluation ([`docs/research/comparative-programmable-io.md`](../research/comparative-programmable-io.md)):**
   - **Axis 1:** Explicitly credits where RP2040 PIO and NXP FlexIO outperform `od128-sram-v1` (hardware TX/RX FIFOs, DMA streaming, multi-SM/multi-channel concurrency, fractional clock dividers / parallel shifters, synchronizer bypass, shipping commercial silicon) while situating `od128-sram-v1`'s standalone 817-line Verilog / 128-word / native-timeout / fail-closed niche.
   - **Axis 2:** Contrasts prose/header specifications against Sail-style declarative ISA decoupling; records that checking against `tools/assembler.py` and `src/m1_engine.v` grounded the exact 9 production mnemonics (`SET`, `WAIT`, `HALT`, `WAIT_PIN`, `LOOP`, `SHIFT_STEP`, `SHIFT_BURST`, `DRIVE`, `SAMPLE`) rather than informal `SHIFT_IN`/`SHIFT_OUT` prose aliases.
   - **Axis 3:** Contrasts proprietary vendor assurance against `od128-sram-v1`'s open cryptographically pinned formal + routed 130 nm CMOS5L signoff chain (`E0045`–`E0083`, `E0086`).
   - **Axis 4:** Summarizes `E0055`/`E0056` `MEASURED` SPI-target abort/watchdog data alongside `E0048` bounded waveform replay (`20/128` words) and astronomy timing context (`SHOC`/`SEXTA`/`CASPER`), with explicit `NOT_EVALUATED` guards for multi-SM/CPU-assisted PIO and FlexIO.
3. **Adopt the Sail-style executable ISA specification ([`docs/specs/od128-isa-reference-v1.json`](../specs/od128-isa-reference-v1.json)) and conformance gate ([`tools/check_isa_spec_conformance.py`](../../tools/check_isa_spec_conformance.py), [`test/test_isa_spec_conformance.py`](../../test/test_isa_spec_conformance.py)):**
   - Encodes runtime interface ID `0x22`, full architectural state, edge-priority rules, exhaustive non-overlapping `[31:0]` bitfield partitions for all 9 production opcodes, 18 encoding test cases, 10 illegal/reserved encodings, and 17 golden conformance vectors (`V01`–`V12f`).
   - Verified in `E0086`: `18/18` 3-way encoding parity (`spec == Python assembler == JS assembler`) and `196` cycle-by-cycle edges compared across `tools/od128_sim.py` and `web/src/studio/od128_engine.mjs` with **`0` disagreements** and `415` golden checkpoints passing.
   - Mandatory negative controls pass (`7/7` pytest): both shifted-offset and partition-preserving swapped-offset mutations in an in-memory spec copy are caught immediately, and all `10/10` illegal/reserved raw opcodes (including `WAIT_PIN[25:24]=2'b11` and serial `phase_op=2'b11`) fail closed into `FAULTED` identically on Python and JS.

## Claim Boundary

- `docs/specs/od128-isa-reference-v1.json` is Sail-inspired (declarative JSON + Python/Node conformance), not a Sail-compiled theorem-prover artifact.
- No frozen `v1.0.0` hardware input (`src/`, `info.yaml`, `tools/production-profile.json`, `docs/research/source-lock.json`, `evidence/E0045`–`E0083`) was modified.
- External PIO, FlexIO, Sail, SHOC, SEXTA, and CASPER references remain `UPSTREAM_OTHER_TECH`; multi-SM PIO, FlexIO under `CHIP_COMPLETE`, and fabricated 130 nm IHP silicon remain `NOT_EVALUATED`.
