# E0072 — Complete 10-variant IHP 130 nm SG13CMOS5L ISA ablation & Pareto frontier (`H3`)

Executed **2026-12-06** inside the pinned LibreLane container (`ghcr.io/librelane/librelane@sha256:b4f7c1e0...`, Yosys 0.69 + ABC, network disabled) against the exact pinned IHP 130 nm SG13CMOS5L Liberty pair (`sg13cmos5l_stdcell_typ_1p20V_25C.lib` + `RM_IHPSG13_1P_256x32_c2_bm_bist_typ_1p20V_25C.lib`, SHA-256 verified against `E0042`), paired with Icarus Verilog functional proofs of the two key frontier architectures.

## Question (`H3`)

Is the 9-instruction `od128-sram-v1` ISA near minimal? What is the exact IHP 130 nm SG13CMOS5L mapped standard-cell area and flip-flop cost of every individual instruction feature, the pure timed-GPIO floor, a minimal 10-protocol subset, and a zero-FF extension that resolves the formally proved Abort-Coupling Obstruction?

## Measured complete-chip IHP 130 nm SG13CMOS5L Pareto table

All 10 variants synthesize the **complete `tt_um_khangelani_protocol_emulator` top** (real 256×32 SRAM macro `49,488.4992 µm²`, 16-bank public loader, synchronizer, data registers, and all 24 public pins) under the exact E0049 nominal mapping recipe. Production `src/` and all 20 locked inputs in [`tools/production-profile.json`](../../tools/production-profile.json) remain untouched.

| Variant | Std cells | FFs (Δ) | Logic area (µm²) | Δ Logic (%) | Total + SRAM (µm²) | Δ Total (%) | Protocol coverage (≤ 128 words) |
|---|---:|---:|---:|---:|---:|---:|---|
| **`reference`** (`od128-sram-v1`, 9 ops) | 3,227 | 353 (0) | 44,717.8158 | 0.00% | 94,206.3150 | 0.00% | **10/10** (exact E0049 calibration match to 4 decimals) |
| **`council_non_abort_waitpin`** (`WAIT_PIN[25:24]=2'b11`) | 3,168 | **353 (0)** | **44,349.0768** | **−0.82%** | **93,837.5760** | **−0.39%** | **10/10 + dynamic-`TX0` full-duplex SPI target** (88w, 100 ns CS abort!) |
| **`no_open_drain`** | 2,966 | 353 (0) | 42,365.3328 | −5.26% | 91,853.8320 | −2.50% | 6/10 (loses I²C, 1-Wire TX, PS/2 & Manchester open-drain RX) |
| **`no_timeout_skip`** | 2,970 | 352 (−1) | 42,133.0140 | −5.78% | 91,621.5132 | −2.74% | 9/10 (loses non-destructive mid-shift skip for Manchester TX/CDR RX) |
| **`no_burst`** (`SHIFT_BURST` ablated) | 2,882 | 352 (−1) | 41,620.2192 | −6.93% | 91,108.7184 | −3.29% | **10/10** (UART grows 8w → 17w/18w; zero protocol families lost) |
| **`no_timeout_jump`** (`on_timeout=label` ablated) | 2,920 | 344 (−9) | 41,166.6192 | −7.94% | 90,655.1184 | −3.77% | 5/10 (loses I²C, PS/2, Manchester RX, SPI target, Event programs) |
| **`no_phase`** (`DRIVE`+`SAMPLE` ablated) | 2,763 | 351 (−2) | 40,716.1944 | −8.95% | 90,204.6936 | −4.25% | 8/10 (loses SPI 4-mode held envelope & IEEE 1149.1 JTAG TAP) |
| **`no_loop`** (hardware `LOOP` ablated) | 2,844 | 337 (−16) | 40,007.2932 | −10.53% | 89,495.7924 | −5.00% | 4/10 (I²C, JTAG, 1-Wire overflow 128w; loses SPI target poll loops) |
| **`minimal_complete_7op`** (`od128-min`: 7 ops) | **2,659** | **337 (−16)** | **38,693.0628** | **−13.47%** | **88,181.5620** | **−6.40%** | **10/10** (all 10 families fit ≤ 128w via `DRIVE`+`SAMPLE`; verified in RTL!) |
| **`gpio_only_5op_floor`** (no serial shifter) | 2,055 | 298 (−55) | 31,487.4000 | −29.59% | 80,975.8992 | −14.04% | 2/10 literal-only (waveforms/event programs/literal SPI; no dynamic TX/RX) |

