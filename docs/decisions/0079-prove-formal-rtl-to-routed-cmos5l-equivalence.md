# D79 — Prove Formal RTL-to-Placed-and-Routed CMOS5L Equivalence (`E0077`)

- **Status:** Accepted (closes the `Yosys.EQY` gap skipped in `E0047`; production lock `v0.1.0` unchanged)
- **Date:** 2026-12-06
- **Evidence:** [E0077-formal-rtl-to-routed-eqy](../../evidence/E0077-formal-rtl-to-routed-eqy/README.md) (`result.json`, `PASS_E0077_FORMAL_EQY`)

## Context

In `E0047`'s LibreLane signoff flow, `Yosys.EQY` was skipped because upstream LibreLane only runs its formal PDK preprocessor for `sky130A`, not `ihp-sg13cmos5l`. Netgen LVS proved `Layout == Routed Netlist`, while cocotb verified finite public-pin trajectories, leaving an unproved formal equivalence gap between RTL (`src/*.v`) and the placed-and-routed CMOS5L gate-level netlist (after Yosys/ABC mapping, CTS clock-tree insertion, custom SRAM input buffers, and OpenROAD resizer/hold buffers).

## Decision

Generate a clean synthesizable formal Verilog model of all `50` SG13CMOS5L standard cells directly from the pinned PDK Liberty (`.lib`) (`experiments/formal_eqy/gen_formal_stdcells.py`), evert all `RM_IHPSG13_1P_256x32_c2_bm_bist` SRAM boundary pins (`A_CLK`, `A_MEN`, `A_WEN`, `A_REN`, `A_ADDR[7:0]`, `A_DIN[31:0]`, `A_BM[31:0]`, `A_DOUT[31:0]`, BIST ties) identically on `gold` and `gate` via Yosys `expose -evert`, pair all live flip-flops 1-to-1, and prove equivalence via `Yosys equiv_make + equiv_induct -seq 1 + equiv_simple + equiv_status -assert` across all three routed designs plus a single-gate mutant negative control (`experiments/formal_eqy/run_eqy.py`):

| Design | Routed Netlist SHA-256 | `$equiv` Proven | Unproven | Runtime | Result |
|---|---|---:|---:|---:|---|
| `v0.1.0-submitted` (`4,680` cells) | `2a0304ae09c9...` | `532` | `0` | `22.54 s` | **`PROVEN_EQUIVALENT`** |
| `minimal_complete_7op` (`4,385` cells) | `4d5aabc5eec9...` | `516` | `0` | `21.56 s` | **`PROVEN_EQUIVALENT`** |
| `council_non_abort_waitpin` (`4,974` cells) | `ff70095b7e36...` | `532` | `0` | `25.71 s` | **`PROVEN_EQUIVALENT`** |
| `v0.1.0_single_gate_mutant` (`_3780_` `inv_1→buf_1`) | `ba9de0dc07c5...` | `144` | `388` | `51.37 s` | **`MUTANT_CAUGHT_UNPROVEN`** |

## Claim Boundary

Proves cycle-accurate Boolean and sequential state-machine equivalence of all standard-cell logic, CTS/resizer/hold buffers, public I/O pins (`uo_out`, `uio_out`, `uio_oe`), and all SRAM control/address/write-data/bitmask/BIST boundary pins across all reachable and unreachable states (treating the `RM_IHPSG13_1P_256x32` macro identically as a blackbox on both sides). Analog/RC timing and physical transistor extraction are audited separately in `E0074` and `E0078`.
