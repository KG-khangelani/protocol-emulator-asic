# D75 — Qualify full-ISA `od128-sram-v1` host simulator (`tools/od128_sim.py`) and SymbiYosys Z3 control-flow proofs (`E0073`)

Date: **2026-12-06**

## Context

`tools/m1_contract_model.py` covered only the legacy 16-word M1 subset, requiring Docker for fast host simulation of real `od128-sram-v1` programs. Additionally, the three ISA control-flow theorems enabling E0071's zero-skew Manchester TX/CDR RX and explaining E0056's literal SPI target constraint needed machine-checked unbounded formal proofs on production `src/m1_engine.v`.

## Decision

1. **Adopt [`tools/od128_sim.py`](../../tools/od128_sim.py)** as a zero-dependency stdlib-only full-chip simulator and VCD waveform exporter for `od128-sram-v1` (interface `0x22`), verified in [E0073](../../evidence/E0073-full-isa-sim-and-formal/README.md) with **0 mismatches across 30,053 edges** on both Icarus RTL and Verilator RTL (identical digests) plus **0 mismatches across 9,087 edges** on the submitted `v0.1.0` CMOS5L gate-level netlist (`2a0304ae...`).
2. **Retain the SymbiYosys + Z3 unbounded k-induction proofs (`T1`, `T2`, `T3a`, `T3b`), 5 reachability covers, and caught mutant in [`experiments/full_isa_sim/`](../../experiments/full_isa_sim/)** as formal certification of non-destructive mid-shift branching (`WAIT_PIN skip` + `LOOP count=0`) and the Abort-Coupling Obstruction on unchanged `src/m1_engine.v`.