Full machine-readable measurements: [`pareto_report.json`](pareto_report.json).

## Key research findings (direct answer to `H3`)

1. **`H3` is concretely falsified at the 7-instruction boundary (`minimal_complete_7op` / `od128-min`):** Removing **both** `SHIFT_BURST` and `SHIFT_STEP` — leaving 7 instructions (`SET`, `WAIT`, `WAIT_PIN`, `LOOP`, `DRIVE`, `SAMPLE`, `HALT`) — cuts mapped standard-cell logic by **−6,024.75 µm² (−13.47%)**, total chip-plus-SRAM area by **−6.40%**, and sequential flip-flops by **−16 FFs** (`353 → 337`), while preserving **all 10/10 protocol families** within 128 words. Verified functionally in Icarus Verilog ([`functional_report.json`](functional_report.json)): legacy `SHIFT_BURST`/`SHIFT_STEP` encodings `FAULT` as designed, while `DRIVE`+`SAMPLE` rewrites pass independent wire oracles for UART TX (**16 words** — 1 word smaller than E0049's `SHIFT_STEP` UART TX because `SAMPLE delay=PERIOD-2` absorbs the per-bit `WAIT`!), PS/2 RX (**25 words**), Manchester CDR RX (**73 words**, including +19% fast `H = 21`), and I²C write+read (**97 words**, replacing the single `SHIFT_STEP` in `i2c_write_read.asm`).
2. **All 4 serial-shifter instructions combined cost only 14.04% of total chip area:** Stripping the entire shifter down to the 5-op timed-GPIO floor (`gpio_only_5op_floor`) leaves `80,975.90 µm²` (`85.96%` of total area: SRAM macro + 16-bank loader + synchronizer + GPIO core). The entire dynamic-payload shifter costs `13,230.42 µm²` (55 FFs), and `od128-min` nearly halves that logic overhead to `7,205.66 µm²`.
3. **Breaking the formally proved Abort-Coupling Obstruction costs 0 extra flip-flops and −368.74 µm² (`council_non_abort_waitpin`):** Using the currently forbidden encoding `WAIT_PIN[25:24] == 2'b11` (reusing the existing `wait_timeout_skip` register as a `preserve_shift` flag on `abort_to`) is **100% binary-compatible** with every existing `0x22` binary, simplifies decode logic by `−368.74 µm²` (`+0` FFs), and enables an **88-word full-duplex dynamic-`TX0` / dynamic-`RX` externally-clocked SPI Mode-0 target** (replacing E0056's 126-word two-literal target). Verified functionally in Icarus Verilog ([`functional_report.json`](functional_report.json)): passes 4 full-duplex byte pairs (`0xA5/0x3C`, `0x3C/0xA5`, `0x00/0xFF`, `0x96/0x69`), releases MISO in **100 ns (5 clocks)** on mid-frame `CS` abort with `SCK` held HIGH followed by an immediate fresh full-duplex reselection (`0xC3/0x5E`), and halts with released MISO + `STALL` marker on a selected clock stall.

## Why `v0.1.0` stays frozen

Despite these two genuine post-`v0.1.0` architectural findings, `v0.1.0` remains frozen under D49/D69: these are nominal cell-mapping synthesis measurements (not placed/routed GDS or STA closure), they break or extend published `0x22` bytecode (`minimal_complete_7op`), and `v0.1.0` already fits in ~9.17% of the fixed 8×4 tile with twice-reproduced GDS and 10/10 prechecks. Both findings belong directly in the competition write-up and any post-competition `v0.2` revision.

## Reproducing locally

```powershell
# 1. Prepare 10 isolated variants + map all 10 on pinned IHP 130 nm SG13CMOS5L PDK
python experiments/isa_pareto/run_pareto.py prepare build/isa-pareto-replay/variants
# (then run map inside ghcr.io/librelane/librelane@sha256:b4f7c1e0... with volume protocol-emulator-g1-pdk-89d42ee6)

# 2. Functional Icarus Verilog verification of od128-min and council_non_abort_waitpin
docker run --rm --pull=never --network=none --init --env HOME=/tmp `
  --mount "type=bind,source=$PWD,target=/workspace" --workdir /workspace `
  protocol-emulator-asic-workbench:2026-07-29 `
  python3 experiments/isa_pareto/verify_pareto_variants.py `
    --variants-dir build/isa-pareto-replay/variants --out build/pareto-func-replay
```
