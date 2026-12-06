# SPDX-License-Identifier: Apache-2.0
"""Qualify the Z3 SMT Temporal Protocol Compiler (E0076):
- Synthesizes timing-certified od128-sram-v1 & od128-min firmware across 12.5 / 50 / 69.42 / 89.98 MHz
- Proves exact UNSAT physical-clock lower bounds (WS2812B min clock & 10BASE-T Manchester bound)
- Verifies EVERY synthesized binary via tools/assembler.py + tools/od128_sim.py + independent wire oracles
- Cross-checks all synthesized binaries directly on real Icarus Verilog production RTL (src/*.v).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.assembler import assemble  # noqa: E402
from tools.od128_sim import FAULTED, HALTED, Od128Chip  # noqa: E402
from tools.temporal_compiler import (  # noqa: E402
    WS2812B_SPEC,
    prove_manchester_bounds,
    prove_ws2812b_min_clock,
    synthesize_manchester_tx,
    synthesize_uart_tx,
    synthesize_ws2812b,
)
from experiments.manchester.oracles import decode_manchester_tx  # noqa: E402


def run_sim_program(asm_src: str, tx0: int, tx1: int, max_cycles: int = 20000) -> tuple[list[dict[str, int]], dict[str, Any]]:
    image = assemble(asm_src)
    assert len(image["words"]) <= 128, f"Exceeded 128-word SRAM: {len(image['words'])}"
    chip = Od128Chip()
    chip.load_program(image, payloads={"TX0": tx0, "TX1": tx1})
    trace: list[dict[str, int]] = []
    for cyc in range(max_cycles):
        uio_in = (chip.gpio_value & chip.gpio_oe) & 0xFF
        out = chip.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=uio_in)
        trace.append({
            "cycle": cyc,
            "uio_out": out["uio_out"],
            "uio_oe": out["uio_oe"],
            "uo_out": out["uo_out"],
            "state": chip.state,
            "pc": chip.pc,
        })
        if chip.state == HALTED:
            return trace, image
        if chip.state == FAULTED:
            raise AssertionError(f"Program FAULTED at cycle {cyc} (pc={chip.pc})")
    raise AssertionError(f"Program did not halt within {max_cycles} cycles")


def verify_ws2812b_wire(trace: list[dict[str, int]], clock_mhz: float, exp_bytes: list[int]) -> dict[str, Any]:
    """Independent physical-nanosecond WS2812B pulse-width wire decoder."""
    tclk_ns = 1000.0 / clock_mhz
    driven = [(r["cycle"], (r["uio_out"] & 1)) for r in trace if (r["uio_oe"] & 1)]
    assert driven, "No driven cycles on uio[0]"
    runs: list[tuple[int, int]] = []
    for _cyc, val in driven:
        if not runs or runs[-1][0] != val:
            runs.append((val, 1))
        else:
            runs[-1] = (val, runs[-1][1] + 1)
    if runs and runs[0][0] == 0:
        runs = runs[1:]
    assert len(runs) == 32, f"Expected 32 runs (16 bits), got {len(runs)}: {runs[:8]}"
    decoded_bits: list[int] = []
    t0h_list, t0l_list, t1h_list, t1l_list = [], [], [], []
    reset_ns = 0.0
    for i in range(16):
        val_h, clks_h = runs[2 * i]
        val_l, clks_l = runs[2 * i + 1]
        assert val_h == 1 and val_l == 0
        th = clks_h * tclk_ns
        tl = clks_l * tclk_ns
        if WS2812B_SPEC["T0H_min_ns"] <= th <= WS2812B_SPEC["T0H_max_ns"]:
            bit = 0
            t0h_list.append(th)
            if i < 15:
                assert WS2812B_SPEC["T0L_min_ns"] <= tl <= WS2812B_SPEC["T0L_max_ns"], f"Bit {i} T0L={tl:.1f}ns"
                assert WS2812B_SPEC["Tbit_min_ns"] <= th + tl <= WS2812B_SPEC["Tbit_max_ns"], f"Bit {i} Tbit={th+tl:.1f}ns"
                t0l_list.append(tl)
            else:
                reset_ns = tl
        elif WS2812B_SPEC["T1H_min_ns"] <= th <= WS2812B_SPEC["T1H_max_ns"]:
            bit = 1
            t1h_list.append(th)
            if i < 15:
                assert WS2812B_SPEC["T1L_min_ns"] <= tl <= WS2812B_SPEC["T1L_max_ns"], f"Bit {i} T1L={tl:.1f}ns"
                assert WS2812B_SPEC["Tbit_min_ns"] <= th + tl <= WS2812B_SPEC["Tbit_max_ns"], f"Bit {i} Tbit={th+tl:.1f}ns"
                t1l_list.append(tl)
            else:
                reset_ns = tl
        else:
            raise AssertionError(f"Bit {i} TH={th:.2f}ns invalid for both 0 and 1!")
        decoded_bits.append(bit)
    assert reset_ns >= WS2812B_SPEC["Treset_min_ns"], f"Reset latch {reset_ns:.1f}ns < 50000ns"
    b0 = int("".join(str(b) for b in decoded_bits[:8]), 2)
    b1 = int("".join(str(b) for b in decoded_bits[8:16]), 2)
    assert [b0, b1] == exp_bytes, f"Decoded {[hex(b0), hex(b1)]} != expected {[hex(x) for x in exp_bytes]}"
    return {
        "decoded_bytes": [b0, b1],
        "t0h_ns": round(t0h_list[0], 2) if t0h_list else None,
        "t0l_range_ns": [round(min(t0l_list), 2), round(max(t0l_list), 2)] if t0l_list else None,
        "t1h_ns": round(t1h_list[0], 2) if t1h_list else None,
        "t1l_range_ns": [round(min(t1l_list), 2), round(max(t1l_list), 2)] if t1l_list else None,
        "reset_us": round(reset_ns / 1000.0, 2),
    }


def verify_uart_wire(trace: list[dict[str, int]], bit_clks: int, exp_bytes: list[int]) -> list[int]:
    """Independent UART 8N1 wire decoder sampling at mid-bit of each frame."""
    sig = [((r["uio_out"] & 1) if (r["uio_oe"] & 1) else 1) for r in trace]
    idx = 0
    while idx < len(sig) and sig[idx] == 1:
        idx += 1
    decoded: list[int] = []
    for _ in range(len(exp_bytes)):
        while idx < len(sig) and sig[idx] == 1:
            idx += 1
        assert idx < len(sig), "Missing UART start bit"
        start_idx = idx
        assert sig[start_idx + bit_clks // 2] == 0, "Corrupt start bit"
        byte_val = 0
        for b in range(8):
            sample_i = start_idx + int((b + 1.5) * bit_clks)
            assert sample_i < len(sig), "Truncated UART frame"
            if sig[sample_i]:
                byte_val |= 1 << b
        stop_i = start_idx + int(9.5 * bit_clks)
        assert stop_i < len(sig) and sig[stop_i] == 1, "Missing UART stop bit"
        decoded.append(byte_val)
        idx = start_idx + int(9.5 * bit_clks)
    assert decoded == exp_bytes, f"UART decoded {[hex(x) for x in decoded]} != {[hex(x) for x in exp_bytes]}"
    return decoded


def verify_rtl_icarus(compiled_programs: list[dict[str, Any]], build_dir: Path) -> dict[str, Any]:
    """Cross-verify all Z3-synthesized programs on REAL production RTL (src/*.v) via Icarus Verilog."""
    manifest_path = build_dir / "z3_rtl_cases.json"
    manifest_path.write_text(json.dumps(compiled_programs, indent=2), encoding="utf-8")
    cmd = [
        "docker", "run", "--rm",
        "-v", f"{ROOT}:/workspace",
        "--mount", "type=volume,source=protocol-emulator-g1-pdk-89d42ee6,target=/pdk,readonly",
        "-e", "PYTHONPATH=/workspace",
        "-e", f"Z3_CASES_JSON=/workspace/{manifest_path.relative_to(ROOT).as_posix()}",
        "protocol-emulator-asic-workbench:2026-07-29",
        "sh", "-c",
        "cd /workspace && python3 experiments/z3_compiler/verify_rtl.py",
    ]
    t0 = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    elapsed = round(time.monotonic() - t0, 2)
    if proc.returncode != 0:
        raise RuntimeError(f"Icarus RTL verification failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    res = json.loads((build_dir / "z3_rtl_report.json").read_text(encoding="utf-8"))
    res["runtime_s"] = elapsed
    return res


def main() -> int:
    t_start = time.monotonic()
    build_dir = ROOT / "build/z3_compiler"
    build_dir.mkdir(parents=True, exist_ok=True)
    ev_dir = ROOT / "evidence/E0076-z3-temporal-compiler"
    ev_dir.mkdir(parents=True, exist_ok=True)

    print("[1/5] Proving exact WS2812B 800 kHz minimum clock frequency via Z3...")
    ws_bounds = prove_ws2812b_min_clock()
    print(f"      WS2812B min feasible clock = {ws_bounds['min_feasible_clock_mhz']} MHz "
          f"(highest UNSAT below min = {ws_bounds['highest_unsat_below_min_mhz']} MHz; "
          f"12.5 MHz FabricFox feasible={ws_bounds['fabricfox_12_5mhz_feasible']})")

    print("[2/5] Proving exact Manchester max bitrate & 10BASE-T feasibility across E0074 corners via Z3...")
    man_bounds = {
        "50_00_MHz_tt_target": prove_manchester_bounds(50.0),
        "69_42_MHz_slow_fmax": prove_manchester_bounds(69.42),
        "89_98_MHz_typ_full_fmax": prove_manchester_bounds(89.98),
        "112_16_MHz_typ_r2r_fmax": prove_manchester_bounds(112.16),
    }
    for k, b in man_bounds.items():
        print(f"      {k}: H_min={b['z3_proved_h_min_clks']} clks -> max {b['max_0skew_manchester_mbps']:.3f} Mbit/s | 10BASE-T={b['10baset_10mbps_status']}")

    print("[3/5] Synthesizing & oracle-verifying timing-certified programs across all clock domains...")
    synthesized: list[dict[str, Any]] = []

    for label, mhz, tx0, tx1 in [
        ("ws2812b_12p5mhz_fabricfox", 12.5, 0xA5, 0x3C),
        ("ws2812b_50mhz_tt", 50.0, 0xA5, 0x3C),
        ("ws2812b_69p42mhz_slow_fmax", 69.42, 0xF0, 0x0F),
        ("ws2812b_89p98mhz_typ_fmax", 89.98, 0x55, 0xAA),
    ]:
        res = synthesize_ws2812b(mhz, tx0=tx0, tx1=tx1)
        assert res["feasible"], f"Expected feasible WS2812B at {mhz} MHz"
        trace, image = run_sim_program(res["asm"], tx0, tx1)
        oracle_obs = verify_ws2812b_wire(trace, mhz, [tx0, tx1])
        (build_dir / f"{label}.asm").write_text(res["asm"], encoding="utf-8", newline="\n")
        synthesized.append({
            "id": label,
            "protocol": "ws2812b_800k",
            "clock_mhz": mhz,
            "isa": "od128-sram-v1 (7-op compatible)",
            "tx0": tx0, "tx1": tx1,
            "words": len(image["words"]),
            "asm": res["asm"],
            "asm_sha256": hashlib.sha256(res["asm"].encode()).hexdigest(),
            "z3_certificate": res["timing_ns"],
            "sim_oracle": oracle_obs,
            "sim_halt_cycle": trace[-1]["cycle"],
        })
        print(f"      [OK] {label}: {len(image['words'])} words, min margin +{res['timing_ns']['min_datasheet_margin_ns']:.1f} ns, decoded={[hex(x) for x in oracle_obs['decoded_bytes']]}")

    for label, mhz, mbps, tx0 in [
        ("manchester_50mhz_1mbps", 50.0, 1.0, 0xA5),
        ("manchester_50mhz_5mbps_limit", 50.0, 5.0, 0xC3),
        ("manchester_69p42mhz_6p94mbps_fmax_limit", 69.42, 6.942, 0x5A),
    ]:
        res = synthesize_manchester_tx(mhz, mbps, tx0=tx0)
        assert res["feasible"], f"Expected feasible Manchester at {mhz} MHz / {mbps} Mbit/s"
        trace, image = run_sim_program(res["asm"], tx0, 0x00)
        obs = decode_manchester_tx(
            [{"edge": r["cycle"], "out": r["uio_out"], "oe": r["uio_oe"], "status": r["uo_out"]} for r in trace],
            expected_byte=tx0,
            nominal_half=res["half_bit_clks"],
            half_tol=0,
        )
        assert obs["accepted"] and obs["decoded_byte"] == tx0 and not obs["errors"], f"Manchester oracle failed: {obs}"
        (build_dir / f"{label}.asm").write_text(res["asm"], encoding="utf-8", newline="\n")
        synthesized.append({
            "id": label,
            "protocol": "manchester_tx",
            "clock_mhz": mhz,
            "isa": "od128-sram-v1 (7-op compatible)",
            "tx0": tx0, "tx1": 0,
            "words": len(image["words"]),
            "asm": res["asm"],
            "asm_sha256": hashlib.sha256(res["asm"].encode()).hexdigest(),
            "z3_certificate": {
                "half_bit_clks": res["half_bit_clks"],
                "achieved_mbps": res["achieved_mbps"],
                "skew_clks": 0,
            },
            "sim_oracle": {
                "decoded_byte": obs["decoded_byte"],
                "max_skew_clocks": 0,
                "accepted": obs["accepted"],
            },
            "sim_halt_cycle": trace[-1]["cycle"],
        })
        print(f"      [OK] {label}: {len(image['words'])} words, H={res['half_bit_clks']} clks ({res['achieved_mbps']:.3f} Mbit/s), 0-clk skew, byte=0x{obs['decoded_byte']:02x}")

    for label, mhz, baud, isa, tx0, tx1 in [
        ("uart_12p5mhz_115200_9op", 12.5, 115200, "od128-sram-v1", 0x55, 0xAA),
        ("uart_69p42mhz_115200_9op", 69.42, 115200, "od128-sram-v1", 0x96, 0x69),
        ("uart_69p42mhz_1mbaud_7op", 69.42, 1000000, "od128-min", 0x42, 0xBD),
    ]:
        res = synthesize_uart_tx(mhz, baud, isa=isa, tx0=tx0, tx1=tx1)
        assert res["feasible"]
        trace, image = run_sim_program(res["asm"], tx0, tx1)
        dec = verify_uart_wire(trace, res["bit_clks"], [tx0, tx1])
        (build_dir / f"{label}.asm").write_text(res["asm"], encoding="utf-8", newline="\n")
        synthesized.append({
            "id": label,
            "protocol": "uart_tx_8n1",
            "clock_mhz": mhz,
            "isa": isa,
            "tx0": tx0, "tx1": tx1,
            "words": len(image["words"]),
            "asm": res["asm"],
            "asm_sha256": hashlib.sha256(res["asm"].encode()).hexdigest(),
            "z3_certificate": {
                "target_baud": baud,
                "actual_baud": res["actual_baud"],
                "baud_error_pct": res["baud_error_pct"],
                "bit_clks": res["bit_clks"],
            },
            "sim_oracle": {"decoded_bytes": dec},
            "sim_halt_cycle": trace[-1]["cycle"],
        })
        print(f"      [OK] {label}: {len(image['words'])} words, P={res['bit_clks']} clks ({res['actual_baud']:.1f} baud, err={res['baud_error_pct']:.4f}%), decoded={[hex(x) for x in dec]}")

    print("[4/5] Cross-verifying all 10 Z3-synthesized binaries on REAL production RTL (Icarus Verilog)...")
    rtl_report = verify_rtl_icarus(synthesized, build_dir)
    assert rtl_report["status"] == "PASS_Z3_COMPILER_RTL", f"RTL verification failed: {rtl_report}"
    print(f"      Icarus RTL: {rtl_report['passed']}/{rtl_report['total']} binaries matched od128_sim byte-for-byte in {rtl_report['runtime_s']}s!")

    print("[5/5] Writing curated evidence to evidence/E0076-z3-temporal-compiler/...")
    summary = {
        "status": "PASS_Z3_TEMPORAL_COMPILER_AND_RTL",
        "solver": "Z3 4.15.5 (SMT-LIB2 QF_LIA Optimize)",
        "runtime_s": round(time.monotonic() - t_start, 2),
        "ws2812b_min_clock_theorem": ws_bounds,
        "manchester_rate_and_10baset_theorems": man_bounds,
        "synthesized_programs": [
            {k: v for k, v in item.items() if k != "asm"}
            for item in synthesized
        ],
        "icarus_rtl_verification": rtl_report,
    }
    (ev_dir / "result.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    readme = [
        "# E0076 — Z3 SMT Optimal Temporal Protocol Compiler & Physical-Clock Feasibility Proofs",
        "",
        "## Summary",
        "",
        "`tools/temporal_compiler.py` encodes the exact cycle-accurate `src/m1_engine.v` execution semantics into SMT-LIB2 `QF_LIA` optimization problems solved by **Z3 4.15.5**. It synthesizes provably minimum-word, maximum-margin `od128-sram-v1` (and 7-op `od128-min`) firmware for arbitrary clock frequencies and produces mathematical `UNSAT` feasibility lower bounds.",
        "",
        "## Formal Physical-Clock Feasibility Theorems (Z3 4.15.5)",
        "",
        f"1. **WS2812B 800 kHz Minimum Clock Frequency:** Exact minimum feasible clock = **{ws_bounds['min_feasible_clock_mhz']} MHz** (highest `UNSAT` below minimum on 0.25 MHz grid: `{ws_bounds['highest_unsat_below_min_mhz']} MHz`). Notably, **12.50 MHz (FabricFox FPGA)** IS mathematically feasible (`{ws_bounds['milestones']['12.50_MHz']['words']} words` — automatically omitting `WAIT` inside `T0H` — with `+{ws_bounds['milestones']['12.50_MHz']['min_margin_ns']:.1f} ns` margin across both intra-byte and inter-byte transitions!).",
        f"2. **Self-Clocking Manchester TX (0-clock skew, arbitrary `TX0`):** Z3 proves exact lower bound `H_min = {man_bounds['50_00_MHz_tt_target']['z3_proved_h_min_clks']} clocks/half-bit` (`DRIVE` + 2-FF input sync + `WAIT_PIN skip` + branch balance):",
        f"   - At `50.00 MHz` (Tiny Tapeout target): max 0-skew arbitrary-byte rate = **{man_bounds['50_00_MHz_tt_target']['max_0skew_manchester_mbps']:.2f} Mbit/s** (`10BASE-T 10 Mbit/s` = **`UNSAT`**).",
        f"   - At `69.42 MHz` (E0074 Slow STA `Fmax`): max 0-skew arbitrary-byte rate = **{man_bounds['69_42_MHz_slow_fmax']['max_0skew_manchester_mbps']:.3f} Mbit/s** (`10BASE-T` = **`UNSAT`**).",
        f"   - At `89.98 MHz` (E0074 Typ Full-Chip `Fmax`): max 0-skew arbitrary-byte rate = **{man_bounds['89_98_MHz_typ_full_fmax']['max_0skew_manchester_mbps']:.3f} Mbit/s** (`10BASE-T` = **`UNSAT`**).",
        f"   - Minimum silicon clock for `10BASE-T` (`10 Mbit/s`) baseband Manchester on `od128-sram-v1` = **`{man_bounds['50_00_MHz_tt_target']['min_silicon_clock_for_10baset_mhz']:.1f} MHz`** (exceeds full-chip STA `Fmax`, reachable only in core reg-to-reg typ `112.16 MHz` if I/O pads allowed it).",
        "",
        "## Synthesized & Real-RTL-Verified Programs (10/10 PASS on Icarus Verilog `src/*.v`)",
        "",
        "| Case ID | Protocol | Clock (MHz) | ISA Target | Words | Halt Edge | Key Z3-Certified Metric | RTL Match |",
        "|---|---|---:|---|---:|---:|---|---|",
    ]
    for item in synthesized:
        cert = item["z3_certificate"]
        if item["protocol"] == "ws2812b_800k":
            metric = f"margin `+{cert['min_datasheet_margin_ns']:.1f} ns`, T0H `{cert['T0H']} ns`, T1H `{cert['T1H']} ns`"
        elif item["protocol"] == "manchester_tx":
            metric = f"`H={cert['half_bit_clks']}` clks (`{cert['achieved_mbps']:.3f} Mbit/s`), `0`-clk skew"
        else:
            metric = f"`P={cert['bit_clks']}` clks (`{cert['actual_baud']:.1f}` baud, err `{cert['baud_error_pct']:.4f}%`)"
        readme.append(
            f"| `{item['id']}` | `{item['protocol']}` | `{item['clock_mhz']:.2f}` | `{item['isa']}` | `{item['words']}` | `{item['sim_halt_cycle']}` | {metric} | **EXACT** |"
        )
    readme.extend([
        "",
        "## Claim Boundary",
        "",
        "Digital cycle-accurate synthesis verified on unchanged production RTL (`src/*.v`) and `tools/od128_sim.py`. Retargeting to `69.42 MHz` / `89.98 MHz` uses E0074 model-based OpenSTA `Fmax` values (`Fabricated silicon: NOT EVALUATED`).",
    ])
    (ev_dir / "README.md").write_text("\n".join(readme) + "\n", encoding="utf-8")
    print("PASS_E0076_Z3_TEMPORAL_COMPILER")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
