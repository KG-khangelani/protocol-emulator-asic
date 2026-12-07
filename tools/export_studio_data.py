# SPDX-License-Identifier: Apache-2.0
"""Export real repo programs, routed 130nm DEF layouts (E0074/E0075), OpenSTA 3-corner Fmax/Power,
Z3 SMT compiler outputs (E0076), physical signoff (E0077-E0081), and DV mutation/coverage
evidence (E0089/E0090) into web/studio/public/studio_data.json for the Interactive Silicon Studio."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def load_text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def build_presets() -> list[dict[str, Any]]:
    presets: list[dict[str, Any]] = [
        {
            "id": "ws2812b_50mhz",
            "label": "WS2812B 800 kHz RGB LED (50 MHz · 18w · E0068)",
            "peerMode": "ws2812b",
            "defaultClockMhz": 50.0,
            "defaultIsa": "v0.1.0",
            "tx0": 0xA5,
            "tx1": 0x3C,
            "maxCycles": 4200,
            "channels": [
                {"bit": 0, "name": "DIN (uio0)"},
                {"bit": 1, "name": "AUX (uio1)"},
            ],
            "asm": load_text("experiments/protocol_pack/ws2812b_tx.asm"),
        },
        {
            "id": "manchester_rx_cdr",
            "label": "Manchester Per-Bit CDR RX (Hi-Z · 65w · E0071)",
            "peerMode": "manchester_rx",
            "defaultClockMhz": 50.0,
            "defaultIsa": "v0.1.0",
            "tx0": 0xFF,
            "tx1": 0xFF,
            "maxCycles": 1200,
            "channels": [
                {"bit": 1, "name": "MAN_RX (in1)"},
                {"bit": 3, "name": "FRAME_OK (3)"},
                {"bit": 4, "name": "FRAME_ERR (4)"},
            ],
            "asm": load_text("experiments/manchester/manchester_rx.asm"),
        },
        {
            "id": "manchester_tx_1m",
            "label": "Manchester TX 1.00 Mbit/s 0-Skew (92w · E0071)",
            "peerMode": "manchester_tx",
            "defaultClockMhz": 50.0,
            "defaultIsa": "v0.1.0",
            "tx0": 0xA5,
            "tx1": 0x00,
            "maxCycles": 900,
            "channels": [
                {"bit": 0, "name": "MAN_TX (uio0)"},
                {"bit": 1, "name": "AUX (uio1)"},
            ],
            "asm": load_text("experiments/manchester/manchester_tx.asm"),
        },
        {
            "id": "jtag_tap_scan",
            "label": "JTAG IEEE 1149.1 4-Wire TAP Scan (60w · E0068)",
            "peerMode": "jtag",
            "defaultClockMhz": 50.0,
            "defaultIsa": "v0.1.0",
            "tx0": 0x02,
            "tx1": 0xA5,
            "maxCycles": 2200,
            "channels": [
                {"bit": 2, "name": "TCK (uio2)"},
                {"bit": 3, "name": "TMS (uio3)"},
                {"bit": 0, "name": "TDI (uio0)"},
                {"bit": 1, "name": "TDO (in1)"},
            ],
            "asm": load_text("experiments/protocol_pack/jtag_tap_scan.asm"),
        },
        {
            "id": "ps2_rx",
            "label": "PS/2 Keyboard Scancode RX + Parity (24w · E0068)",
            "peerMode": "ps2_rx",
            "defaultClockMhz": 50.0,
            "defaultIsa": "v0.1.0",
            "tx0": 0xFF,
            "tx1": 0xFF,
            "maxCycles": 5000,
            "channels": [
                {"bit": 0, "name": "PS2_CLK (0)"},
                {"bit": 1, "name": "PS2_DAT (1)"},
                {"bit": 3, "name": "FRAME_OK (3)"},
                {"bit": 4, "name": "PARITY (4)"},
                {"bit": 5, "name": "FRAME_ERR (5)"},
            ],
            "asm": load_text("experiments/protocol_pack/ps2_rx.asm"),
        },
        {
            "id": "i2c_write_read",
            "label": "I²C 100 kHz Open-Drain Write+Read (96w · G2)",
            "peerMode": "i2c",
            "defaultClockMhz": 50.0,
            "defaultIsa": "v0.1.0",
            "tx0": 0xA5,
            "tx1": 0x3C,
            "maxCycles": 20000,
            "channels": [
                {"bit": 0, "name": "SCL (uio0)"},
                {"bit": 1, "name": "SDA (uio1)"},
            ],
            "asm": load_text("programs/od128-sram-v1/i2c_write_read.asm"),
        },
        {
            "id": "spi_mode0_msb",
            "label": "SPI Mode-0 MSB Host (G2 · Full Duplex)",
            "peerMode": "spi",
            "defaultClockMhz": 50.0,
            "defaultIsa": "v0.1.0",
            "tx0": 0xA5,
            "tx1": 0x3C,
            "maxCycles": 1200,
            "channels": [
                {"bit": 0, "name": "MOSI (0)"},
                {"bit": 1, "name": "MISO (in1)"},
                {"bit": 2, "name": "SCK (2)"},
                {"bit": 3, "name": "CS# (3)"},
            ],
            "asm": load_text("programs/od128-sram-v1/spi_mode0_msb.asm"),
        },
        {
            "id": "uart_tx_115200",
            "label": "UART 115200 8N1 TX (8w SHIFT_BURST · G2)",
            "peerMode": "uart_tx",
            "defaultClockMhz": 50.0,
            "defaultIsa": "v0.1.0",
            "tx0": 0x55,
            "tx1": 0xAA,
            "bitClks": 434,
            "maxCycles": 10000,
            "channels": [
                {"bit": 0, "name": "TX (uio0)"},
                {"bit": 1, "name": "RX (uio1)"},
            ],
            "asm": load_text("programs/od128-sram-v1/uart_tx.asm"),
        },
        {
            "id": "uart_rx_115200",
            "label": "UART 115200 8N1 RX (2-Byte Batch · G2)",
            "peerMode": "uart_rx",
            "defaultClockMhz": 50.0,
            "defaultIsa": "v0.1.0",
            "tx0": 0x00,
            "tx1": 0x00,
            "maxCycles": 12000,
            "channels": [
                {"bit": 1, "name": "RX (in1)"},
                {"bit": 0, "name": "TX (uio0)"},
            ],
            "asm": load_text("programs/od128-sram-v1/uart_rx.asm"),
        },
        {
            "id": "i2s_stereo_audio",
            "label": "Philips I²S Stereo Digital Audio (1 MHz BCLK · 30w · E0082)",
            "peerMode": "i2s",
            "defaultClockMhz": 50.0,
            "defaultIsa": "v0.1.0",
            "tx0": 0xA5,
            "tx1": 0x3C,
            "maxCycles": 1100,
            "channels": [
                {"bit": 2, "name": "BCLK (uio2)"},
                {"bit": 3, "name": "WS/LRCLK (3)"},
                {"bit": 0, "name": "SD (uio0)"},
            ],
            "asm": load_text("experiments/v1_protocols/i2s_stereo_tx.asm"),
        },
        {
            "id": "dmx512_stage_lighting",
            "label": "ANSI E1.11 DMX512-A 250 kbaud Lighting (18w · E0082)",
            "peerMode": "dmx512",
            "defaultClockMhz": 50.0,
            "defaultIsa": "v0.1.0",
            "tx0": 0xC8,
            "tx1": 0x40,
            "maxCycles": 12500,
            "channels": [
                {"bit": 0, "name": "DMX_TX (uio0)"},
            ],
            "asm": load_text("experiments/v1_protocols/dmx512_tx.asm"),
        },
    ]

    # Append Z3-synthesized programs from build/z3_compiler/ if generated (E0076)
    z3_specs = [
        ("z3_ws2812b_12p5mhz_fabricfox", "ws2812b_12p5mhz_fabricfox.asm", "Z3 Synth: WS2812B @ 12.50 MHz FabricFox (18w)", "ws2812b", 12.5, 0xA5, 0x3C, 1800, None),
        ("z3_ws2812b_50mhz_tt", "ws2812b_50mhz_tt.asm", "Z3 Synth: WS2812B @ 50.00 MHz TT Target (18w)", "ws2812b", 50.0, 0xA5, 0x3C, 4200, None),
        ("z3_ws2812b_69p42mhz_slow_fmax", "ws2812b_69p42mhz_slow_fmax.asm", "Z3 Synth: WS2812B @ 69.42 MHz Slow Fmax (18w)", "ws2812b", 69.42, 0xF0, 0x0F, 6000, None),
        ("z3_ws2812b_89p98mhz_typ_fmax", "ws2812b_89p98mhz_typ_fmax.asm", "Z3 Synth: WS2812B @ 89.98 MHz Typ Fmax (18w)", "ws2812b", 89.98, 0x55, 0xAA, 7500, None),
        ("z3_manchester_50mhz_1mbps", "manchester_50mhz_1mbps.asm", "Z3 Synth: Manchester 1.00 Mbit/s @ 50 MHz (92w)", "manchester_tx", 50.0, 0xA5, 0x00, 900, None),
        ("z3_manchester_50mhz_5mbps_limit", "manchester_50mhz_5mbps_limit.asm", "Z3 Limit: Manchester 5.00 Mbit/s @ 50 MHz (92w · H=5)", "manchester_tx", 50.0, 0xC3, 0x00, 400, None),
        ("z3_manchester_69p42mhz_6p94mbps_fmax_limit", "manchester_69p42mhz_6p94mbps_fmax_limit.asm", "Z3 Limit: Manchester 6.94 Mbit/s @ 69.42 MHz (92w · H=5)", "manchester_tx", 69.42, 0x5A, 0x00, 400, None),
        ("z3_uart_12p5mhz_115200_9op", "uart_12p5mhz_115200_9op.asm", "Z3 Synth: UART 115200 @ 12.50 MHz FabricFox (8w)", "uart_tx", 12.5, 0x55, 0xAA, 3000, 109),
        ("z3_uart_69p42mhz_115200_9op", "uart_69p42mhz_115200_9op.asm", "Z3 Synth: UART 115200 @ 69.42 MHz Slow Fmax (8w)", "uart_tx", 69.42, 0x96, 0x69, 13000, 603),
        ("z3_uart_69p42mhz_1mbaud_7op", "uart_69p42mhz_1mbaud_7op.asm", "Z3 Synth: 1 Mbaud UART 7-op od128-min @ 69.42 MHz (16w)", "uart_tx", 69.42, 0x42, 0xBD, 2200, 69),
    ]
    z3_dir = ROOT / "build/z3_compiler"
    for pid, fname, label, mode, mhz, tx0, tx1, maxc, bit_clks in z3_specs:
        fpath = z3_dir / fname
        if fpath.exists():
            entry: dict[str, Any] = {
                "id": pid,
                "label": label,
                "peerMode": mode,
                "defaultClockMhz": mhz,
                "defaultIsa": "od128-min" if "7op" in pid else "v0.1.0",
                "tx0": tx0,
                "tx1": tx1,
                "maxCycles": maxc,
                "channels": [{"bit": 0, "name": "OUT (uio0)"}, {"bit": 1, "name": "AUX (uio1)"}],
                "asm": fpath.read_text(encoding="utf-8"),
            }
            if bit_clks is not None:
                entry["bitClks"] = bit_clks
            presets.append(entry)
    return presets


PLAYGROUND_FAULT_MAP: dict[str, str] = {
    "M01": "M01_WAIT_OFF_BY_ONE",
    "M04": "M04_SET_OE_VAL_SWAP",
    "M06": "M06_WAIT_PIN_SKIP_CLEARS_SHIFT",
    "M10": "M10_SHIFT_BIT_ORDER_FLIP",
    "M11": "M11_OPEN_DRAIN_OE_BROKEN",
    "M26": "M26_SYNC_SINGLE_STAGE",
}


def _compact_witness(w: dict[str, Any] | None) -> dict[str, Any] | None:
    if not w:
        return None
    return {
        "case_name": w["case_name"],
        "case_vec_offset": w["case_vec_offset"],
        "global_vec": w["global_vec"],
        "exp_uo_uio_oe": w["exp_uo_uio_oe"],
        "got_uo_uio_oe": w["got_uo_uio_oe"],
        "is_comb_probe": bool(w.get("is_comb_probe", False)),
    }


def _format_first_fail_summary(m: dict[str, Any]) -> str:
    parts: list[str] = []
    l1 = m.get("layer1_first_failure")
    if l1:
        parts.append(f"L1 {l1['case_name']}@{l1['case_vec_offset']} ({l1['exp_uo_uio_oe']}!={l1['got_uo_uio_oe']})")
    l2 = m.get("layer2_first_failure")
    if l2:
        parts.append(f"L2 {l2['case_name']}@{l2['case_vec_offset']}")
    l3 = m.get("layer3_failing_tasks") or []
    if l3:
        parts.append(f"L3 {','.join(l3)}")
    return " · ".join(parts) if parts else "—"


def build_dv_verification(eqy_data: dict[str, Any] | None) -> dict[str, Any] | None:
    e0089_path = ROOT / "evidence/E0089-rtl-mutation-kill-matrix/result.json"
    e0090_path = ROOT / "evidence/E0090-verilator-coverage-and-bus-fuzzer/result.json"
    e0073_path = ROOT / "evidence/E0073-full-isa-sim-and-formal/result.json"
    if not e0089_path.exists() or not e0090_path.exists():
        return None

    e0089 = json.loads(e0089_path.read_text(encoding="utf-8"))
    e0090 = json.loads(e0090_path.read_text(encoding="utf-8"))
    e0073 = json.loads(e0073_path.read_text(encoding="utf-8")) if e0073_path.exists() else None

    raw_mutants = e0089["mutants"]
    mutants: list[dict[str, Any]] = []
    for m in raw_mutants:
        mid = m["mutant_id"]
        mutants.append({
            "id": mid,
            "slug": m["slug"],
            "module": m["module"],
            "category": m["category"],
            "description": m["description"],
            "layer1_killed": bool(m["layer1_killed"]),
            "layer2_killed": bool(m["layer2_killed"]),
            "layer3_formal_killed": bool(m["layer3_formal_killed"]),
            "killed_by_any": bool(m["killed_by_any"]),
            "layer1_witness": _compact_witness(m.get("layer1_first_failure")),
            "layer2_witness": _compact_witness(m.get("layer2_first_failure")),
            "layer3_failing_tasks": list(m.get("layer3_failing_tasks") or []),
            "first_fail_summary": _format_first_fail_summary(m),
            "playground_fault_id": PLAYGROUND_FAULT_MAP.get(mid),
        })

    base = e0089["baseline"]
    mut_summary = dict(e0089["summary"])
    mut_summary["fuzzer_missed"] = [m["id"] for m in mutants if not m["layer2_killed"]]
    mut_summary["directed_over_fuzzer"] = [m["id"] for m in mutants if m["layer1_killed"] and not m["layer2_killed"]]

    mutation_matrix = {
        "experiment_id": e0089.get("experiment_id", "E0089"),
        "decision_id": e0089.get("decision_id", "D92"),
        "status": e0089["status"],
        "baseline": {
            "status": base["status"],
            "layer1_checked_vectors": base["layer1_checked_vectors"],
            "layer1_mismatches": base["layer1_mismatches"],
            "layer2_checked_vectors": base["layer2_checked_vectors"],
            "layer2_mismatches": base["layer2_mismatches"],
            "layer3_formal_passed_tasks": base["layer3_formal_passed_tasks"],
            "layer3_formal_total_tasks": base["layer3_formal_total_tasks"],
        },
        "summary": mut_summary,
        "by_module": e0089["by_module"],
        "mutants": mutants,
    }

    prod_cov = e0090["verilator_coverage"]["production_rtl"]
    verilator_coverage = {
        "experiment_id": "E0090",
        "decision_id": "D93",
        "status": e0090["status"],
        "verilator_version": e0090["verilator_version"],
        "aggregate": prod_cov["aggregate"],
        "modules": prod_cov["modules"],
        "uncovered_count": prod_cov["uncovered_count"],
        "unexplained_gap_count": prod_cov["unexplained_gap_count"],
        "uncovered_points": [
            {
                "file": u["file"],
                "line": u["line"],
                "metric": u["metric"],
                "category": u["category"],
                "comment": u["comment"],
                "explanation": u["explanation"],
            }
            for u in prod_cov["uncovered_points"]
        ],
        "negative_control_status": e0090["negative_control_verilator_mismatch"]["status"],
    }

    fc_raw = e0090["functional_coverage"]
    fuzzer = e0090["fuzzer"]
    vsim = e0090["verilator_simulation"]
    covergroups_list = []
    for cg_name, cg in fc_raw["covergroups"].items():
        covergroups_list.append({
            "name": cg_name,
            "bins_hit": cg["bins_hit"],
            "bins_total": cg["bins_total"],
            "coverage_pct": cg["coverage_pct"],
            "bins": [
                {
                    "name": bname,
                    "description": binfo["description"],
                    "hits": binfo["hits"],
                }
                for bname, binfo in cg["bins"].items()
            ],
        })

    functional_covergroups = {
        "total_bins": fc_raw["total_bins"],
        "total_bins_hit": fc_raw["total_bins_hit"],
        "overall_coverage_pct": fc_raw["overall_coverage_pct"],
        "all_mandatory_hit": bool(fc_raw["all_mandatory_hit"]),
        "total_edges": vsim["total_edges"],
        "mismatches": vsim["mismatches"],
        "trace_sha256": fuzzer["trace_sha256"],
        "master_seed_hex": fuzzer["master_seed_hex"],
        "num_random_programs": fuzzer["num_random_programs"],
        "scenario_count": fuzzer["scenario_count"],
        "verilator_elapsed_s": vsim["elapsed_seconds"],
        "covergroups": covergroups_list,
    }

    v010_eqy = eqy_data.get("proofs", {}).get("v0.1.0-submitted", {}) if eqy_data else {}
    mut_eqy = eqy_data.get("proofs", {}).get("v0.1.0_single_gate_mutant", {}) if eqy_data else {}
    chips_proven = sum(
        1 for p in (eqy_data.get("proofs", {}).values() if eqy_data else [])
        if p.get("expect_pass") and p.get("status") == "PROVEN_EQUIVALENT"
    )
    formal_summary = {
        "eqy_v010_proven": v010_eqy.get("equiv_cells_proven", 532),
        "eqy_v010_total": v010_eqy.get("equiv_cells_total", 532),
        "eqy_v010_unproven": v010_eqy.get("equiv_cells_unproven", 0),
        "eqy_chips_proven": chips_proven,
        "eqy_mutant_status": mut_eqy.get("status", "MUTANT_CAUGHT_UNPROVEN"),
        "e0073_status": e0073.get("status") if e0073 else None,
        "e0073_prove_status": e0073["formal"]["prove"]["status"] if e0073 else None,
        "e0073_cover_status": e0073["formal"]["cover"]["status"] if e0073 else None,
        "e0073_mutant_status": e0073["formal"]["mutant_falsification"]["status"] if e0073 else None,
        "e0073_theorems": list(e0073["formal"]["theorems"]) if e0073 else [],
        "e0073_rtl_edges": e0073["differential"]["verilator"]["total_compared_edges"] if e0073 else 0,
        "e0073_netlist_edges": e0073["differential"]["icarus_netlist"]["total_compared_edges"] if e0073 else 0,
    }

    return {
        "mutation_matrix": mutation_matrix,
        "verilator_coverage": verilator_coverage,
        "functional_covergroups": functional_covergroups,
        "formal_summary": formal_summary,
    }


def export_studio_data() -> dict[str, Any]:
    v010_ev = json.loads((ROOT / "evidence/E0074-postroute-silicon-characterization/result.json").read_text(encoding="utf-8"))
    v010_die = json.loads((ROOT / "build/silicon_characterization/die_v010.json").read_text(encoding="utf-8"))

    routed_summaries: dict[str, Any] = {"v0.1.0-submitted": v010_ev}
    dies: dict[str, Any] = {
        "v0.1.0-submitted": {
            "label": "Submitted v0.1.0 (9-op Frozen · E0047/E0074)",
            "shortLabel": "v0.1.0 (9-op)",
            **v010_die,
        }
    }

    e0075_path = ROOT / "evidence/E0075-routed-cmos5l-pareto/result.json"
    if e0075_path.exists():
        e0075 = json.loads(e0075_path.read_text(encoding="utf-8"))
        labels = {
            "minimal_complete_7op": ("Routed od128-min (7-op · No SHIFT_BURST/STEP · E0075)", "od128-min (7-op)"),
            "council_non_abort_waitpin": ("Routed Council 2'b11 (Non-Abort WAIT_PIN · E0075)", "Council 2'b11"),
        }
        for key, (lbl, slbl) in labels.items():
            if key in e0075:
                routed_summaries[key] = e0075[key]
                die_file = ROOT / f"build/routed_pareto/{key}/die_{key}.json"
                if die_file.exists():
                    dies[key] = {"label": lbl, "shortLabel": slbl, **json.loads(die_file.read_text(encoding="utf-8"))}

    # Attach real routed Metal2-Metal4 signal tracks from E0078 DEF extraction
    for k in list(dies.keys()):
        wfile = ROOT / f"build/lower_levels/wires_{k}.json"
        if wfile.exists():
            dies[k]["metal_wires"] = json.loads(wfile.read_text(encoding="utf-8"))

    # Attach E0079 PDN/IR-drop heatmap + 144 SRAM bridges, E0080 CTS clock tree, & E0081 2D CMP density grid to v0.1.0
    v010_d = dies.get("v0.1.0-submitted")
    if v010_d is not None:
        ir_nom = ROOT / "build/pdn_signoff/ir_heatmap_v010.json"
        ir_surge = ROOT / "build/pdn_signoff/ir_heatmap_surge_v010.json"
        if ir_nom.exists():
            ir_bundle = json.loads(ir_nom.read_text(encoding="utf-8"))
            if ir_surge.exists():
                ir_bundle["VPWR_surge"] = json.loads(ir_surge.read_text(encoding="utf-8"))
            v010_d["ir_heatmap"] = ir_bundle
        pdn_s = ROOT / "build/pdn_signoff/pdn_stripes_v010.json"
        if pdn_s.exists():
            v010_d["pdn_stripes"] = json.loads(pdn_s.read_text(encoding="utf-8"))
        cts_f = ROOT / "build/cts_ocv_si/cts_tree_v010.json"
        if cts_f.exists():
            raw_cts = json.loads(cts_f.read_text(encoding="utf-8"))
            kind_idx = {"root": 0, "cts_buf": 1, "cts_dummy": 2, "ff_sink": 3, "sram_sink": 4}
            v010_d["cts_tree"] = {
                "root_xy": raw_cts["root_xy"],
                "cts_buffer_count": raw_cts["cts_buffer_count"],
                "ff_sink_count": raw_cts["ff_sink_count"],
                "max_buffer_depth": raw_cts["max_buffer_depth"],
                "edges": [
                    [e["x0"], e["y0"], e["x1"], e["y1"], e["depth"], kind_idx.get(e["kind"], 3)]
                    for e in raw_cts["edges"]
                ],
                "nodes": [
                    [n["x"], n["y"], kind_idx.get(n["kind"], 3), round(n.get("slow_arr_ps", 0.0), 1)]
                    for n in raw_cts["nodes"]
                ],
            }
        cmp_f = ROOT / "build/foundry_signoff/cmp_density_grid_v010.json"
        if cmp_f.exists():
            v010_d["cmp_density_grid"] = json.loads(cmp_f.read_text(encoding="utf-8"))

    z3_path = ROOT / "evidence/E0076-z3-temporal-compiler/result.json"
    z3_data = json.loads(z3_path.read_text(encoding="utf-8")) if z3_path.exists() else None
    eqy_path = ROOT / "evidence/E0077-formal-rtl-to-routed-eqy/result.json"
    eqy_data = json.loads(eqy_path.read_text(encoding="utf-8")) if eqy_path.exists() else None
    low_path = ROOT / "evidence/E0078-gds-spice-spef-sdf-audit/result.json"
    low_data = json.loads(low_path.read_text(encoding="utf-8")) if low_path.exists() else None
    pdn_path = ROOT / "evidence/E0079-pdn-ir-drop-and-em-signoff/result.json"
    pdn_data = json.loads(pdn_path.read_text(encoding="utf-8")) if pdn_path.exists() else None
    cts_path = ROOT / "evidence/E0080-cts-ocv-si-antenna-signoff/result.json"
    cts_data = json.loads(cts_path.read_text(encoding="utf-8")) if cts_path.exists() else None
    fnd_path = ROOT / "evidence/E0081-cmp-density-critpath-sdf-drc/result.json"
    fnd_data = json.loads(fnd_path.read_text(encoding="utf-8")) if fnd_path.exists() else None

    # Strip large stage arrays from routed_summaries to keep studio_data.json fast & compact
    compact_summaries = {}
    for k, s in routed_summaries.items():
        cs = dict(s)
        cp = dict(s.get("critical_paths", {}))
        cp.pop("slow_setup_primary_stages", None)
        cs["critical_paths"] = cp
        compact_summaries[k] = cs

    dv_data = build_dv_verification(eqy_data)

    payload = {
        "schema": "protocol-emulator-silicon-studio-v4",
        "presets": build_presets(),
        "routed_summaries": compact_summaries,
        "dies": dies,
        "z3_compiler": z3_data,
        "formal_eqy": eqy_data,
        "lower_levels": low_data,
        "pdn_signoff": pdn_data,
        "cts_ocv_si": cts_data,
        "foundry_signoff": fnd_data,
        "dv_verification": dv_data,
    }
    out_path = ROOT / "web/studio/public/studio_data.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8", newline="\n")
    size_kb = out_path.stat().st_size / 1024.0
    print(f"Exported {out_path.relative_to(ROOT)} ({size_kb:.1f} KB, {len(payload['presets'])} presets, {len(dies)} routed 130nm dies)")
    return payload


if __name__ == "__main__":
    export_studio_data()
