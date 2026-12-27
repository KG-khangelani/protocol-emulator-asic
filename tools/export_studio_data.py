# SPDX-License-Identifier: Apache-2.0
"""Export real repo programs, routed 130nm DEF layouts (E0074/E0075), OpenSTA 3-corner Fmax/Power,
Z3 SMT compiler outputs (E0076), physical signoff (E0077-E0081), and DV mutation/coverage
evidence (E0089/E0090) into web/studio/public/studio_data.json for the Interactive Silicon Studio.

A full export needs the ignored build/ outputs of E0074-E0081 and stops if any is absent.
--check needs only tracked files: it rebuilds every block that comes from them, compares it with the
committed export and requires the build/-derived blocks to be complete, though not re-derived."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def load_text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def load_json(rel: str) -> Any:
    return json.loads(load_text(rel))


def tracked_presets() -> list[dict[str, Any]]:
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

    return presets


# Z3-synthesized programs from build/z3_compiler/ (E0076)
Z3_SPECS = [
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


def z3_presets(load=load_text) -> list[dict[str, Any]]:
    presets: list[dict[str, Any]] = []
    for pid, fname, label, mode, mhz, tx0, tx1, maxc, bit_clks in Z3_SPECS:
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
            "asm": load(f"build/z3_compiler/{fname}"),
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


def build_dv_verification(eqy_data: dict[str, Any]) -> dict[str, Any]:
    e0089 = load_json("evidence/E0089-rtl-mutation-kill-matrix/result.json")
    e0090 = load_json("evidence/E0090-verilator-coverage-and-bus-fuzzer/result.json")
    e0073 = load_json("evidence/E0073-full-isa-sim-and-formal/result.json")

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

    proofs = eqy_data["proofs"]
    v010_eqy = proofs["v0.1.0-submitted"]
    formal_summary = {
        "eqy_v010_proven": v010_eqy["equiv_cells_proven"],
        "eqy_v010_total": v010_eqy["equiv_cells_total"],
        "eqy_v010_unproven": v010_eqy["equiv_cells_unproven"],
        "eqy_chips_proven": sum(
            1 for p in proofs.values() if p["expect_pass"] and p["status"] == "PROVEN_EQUIVALENT"
        ),
        "eqy_mutant_status": proofs["v0.1.0_single_gate_mutant"]["status"],
        "e0073_status": e0073["status"],
        "e0073_prove_status": e0073["formal"]["prove"]["status"],
        "e0073_cover_status": e0073["formal"]["cover"]["status"],
        "e0073_mutant_status": e0073["formal"]["mutant_falsification"]["status"],
        "e0073_theorems": list(e0073["formal"]["theorems"]),
        "e0073_rtl_edges": e0073["differential"]["verilator"]["total_compared_edges"],
        "e0073_netlist_edges": e0073["differential"]["icarus_netlist"]["total_compared_edges"],
    }

    return {
        "mutation_matrix": mutation_matrix,
        "verilator_coverage": verilator_coverage,
        "functional_covergroups": functional_covergroups,
        "formal_summary": formal_summary,
    }


DIE_LABELS = {
    "v0.1.0-submitted": ("v0.1.0, the 0x22 chip (9-op Frozen · E0047/E0074)", "v0.1.0 (9-op)"),
    "minimal_complete_7op": ("Routed od128-min (7-op · No SHIFT_BURST/STEP · E0075)", "od128-min (7-op)"),
    "council_non_abort_waitpin": ("Routed Council 2'b11 (Non-Abort WAIT_PIN · E0075)", "Council 2'b11"),
}
DIE_FIELDS = ("label", "shortLabel", "die_um", "sram_macro", "active_cell_count", "category_names", "category_counts",
              "category_area_um2", "pins", "critical_path_coords", "cells", "metal_wires")
SIGNOFF_LAYERS = ("ir_heatmap", "pdn_stripes", "cts_tree", "cmp_density_grid")
PUBLIC_PATH = ROOT / "web/studio/public/studio_data.json"
SITE_PATH = ROOT / "site/studio/studio_data.json"


def build_dies() -> dict[str, Any]:
    """Routed layouts and signoff layers, all from build/."""
    dies: dict[str, Any] = {}
    for key, (label, short_label) in DIE_LABELS.items():
        die_file = ("build/silicon_characterization/die_v010.json" if key == "v0.1.0-submitted"
                    else f"build/routed_pareto/{key}/die_{key}.json")
        dies[key] = {"label": label, "shortLabel": short_label, **load_json(die_file)}
        # Real routed Metal2-Metal4 signal tracks from E0078 DEF extraction
        dies[key]["metal_wires"] = load_json(f"build/lower_levels/wires_{key}.json")

    # Attach E0079 PDN/IR-drop heatmap + 144 SRAM bridges, E0080 CTS clock tree, & E0081 2D CMP density grid to v0.1.0
    v010_d = dies["v0.1.0-submitted"]
    v010_d["ir_heatmap"] = load_json("build/pdn_signoff/ir_heatmap_v010.json")
    v010_d["ir_heatmap"]["VPWR_surge"] = load_json("build/pdn_signoff/ir_heatmap_surge_v010.json")
    v010_d["pdn_stripes"] = load_json("build/pdn_signoff/pdn_stripes_v010.json")
    raw_cts = load_json("build/cts_ocv_si/cts_tree_v010.json")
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
    v010_d["cmp_density_grid"] = load_json("build/foundry_signoff/cmp_density_grid_v010.json")
    return dies


def tracked_blocks() -> dict[str, Any]:
    """Every block that comes from tracked evidence alone."""
    e0075 = load_json("evidence/E0075-routed-cmos5l-pareto/result.json")
    routed = {"v0.1.0-submitted": load_json("evidence/E0074-postroute-silicon-characterization/result.json")}
    routed.update((key, e0075[key]) for key in DIE_LABELS if key != "v0.1.0-submitted")
    # Strip large stage arrays from routed_summaries to keep studio_data.json fast & compact
    for key, summary in routed.items():
        paths = dict(summary.get("critical_paths", {}))
        paths.pop("slow_setup_primary_stages", None)
        routed[key] = {**summary, "critical_paths": paths}
    eqy_data = load_json("evidence/E0077-formal-rtl-to-routed-eqy/result.json")
    return {
        "schema": "protocol-emulator-silicon-studio-v4",
        "presets": tracked_presets(),
        "routed_summaries": routed,
        "z3_compiler": load_json("evidence/E0076-z3-temporal-compiler/result.json"),
        "formal_eqy": eqy_data,
        "lower_levels": load_json("evidence/E0078-gds-spice-spef-sdf-audit/result.json"),
        "pdn_signoff": load_json("evidence/E0079-pdn-ir-drop-and-em-signoff/result.json"),
        "cts_ocv_si": load_json("evidence/E0080-cts-ocv-si-antenna-signoff/result.json"),
        "foundry_signoff": load_json("evidence/E0081-cmp-density-critpath-sdf-drc/result.json"),
        "dv_verification": build_dv_verification(eqy_data),
    }


def export_studio_data() -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for key, block in tracked_blocks().items():
        payload[key] = block
        if key == "presets":
            block.extend(z3_presets())
        elif key == "routed_summaries":
            payload["dies"] = build_dies()
    PUBLIC_PATH.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8", newline="\n")
    size_kb = PUBLIC_PATH.stat().st_size / 1024.0
    print(f"Exported {PUBLIC_PATH.relative_to(ROOT)} ({size_kb:.1f} KB, {len(payload['presets'])} presets, {len(payload['dies'])} routed 130nm dies)")
    return payload


def check_studio_data(raw: str | None = None, site_raw: str | None = None) -> list[str]:
    """Return every way the committed export differs from tracked evidence or is incomplete."""
    raw = PUBLIC_PATH.read_text(encoding="utf-8") if raw is None else raw
    site_raw = SITE_PATH.read_text(encoding="utf-8") if site_raw is None else site_raw
    committed = json.loads(raw)
    expected = json.loads(json.dumps(tracked_blocks()))
    errors = [] if site_raw == raw else ["site/studio/studio_data.json differs from web/studio/public"]
    if set(committed) != set(expected) | {"dies"}:
        errors.append(f"unexpected or missing blocks: {sorted(set(committed) ^ (set(expected) | {'dies'}))}")
    z3_ids = [spec[0] for spec in Z3_SPECS]
    presets = committed.get("presets", [])
    z3 = [p for p in presets if p["id"].startswith("z3_")]
    # Everything but the assembly text is known here, so only that is checked for presence alone.
    if [{**p, "asm": None} for p in z3] != z3_presets(lambda _: None) or not all(p.get("asm") for p in z3):
        errors.append("Z3 presets are incomplete")
    for key, block in expected.items():
        actual = [p for p in presets if p["id"] not in z3_ids] if key == "presets" else committed.get(key)
        if actual != block:
            errors.append(f"{key} differs from tracked files")
    for key in DIE_LABELS:
        die = committed.get("dies", {}).get(key, {})
        needed = (*DIE_FIELDS, *(SIGNOFF_LAYERS if key == "v0.1.0-submitted" else ()))
        errors += [f"dies.{key}.{layer} is missing" for layer in needed if not die.get(layer)]
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare the committed export with tracked files; write nothing")
    if not parser.parse_args().check:
        export_studio_data()
        return 0
    errors = check_studio_data()
    print("\n".join(["FAIL_STUDIO_DATA", *errors]) if errors else
          "PASS_STUDIO_DATA: tracked blocks match; build/-derived blocks are complete but not re-derived")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
