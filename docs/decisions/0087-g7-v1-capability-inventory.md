# D87: Freeze Versioned `v1.0.0` Capability Inventory and Immutability Audit (`G7` / `E0084`)

- **Date:** 2026-12-07
- **Status:** Adopted (`E0084`, `PASS_G7_V1_CAPABILITY_INVENTORY`; zero RTL or `v1.0.0` baseline edits)
- **Related:** D48, D49, D84, D85, D86, [G7 Spec](../specs/g7-v1-capability-inventory.md), [`v1-capability-inventory.json`](../research/v1-capability-inventory.json)

## Context

Stage A (`G7`, Wave 1A) of the Programmability Research Programme v0.2 (`D86`) requires freezing a versioned, machine-checkable capability inventory for the unchanged `v1.0.0` substrate (`od128-sram-v1`, runtime interface `0x22`, `8×4` IHP SG13CMOS5L, physical silicon commit `45c55f7cd95db2a883b0ffb5e864decd62d53601`, `v1.0.0` tag object `d4c6f101...` → commit `9ed293ed...`) before downstream comparative, astronomy, multi-domain workload, and `v2` RFC decisions (`G10`–`G11`) build upon it.

Without a mechanical contract binding every workload to disjoint R1 programmability labels, R4 execution-status/provenance tiers, real assembled word counts, and immutable manifest SHA-256 digests, variant files could be double-counted, host-adapter dependencies could be obscured, or post-route/FPGA results could be overstated as fabricated silicon.

## Decision

1. **Adopt [`docs/research/v1-capability-inventory.json`](../research/v1-capability-inventory.json) (`schema: "v1-capability-inventory-v1"`) and [`docs/research/v1-capability-inventory.md`](../research/v1-capability-inventory.md)** as the canonical frozen capability baseline for `v1.0.0`:
   - Classifies `21` distinct workload entries across all four disjoint **R1** labels (`11` `REPRESENTABLE_ON_V1`, `3` `REPRESENTABLE_WITH_HOST_ADAPTER`, `6` `UNSUPPORTED_BY_V1_ISA`, `1` `INCONCLUSIVE`), covering all `12` qualified protocol/waveform families (`W01`–`W12`, `0` RTL delta, `<= 126/128` words), both `E0070` bounded event fixtures (`W13` `detector` 14w / 28 edges, `W14` `feed_fixture` 13w / 15 edges), six explicit unsupported workload classes (`W15` 10BASE-T `< 100 MHz` per `E0076`, `W16` CAN/USB-LS dynamic bit-stuffing & CRC, `W17` continuous autonomous rearming/streaming without host reload per `E0070`/`E0045`/`E0082`, `W18` monotonic wall-clock UTC timestamping, `W19` FITS header parsing, `W20` dynamic-`TX0` SPI target abort without `council 2'b11` per `E0073`/`E0075`), and one open physical sensor/analog interoperability boundary (`W21`).
   - Enforces zero double-counting by grouping mode/order/clock/historical variants inside their parent families (e.g., 8 SPI mode/order sources = `W02`; 3 I²C sources + E0058 108w guard = `W04`; UART TX/RX + FPGA/Z3/ablation variants = `W01`).
   - Tags every claim (`C01`–`C14`) with both **R4** execution status and provenance tier (`MODEL_SIMULATION`, `POST_ROUTE_SIGNOFF`, `FPGA_SURROGATE`, `FABRICATED_SILICON`, `OFFLINE_SYNTHETIC_FIXTURE`, `UPSTREAM_OTHER_TECH`).
2. **Adopt [`tools/audit_v1_inventory.py`](../../tools/audit_v1_inventory.py) and [`test/test_v1_inventory.py`](../../test/test_v1_inventory.py)** (recorded in `evidence/E0084-v1-capability-inventory/`):
   - Verifies git tag and commit identities for `v0.1.0`, `v0.1.1`, and `v1.0.0`.
   - Verifies all `20/20` locked physical inputs via `tools/production_sram.py`, `42` pinned evidence manifests across `E0045`–`E0083` (including `16/16` parity with `E0083`), and `6` release/governance files.
   - Re-assembles/re-compiles all `27` committed `.asm` and `event-program-v1` `.json` sources through `tools/assembler.py` and `tools/event_program.py`, confirming exact `word_count <= 128` and `binary_sha256` equality.
   - Fails closed on mandatory negative controls: rejects over-capacity (`> 128` words) or missing-evidence `REPRESENTABLE_ON_V1` entries, rejects double-counting or non-zero RTL delta, rejects promoting `FABRICATED_SILICON` or `G6` out of `NOT_EVALUATED`, and rejects any tampered manifest, locked-input, or git-tag digest.

## Claim Boundary

D87 and `E0084` establish capability classification and historical immutability on the unchanged `v1.0.0` baseline only. Fabricated 130 nm IHP CMOS5L silicon (`C10`), flight qualification (`C11`), radiation tolerance (`C12`), field/observatory accuracy (`C13`), and owner teach-back fluency (`C14` / `G6`) remain explicitly `NOT_EVALUATED`. Shared index rollup (`docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`, `evidence/README.md`) is deferred to Wave 3 (`G11`) per `D86`.
