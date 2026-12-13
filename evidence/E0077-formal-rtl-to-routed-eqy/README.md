# E0077 — Formal RTL-to-Placed-and-Routed CMOS5L Gate-Level Equivalence Proof (`Yosys equiv_induct`)

## Why this closes a real lower-level gap

In E0047's LibreLane signoff flow, `Yosys.EQY` was skipped because upstream LibreLane only ships a formal PDK preprocessor for `sky130A` (not `ihp-sg13cmos5l`). Netgen LVS proved `Layout == Routed Netlist` and cocotb tested finite public-pin trajectories, leaving an unproved formal gap between `src/*.v` RTL and the 4,680-cell placed-and-routed CMOS5L gate-level netlist (after Yosys/ABC mapping, CTS clock-tree insertion, 9 custom `sram_input_buffer_*` buffers, and 346 OpenROAD resizer/hold buffers).

E0077 generates a clean Liberty-derived formal Verilog model of all `50` SG13CMOS5L standard cells used across the routed designs, everts all `RM_IHPSG13_1P_256x32` SRAM boundary pins (`A_CLK`, `A_MEN`, `A_WEN`, `A_REN`, `A_ADDR[7:0]`, `A_DIN[31:0]`, `A_BM[31:0]`, `A_DOUT[31:0]`, BIST ties) identically on `gold` and `gate` via `expose -evert`, and runs `equiv_make`, then prepares the comparison points and runs `equiv_induct -seq 1` followed by `equiv_simple` and `equiv_status -assert`, as recorded in the [proof runner](../../experiments/formal_eqy/run_eqy.py).

## Formal Equivalence Results

| Design | Routed Netlist SHA-256 | `$equiv` Cells Proven | Unproven | Runtime | Result |
|---|---|---:|---:|---:|---|
| `v0.1.0-submitted` | `2a0304aebbb2...` | `532` | `0` | `22.54 s` | **`PROVEN_EQUIVALENT`** |
| `minimal_complete_7op` | `4d5aabc5eec9...` | `516` | `0` | `21.56 s` | **`PROVEN_EQUIVALENT`** |
| `council_non_abort_waitpin` | `ff70095b7e36...` | `532` | `0` | `25.71 s` | **`PROVEN_EQUIVALENT`** |
| `v0.1.0_single_gate_mutant` | `ba9de0dc07c5...` | `144` | `388` | `51.37 s` | **`MUTANT_CAUGHT_UNPROVEN`** |

- **Negative-control mutation verified:** `Replaced single gate _3780_ (sg13cmos5l_inv_1 -> sg13cmos5l_buf_1) on _3205_ -> \store.program_write` was immediately caught (`388` unproven `$equiv` cell(s)), proving the equivalence miter is non-vacuous.
- **Scope & boundary:** Proves Boolean and sequential state-machine equivalence of all standard-cell logic, CTS/resizer buffers, and SRAM control/address/data ports across all reachable and unreachable states (`SRAM macro treated as identical blackbox on gold and gate`). Does not model analog timing or transistor physics (see E0074 & E0078).
