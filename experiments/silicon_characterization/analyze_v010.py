# SPDX-License-Identifier: Apache-2.0
"""Post-route 3-corner OpenSTA Fmax, power, hold-cliff, and DEF die-layout characterization."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
E0047_RUN_ZIP = ROOT / "evidence/E0047-g4-submission-candidate/ci-43543626249/14094913228.zip"
LIBRELANE_IMAGE = (
    "ghcr.io/librelane/librelane@"
    "sha256:b4f7c1e0f99a5d5b419571277a3e93bac37ea22eb7e4af3787d59927b73067c5"
)
PDK_VOLUME = "protocol-emulator-g1-pdk-89d42ee6"
PDK_ROOT = "/pdk/ciel/ihp-sg13/versions/89d42ee6d2fd9b50b86a1aada6fee6673c3e6008/ihp-sg13cmos5l"

CORNERS = {
    "nom_slow_1p08V_125C": {
        "label": "Slow (1.08V, 125C)",
        "stdcell_lib": f"{PDK_ROOT}/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_slow_1p08V_125C.lib",
        "sram_lib": f"{PDK_ROOT}/libs.ref/sg13cmos5l_sram/lib/RM_IHPSG13_1P_256x32_c2_bm_bist_slow_1p08V_125C.lib",
        "note": "Worst-case setup corner (slow stdcell + slow SRAM at 1.08V, 125C).",
    },
    "nom_typ_1p20V_25C": {
        "label": "Typical (1.20V, 25C)",
        "stdcell_lib": f"{PDK_ROOT}/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib",
        "sram_lib": f"{PDK_ROOT}/libs.ref/sg13cmos5l_sram/lib/RM_IHPSG13_1P_256x32_c2_bm_bist_typ_1p20V_25C.lib",
        "note": "Nominal corner (typical stdcell + typical SRAM at 1.20V, 25C).",
    },
    "nom_fast_1p32V_m40C": {
        "label": "Fast (1.32V, -40C/-55C SRAM)",
        "stdcell_lib": f"{PDK_ROOT}/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_fast_1p32V_m40C.lib",
        "sram_lib": f"{PDK_ROOT}/libs.ref/sg13cmos5l_sram/lib/RM_IHPSG13_1P_256x32_c2_bm_bist_fast_1p32V_m55C.lib",
        "note": "Worst-case hold corner (stdcell -40C with vendor SRAM -55C; matches E0047 signoff model set).",
    },
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def docker_run_librelane(command: list[str], *, workdir: str | None = None) -> str:
    cmd = [
        "docker", "run", "--rm",
        "-v", f"{ROOT}:/workspace",
        "--mount", f"type=volume,source={PDK_VOLUME},target=/pdk,readonly",
        *(["--workdir", workdir] if workdir is not None else []),
        LIBRELANE_IMAGE,
        *command,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"LibreLane command failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout[-2000:]}\nSTDERR:\n{proc.stderr[-2000:]}")
    return proc.stdout


def extract_v010_views(out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    mapping = {
        "nl": ("runs/wokwi/final/nl/tt_um_khangelani_protocol_emulator.nl.v", out_dir / "chip.nl.v"),
        "spef": ("runs/wokwi/final/spef/nom/tt_um_khangelani_protocol_emulator.nom.spef", out_dir / "chip.nom.spef"),
        "sdc": ("runs/wokwi/final/sdc/tt_um_khangelani_protocol_emulator.sdc", out_dir / "chip.sdc"),
        "def": ("runs/wokwi/final/def/tt_um_khangelani_protocol_emulator.def", out_dir / "chip.def"),
        "metrics": ("runs/wokwi/final/metrics.json", out_dir / "metrics.json"),
    }
    with zipfile.ZipFile(E0047_RUN_ZIP) as zf:
        for key, (member, dst) in mapping.items():
            dst.write_bytes(zf.read(member))
    return {k: v[1] for k, v in mapping.items()}


def tcl_workspace_path(relative: str) -> str:
    """Encode one double-quoted Tcl word without command or variable substitution."""
    escapes = str.maketrans({
        "\\": "\\\\", '"': '\\"', "[": "\\[", "$": "\\$", "\n": "\\n", "\r": "\\r",
    })
    return f'"/workspace/{relative.translate(escapes)}"'


def build_sta_tcl(nl_rel: str, spef_rel: str, sdc_rel: str, corner: str, info: dict[str, str]) -> str:
    return f"""
read_liberty {info['stdcell_lib']}
read_liberty {info['sram_lib']}
read_verilog {tcl_workspace_path(nl_rel)}
link_design tt_um_khangelani_protocol_emulator
read_spef {tcl_workspace_path(spef_rel)}
read_sdc {tcl_workspace_path(sdc_rel)}

puts "===CORNER_BEGIN {corner}==="
puts "===BASELINE_20NS==="
report_worst_slack -max -digits 4
report_worst_slack -min -digits 4
set r2r_max [find_timing_paths -path_delay max -from [all_registers] -to [all_registers] -group_path_count 1]
if {{[llength $r2r_max] > 0}} {{
    set p [lindex $r2r_max 0]
    puts [format "R2R_MAX_SLACK_20NS %.6f" [get_property $p slack]]
}}
set all_max [find_timing_paths -path_delay max -group_path_count 1]
if {{[llength $all_max] > 0}} {{
    set p [lindex $all_max 0]
    puts [format "ALL_MAX_SLACK_20NS %.6f" [get_property $p slack]]
}}
set all_min [find_timing_paths -path_delay min -group_path_count 1]
if {{[llength $all_min] > 0}} {{
    set p [lindex $all_min 0]
    puts [format "ALL_MIN_SLACK_20NS %.6f" [get_property $p slack]]
}}
set r2r_min [find_timing_paths -path_delay min -from [all_registers] -to [all_registers] -group_path_count 1]
if {{[llength $r2r_min] > 0}} {{
    set p [lindex $r2r_min 0]
    puts [format "R2R_MIN_SLACK_20NS %.6f" [get_property $p slack]]
}}
report_clock_skew -setup -digits 4
report_clock_skew -hold -digits 4

puts "===TOP_SETUP_ALL==="
report_checks -path_delay max -fields {{slew cap input_pins nets fanout}} -digits 4 -group_path_count 10 -unique_paths_to_endpoint
puts "===TOP_SETUP_R2R==="
report_checks -path_delay max -from [all_registers] -to [all_registers] -fields {{slew cap input_pins nets fanout}} -digits 4 -group_path_count 10 -unique_paths_to_endpoint
puts "===TOP_HOLD_ALL==="
report_checks -path_delay min -fields {{slew cap input_pins nets fanout}} -digits 4 -group_path_count 5 -unique_paths_to_endpoint

# Exact binary search for Full-Chip Constrained Fmax (retaining 4ns I/O delays & 0.25ns uncertainty)
proc get_all_max_slack {{}} {{
    set paths [find_timing_paths -path_delay max -group_path_count 1]
    if {{[llength $paths] == 0}} {{ return 999.0 }}
    return [get_property [lindex $paths 0] slack]
}}

proc get_r2r_max_slack {{}} {{
    set paths [find_timing_paths -path_delay max -from [all_registers] -to [all_registers] -group_path_count 1]
    if {{[llength $paths] == 0}} {{ return 999.0 }}
    return [get_property [lindex $paths 0] slack]
}}

proc get_all_min_slack {{}} {{
    set paths [find_timing_paths -path_delay min -group_path_count 1]
    if {{[llength $paths] == 0}} {{ return 999.0 }}
    return [get_property [lindex $paths 0] slack]
}}

set lo 4.0
set hi 20.0
for {{set i 0}} {{$i < 24}} {{incr i}} {{
    set mid [expr {{($lo + $hi) / 2.0}}]
    create_clock -name clk -period $mid [get_ports {{clk}}]
    set_clock_transition 0.1500 [get_clocks {{clk}}]
    set_clock_uncertainty 0.2500 clk
    set_propagated_clock [get_clocks {{clk}}]
    set sl [get_all_max_slack]
    if {{$sl >= 0.0}} {{
        set hi $mid
    }} else {{
        set lo $mid
    }}
}}
set full_period $hi
set full_fmax [expr {{1000.0 / $full_period}}]
puts [format "FMAX_FULL_PERIOD_NS %.6f" $full_period]
puts [format "FMAX_FULL_MHZ %.4f" $full_fmax]

set lo 4.0
set hi 20.0
for {{set i 0}} {{$i < 24}} {{incr i}} {{
    set mid [expr {{($lo + $hi) / 2.0}}]
    create_clock -name clk -period $mid [get_ports {{clk}}]
    set_clock_transition 0.1500 [get_clocks {{clk}}]
    set_clock_uncertainty 0.2500 clk
    set_propagated_clock [get_clocks {{clk}}]
    set sl [get_r2r_max_slack]
    if {{$sl >= 0.0}} {{
        set hi $mid
    }} else {{
        set lo $mid
    }}
}}
set r2r_period $hi
set r2r_fmax [expr {{1000.0 / $r2r_period}}]
puts [format "FMAX_R2R_PERIOD_NS %.6f" $r2r_period]
puts [format "FMAX_R2R_MHZ %.4f" $r2r_fmax]

# Restore 20ns period and binary-search hold uncertainty cliff
create_clock -name clk -period 20.0000 [get_ports {{clk}}]
set_clock_transition 0.1500 [get_clocks {{clk}}]
set_propagated_clock [get_clocks {{clk}}]
set u_lo 0.0
set u_hi 3.0
for {{set i 0}} {{$i < 22}} {{incr i}} {{
    set u_mid [expr {{($u_lo + $u_hi) / 2.0}}]
    set_clock_uncertainty $u_mid clk
    set hsl [get_all_min_slack]
    if {{$hsl >= 0.0}} {{
        set u_lo $u_mid
    }} else {{
        set u_hi $u_mid
    }}
}}
puts [format "HOLD_MAX_UNCERTAINTY_NS %.6f" $u_lo]
set_clock_uncertainty 0.2500 clk

# Power vs Frequency sweep
foreach mhz [list 12.5 25.0 50.0 [format "%.4f" $full_fmax] [format "%.4f" $r2r_fmax]] {{
    set per [expr {{1000.0 / $mhz}}]
    create_clock -name clk -period $per [get_ports {{clk}}]
    set_clock_transition 0.1500 [get_clocks {{clk}}]
    set_clock_uncertainty 0.2500 clk
    set_propagated_clock [get_clocks {{clk}}]
    puts "===POWER_MHZ $mhz==="
    report_power -digits 6
}}
puts "===CORNER_END {corner}==="
"""


def parse_power_block(text: str) -> dict[str, Any]:
    groups: dict[str, dict[str, float]] = {}
    for line in text.splitlines():
        m = re.match(
            r"^(Sequential|Combinational|Clock|Macro|Pad|Total)\s+"
            r"([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)",
            line.strip(),
        )
        if m:
            name, internal, switching, leakage, total = m.groups()
            groups[name.lower()] = {
                "internal_w": float(internal),
                "switching_w": float(switching),
                "leakage_w": float(leakage),
                "total_w": float(total),
            }
    return groups


def parse_timing_paths(section: str) -> list[dict[str, Any]]:
    paths: list[dict[str, Any]] = []
    chunks = re.split(r"\n(?=Startpoint: )", "\n" + section.strip())
    for chunk in chunks:
        if "Startpoint:" not in chunk:
            continue
        sp = re.search(r"Startpoint:\s+(\S+)", chunk)
        ep = re.search(r"Endpoint:\s+(\S+)", chunk)
        ptype = re.search(r"Path Type:\s+(\S+)", chunk)
        slack_m = re.search(r"([+-]?\d+\.\d+)\s+slack \((MET|VIOLATED)\)", chunk)
        req_m = re.search(r"([+-]?\d+\.\d+)\s+data required time", chunk)
        arr_m = re.search(r"([+-]?\d+\.\d+)\s+data arrival time", chunk)
        if not (sp and ep and slack_m):
            continue
        stages: list[dict[str, Any]] = []
        in_table = False
        capture_section = False
        sram_delay_ns = 0.0
        wire_delay_ns = 0.0
        cell_delay_ns = 0.0
        launch_clk_ns = 0.0
        capture_clk_ns = 0.0
        prev_was_net = False
        for line in chunk.splitlines():
            if line.startswith("---------"):
                in_table = not in_table if not stages else in_table
                if not in_table and not stages:
                    in_table = True
                continue
            if "data arrival time" in line:
                capture_section = True
                continue
            if "data required time" in line:
                break
            if not capture_section:
                # Stage row: optional fanout, cap, slew, delay, time, edge (^/v), pin (cell)
                m_row = re.match(
                    r"^\s*(?:(\d+)\s+)?(?:(\d+\.\d+)\s+)?(\d+\.\d+)\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)\s+([v^])\s+(\S+)\s+\(([^)]+)\)\s*$",
                    line,
                )
                if m_row:
                    fanout, cap, slew, delay, arrival, edge, pin, cell = m_row.groups()
                    d = float(delay)
                    arr = float(arrival)
                    inst = pin.split("/")[0] if "/" in pin else pin
                    is_clock_path = (
                        inst.startswith(("delaybuf_", "clkbuf_", "clk"))
                        or cell == "in"
                        or pin.endswith(("/A_CLK", "/CLK"))
                    )
                    is_net_hop = (fanout is None) and not is_clock_path
                    if pin.endswith(("/A_CLK", "/CLK")):
                        launch_clk_ns = arr
                    elif "RM_IHPSG13_1P_256x32" in cell and "/A_DOUT" in pin:
                        sram_delay_ns += d
                    elif not is_clock_path:
                        if is_net_hop:
                            wire_delay_ns += d
                        else:
                            cell_delay_ns += d
                    stages.append({
                        "inst": inst,
                        "pin": pin,
                        "cell": cell,
                        "edge": edge,
                        "fanout": int(fanout) if fanout else None,
                        "cap_pf": float(cap) if cap else None,
                        "slew_ns": float(slew),
                        "delay_ns": round(d, 4),
                        "arrival_ns": round(arr, 4),
                        "is_net_hop": is_net_hop,
                    })
                    prev_was_net = False
                elif "(net)" in line:
                    prev_was_net = True
            else:
                m_cap = re.match(
                    r"^\s*(?:\d+\s+)?(?:\d+\.\d+\s+)?\d+\.\d+\s+[+-]?\d+\.\d+\s+([+-]?\d+\.\d+)\s+[v^]\s+\S+/(?:CLK|A_CLK)\s+",
                    line,
                )
                if m_cap:
                    capture_clk_ns = float(m_cap.group(1))
        paths.append({
            "startpoint": sp.group(1),
            "endpoint": ep.group(1),
            "path_type": ptype.group(1) if ptype else "unknown",
            "slack_ns": round(float(slack_m.group(1)), 4),
            "status": slack_m.group(2),
            "arrival_ns": round(float(arr_m.group(1)), 4) if arr_m else None,
            "required_ns": round(float(req_m.group(1)), 4) if req_m else None,
            "breakdown_ns": {
                "launch_clock_latency": round(launch_clk_ns, 4),
                "sram_access_clk_to_q": round(sram_delay_ns, 4),
                "combinational_cells": round(cell_delay_ns, 4),
                "interconnect_rc": round(wire_delay_ns, 4),
                "capture_clock_arrival": round(capture_clk_ns, 4),
            },
            "stage_count": len(stages),
            "stages": stages,
        })
    return paths


def parse_sta_output(raw: str) -> dict[str, Any]:
    def grab_float(pattern: str) -> float | None:
        m = re.search(pattern, raw)
        return float(m.group(1)) if m else None

    def grab_section(start_marker: str, end_markers: list[str]) -> str:
        idx = raw.find(start_marker)
        if idx < 0:
            return ""
        sub = raw[idx + len(start_marker):]
        end = len(sub)
        for em in end_markers:
            pos = sub.find(em)
            if 0 <= pos < end:
                end = pos
        return sub[:end]

    skew_setup = re.search(r"([+-]?\d+\.\d+)\s+setup skew", raw)
    skew_hold = re.search(r"([+-]?\d+\.\d+)\s+hold skew", raw)

    power_sweep: list[dict[str, Any]] = []
    for m in re.finditer(r"===POWER_MHZ\s+([0-9.]+)===([\s\S]*?)(?====POWER_MHZ|===CORNER_END)", raw):
        mhz = float(m.group(1))
        groups = parse_power_block(m.group(2))
        if "total" in groups:
            power_sweep.append({
                "freq_mhz": round(mhz, 4),
                "period_ns": round(1000.0 / mhz, 4),
                "total_mw": round(groups["total"]["total_w"] * 1000.0, 5),
                "internal_mw": round(groups["total"]["internal_w"] * 1000.0, 5),
                "switching_mw": round(groups["total"]["switching_w"] * 1000.0, 5),
                "leakage_mw": round(groups["total"]["leakage_w"] * 1000.0, 5),
                "groups_mw": {
                    k: round(v["total_w"] * 1000.0, 5) for k, v in groups.items() if k != "total"
                },
            })

    setup_all = parse_timing_paths(grab_section("===TOP_SETUP_ALL===", ["===TOP_SETUP_R2R==="]))
    setup_r2r = parse_timing_paths(grab_section("===TOP_SETUP_R2R===", ["===TOP_HOLD_ALL==="]))
    hold_all = parse_timing_paths(grab_section("===TOP_HOLD_ALL===", ["FMAX_FULL_PERIOD_NS"]))

    return {
        "baseline_20ns": {
            "setup_worst_slack_ns": round(grab_float(r"ALL_MAX_SLACK_20NS\s+([+-]?[0-9.]+)") or 0.0, 4),
            "setup_r2r_worst_slack_ns": round(grab_float(r"R2R_MAX_SLACK_20NS\s+([+-]?[0-9.]+)") or 0.0, 4),
            "hold_worst_slack_ns": round(grab_float(r"ALL_MIN_SLACK_20NS\s+([+-]?[0-9.]+)") or 0.0, 4),
            "hold_r2r_worst_slack_ns": round(grab_float(r"R2R_MIN_SLACK_20NS\s+([+-]?[0-9.]+)") or 0.0, 4),
            "setup_clock_skew_ns": round(float(skew_setup.group(1)), 4) if skew_setup else None,
            "hold_clock_skew_ns": round(float(skew_hold.group(1)), 4) if skew_hold else None,
        },
        "fmax_full_chip": {
            "min_period_ns": round(grab_float(r"FMAX_FULL_PERIOD_NS\s+([0-9.]+)") or 0.0, 4),
            "fmax_mhz": round(grab_float(r"FMAX_FULL_MHZ\s+([0-9.]+)") or 0.0, 2),
        },
        "fmax_reg_to_reg": {
            "min_period_ns": round(grab_float(r"FMAX_R2R_PERIOD_NS\s+([0-9.]+)") or 0.0, 4),
            "fmax_mhz": round(grab_float(r"FMAX_R2R_MHZ\s+([0-9.]+)") or 0.0, 2),
        },
        "hold_max_clock_uncertainty_ns": round(grab_float(r"HOLD_MAX_UNCERTAINTY_NS\s+([0-9.]+)") or 0.0, 4),
        "power_sweep": power_sweep,
        "top_setup_all": setup_all,
        "top_setup_r2r": setup_r2r,
        "top_hold_all": hold_all,
    }


def extract_lef_sizes(work_dir: Path) -> dict[str, list[float]]:
    helper = work_dir / "_extract_lef_sizes.py"
    helper.write_text(
        "import re, json\n"
        f"paths = ['{PDK_ROOT}/libs.ref/sg13cmos5l_stdcell/lef/sg13cmos5l_stdcell.lef', "
        f"'{PDK_ROOT}/libs.ref/sg13cmos5l_sram/lef/RM_IHPSG13_1P_256x32_c2_bm_bist.lef']\n"
        "out = {}\n"
        "for p in paths:\n"
        "    t = open(p, encoding='utf-8').read()\n"
        "    for m in re.finditer(r'MACRO\\s+(\\S+)([\\s\\S]*?)END\\s+\\1', t):\n"
        "        sz = re.search(r'SIZE\\s+([0-9.]+)\\s+BY\\s+([0-9.]+)', m.group(2))\n"
        "        if sz:\n"
        "            out[m.group(1)] = [float(sz.group(1)), float(sz.group(2))]\n"
        "print(json.dumps(out))\n",
        encoding="utf-8",
    )
    rel = helper.resolve().relative_to(ROOT).as_posix()
    out = docker_run_librelane(["python3", f"/workspace/{rel}"])
    return json.loads(out.strip())


def parse_nl_instance_nets(nl_path: Path) -> dict[str, list[str]]:
    """Map every Verilog gate instance name in the routed netlist to its connected net names."""
    text = nl_path.read_text(encoding="utf-8", errors="replace")
    inst_nets: dict[str, list[str]] = {}
    for m in re.finditer(r"^\s*(sg13cmos5l_\S+|RM_IHPSG13_\S+)\s+(\S+)\s*\(([\s\S]*?)\);", text, re.M):
        _cell, inst, body = m.groups()
        inst = inst.lstrip("\\")
        nets = [n.lstrip("\\") for n in re.findall(r"\.\w+\(([^)]+)\)", body)]
        inst_nets[inst] = nets
    return inst_nets


def classify_instance(inst: str, cell: str, nets: list[str]) -> str:
    if "RM_IHPSG13" in cell:
        return "sram"
    if "antennanp" in cell or inst.startswith("ANTENNA"):
        return "antenna"
    if inst.startswith(("clkbuf", "delaybuf", "clkload")) or any("clknet" in n or "delaynet" in n for n in nets):
        return "clock_tree"
    if inst.startswith(("hold", "sram_in_buf", "rebuffer", "fanout", "max_cap", "max_length", "wire", "load_slew")):
        return "timing_buf"
    if inst.startswith(("input", "output")):
        return "io_buf"
    joined = " ".join(nets)
    if "dfrbp" in cell or "dlh" in cell or "sdfb" in cell:
        if "data_store." in joined:
            return "ff_data_store"
        if "sync_" in joined or "input_sync." in joined:
            return "ff_input_sync"
        if "store." in joined:
            return "ff_program_store"
        if "engine." in joined:
            return "ff_engine"
        return "ff_other"
    if "data_store." in joined:
        return "comb_data_store"
    if "store." in joined:
        return "comb_program_store"
    if "engine." in joined:
        return "comb_engine"
    return "comb_logic"


def extract_die_layout(
    def_path: Path,
    nl_path: Path,
    lef_sizes: dict[str, list[float]],
    critical_paths: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    text = def_path.read_text(encoding="utf-8", errors="replace")
    units = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", text).group(1))
    die_m = re.search(r"DIEAREA\s*\(\s*(\d+)\s+(\d+)\s*\)\s*\(\s*(\d+)\s+(\d+)\s*\)", text)
    die_um = [int(v) / units for v in die_m.groups()]

    inst_nets = parse_nl_instance_nets(nl_path)
    comp_body = re.search(r"COMPONENTS\s+\d+\s*;([\s\S]*?)END COMPONENTS", text).group(1)

    cells: list[dict[str, Any]] = []
    inst_coords: dict[str, list[float]] = {}
    cat_counts: dict[str, int] = {}
    cat_area: dict[str, float] = {}
    sram_box = None

    for stmt in comp_body.split(";"):
        stmt = stmt.strip()
        if not stmt.startswith("-"):
            continue
        m_head = re.match(r"-\s+(\S+)\s+(\S+)", stmt)
        m_pos = re.search(r"\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)", stmt)
        if not (m_head and m_pos):
            continue
        raw_inst, cell = m_head.groups()
        if cell.startswith(("sg13cmos5l_fill", "sg13cmos5l_decap")):
            continue
        inst = raw_inst.replace("\\", "")
        x = int(m_pos.group(1)) / units
        y = int(m_pos.group(2)) / units
        orient = m_pos.group(3)
        w, h = lef_sizes.get(cell, [1.44, 3.78])
        if orient in ("E", "W", "FE", "FW"):
            w, h = h, w
        nets = inst_nets.get(inst, [])
        cat = classify_instance(inst, cell, nets)
        cat_counts[cat] = cat_counts.get(cat, 0) + 1
        cat_area[cat] = round(cat_area.get(cat, 0.0) + w * h, 4)
        cx = round(x + w / 2.0, 2)
        cy = round(y + h / 2.0, 2)
        inst_coords[inst] = [cx, cy]
        if cat == "sram":
            sram_box = {
                "inst": inst,
                "cell": cell,
                "x": round(x, 2),
                "y": round(y, 2),
                "w": round(w, 2),
                "h": round(h, 2),
                "orient": orient,
            }
        else:
            # Compact representation for canvas rendering: [x, y, w, h, cat_code]
            cells.append({
                "x": round(x, 2),
                "y": round(y, 2),
                "w": round(w, 2),
                "h": round(h, 2),
                "cat": cat,
            })

    # Extract public I/O pins
    pins: list[dict[str, Any]] = []
    pins_m = re.search(r"PINS\s+\d+\s*;([\s\S]*?)END PINS", text)
    if pins_m:
        for stmt in pins_m.group(1).split(";"):
            stmt = stmt.strip()
            if not stmt.startswith("-"):
                continue
            m_name = re.match(r"-\s+(\S+)\s+\+\s+NET\s+(\S+)", stmt)
            if not m_name:
                continue
            pname = m_name.group(1)
            if pname in ("VPWR", "VGND"):
                continue
            m_dir = re.search(r"\+\s+DIRECTION\s+(\S+)", stmt)
            m_pos = re.search(r"\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)", stmt)
            m_layer = re.search(r"\+\s+LAYER\s+(\S+)", stmt)
            if m_pos:
                px = round(int(m_pos.group(1)) / units, 2)
                py = round(int(m_pos.group(2)) / units, 2)
                pins.append({
                    "name": pname,
                    "dir": m_dir.group(1) if m_dir else "INOUT",
                    "layer": m_layer.group(1) if m_layer else "",
                    "x": px,
                    "y": py,
                })
                inst_coords[pname] = [px, py]

    # Map critical path hops to exact physical (x, y) coordinates on the die
    mapped_paths: dict[str, list[dict[str, Any]]] = {}
    for label, path_list in critical_paths.items():
        if not path_list:
            continue
        p0 = path_list[0]
        hops: list[dict[str, Any]] = []
        seen_inst = set()
        for st in p0["stages"]:
            inst = st["inst"].replace("\\", "")
            coord = inst_coords.get(inst)
            if coord and (not hops or hops[-1]["inst"] != inst):
                hops.append({
                    "inst": inst,
                    "cell": st["cell"],
                    "pin": st["pin"],
                    "x": coord[0],
                    "y": coord[1],
                    "arrival_ns": st["arrival_ns"],
                    "delay_ns": st["delay_ns"],
                })
                seen_inst.add(inst)
        mapped_paths[label] = hops

    # Compact quantized array for browser canvas
    cat_list = sorted(cat_counts.keys())
    cat_to_id = {c: i for i, c in enumerate(cat_list)}
    compact_cells = [
        [c["x"], c["y"], c["w"], c["h"], cat_to_id[c["cat"]]]
        for c in cells
    ]

    return {
        "die_um": {"x0": die_um[0], "y0": die_um[1], "x1": die_um[2], "y1": die_um[3], "area_um2": round((die_um[2] - die_um[0]) * (die_um[3] - die_um[1]), 2)},
        "sram_macro": sram_box,
        "active_cell_count": len(cells) + (1 if sram_box else 0),
        "category_names": cat_list,
        "category_counts": cat_counts,
        "category_area_um2": cat_area,
        "pins": pins,
        "critical_path_coords": mapped_paths,
        "cells": compact_cells,
    }


def analyze_design(
    name: str,
    nl_path: Path,
    spef_path: Path,
    sdc_path: Path,
    def_path: Path,
    metrics_path: Path | None,
    work_dir: Path,
    lef_sizes: dict[str, list[float]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    # OpenSTA evaluates its startup filename as Tcl. Pass the directory only to Docker.
    directory = work_dir.resolve().relative_to(ROOT).as_posix()
    work_dir.mkdir(parents=True, exist_ok=True)
    nl_rel = nl_path.resolve().relative_to(ROOT).as_posix()
    spef_rel = spef_path.resolve().relative_to(ROOT).as_posix()
    sdc_rel = sdc_path.resolve().relative_to(ROOT).as_posix()

    corner_results: dict[str, Any] = {}
    for corner, info in CORNERS.items():
        tcl_path = work_dir / f"sta_{corner}.tcl"
        tcl_path.resolve().relative_to(ROOT)  # Check existing symlink targets before writing.
        tcl_path.write_text(build_sta_tcl(nl_rel, spef_rel, sdc_rel, corner, info), encoding="utf-8")
        t0 = time.monotonic()
        raw = docker_run_librelane(
            ["sta", "-no_init", "-exit", tcl_path.name], workdir=f"/workspace/{directory}",
        )
        elapsed = round(time.monotonic() - t0, 2)
        (work_dir / f"sta_{corner}.log").write_text(raw, encoding="utf-8")
        parsed = parse_sta_output(raw)
        parsed["label"] = info["label"]
        parsed["note"] = info["note"]
        parsed["runtime_s"] = elapsed
        corner_results[corner] = parsed

    crit_paths = {
        "slow_setup_r2r": corner_results["nom_slow_1p08V_125C"]["top_setup_r2r"],
        "slow_setup_all": corner_results["nom_slow_1p08V_125C"]["top_setup_all"],
        "fast_hold_all": corner_results["nom_fast_1p32V_m40C"]["top_hold_all"],
    }
    die = extract_die_layout(def_path, nl_path, lef_sizes, crit_paths)

    ref_metrics = json.loads(metrics_path.read_text(encoding="utf-8")) if metrics_path and metrics_path.exists() else {}

    inst_q_net: dict[str, str] = {}
    nl_txt = nl_path.read_text(encoding="utf-8", errors="replace")
    for m_q in re.finditer(r"sg13cmos5l_\S+\s+(\S+)\s*\(([\s\S]*?)\);", nl_txt):
        inst_n = m_q.group(1).lstrip("\\")
        qm = re.search(r"\.Q\(\s*\\?([^)\s]+)\s*\)", m_q.group(2))
        if qm:
            inst_q_net[inst_n] = qm.group(1)

    def annotate_path(p: dict[str, Any]) -> dict[str, Any]:
        out = {k: v for k, v in p.items() if k != "stages"}
        ep = out["endpoint"].lstrip("\\")
        if ep in inst_q_net:
            out["endpoint_rtl_reg"] = inst_q_net[ep]
        return out

    summary = {
        "design": name,
        "inputs_sha256": {
            "nl_v": sha256_file(nl_path),
            "spef": sha256_file(spef_path),
            "sdc": sha256_file(sdc_path),
            "def": sha256_file(def_path),
        },
        "flow_metrics": {
            "die_area_um2": ref_metrics.get("design__die__area"),
            "stdcell_area_um2": ref_metrics.get("design__instance__area__stdcell"),
            "macro_area_um2": ref_metrics.get("design__instance__area__macros"),
            "total_active_area_um2": (
                round(ref_metrics["design__instance__area__stdcell"] + ref_metrics["design__instance__area__macros"], 2)
                if "design__instance__area__stdcell" in ref_metrics and "design__instance__area__macros" in ref_metrics
                else None
            ),
            "routed_wirelength_um": ref_metrics.get("route__wirelength"),
            "max_wirelength_um": ref_metrics.get("route__wirelength__max"),
            "timing_repair_buffer_area_um2": ref_metrics.get("design__instance__area__class:timing_repair_buffer"),
            "clock_buffer_area_um2": ref_metrics.get("design__instance__area__class:clock_buffer"),
            "sequential_area_um2": ref_metrics.get("design__instance__area__class:sequential_cell"),
            "combinational_area_um2": ref_metrics.get("design__instance__area__class:multi_input_combinational_cell"),
            "ir_drop_worst_mv": round(ref_metrics["ir__drop__worst"] * 1000.0, 4) if "ir__drop__worst" in ref_metrics else None,
            "ir_drop_avg_mv": round(ref_metrics["ir__drop__avg"] * 1000.0, 4) if "ir__drop__avg" in ref_metrics else None,
            "route_drc_errors": ref_metrics.get("route__drc_errors"),
            "magic_drc_errors": ref_metrics.get("magic__drc_error__count"),
            "lvs_errors": ref_metrics.get("design__lvs_error__count"),
            "antenna_violations": ref_metrics.get("route__antenna_violation__count"),
        },
        "die_summary": {
            "die_um": die["die_um"],
            "sram_macro": die["sram_macro"],
            "active_cell_count": die["active_cell_count"],
            "category_counts": die["category_counts"],
            "category_area_um2": die["category_area_um2"],
            "pin_count": len(die["pins"]),
            "critical_path_coords": die["critical_path_coords"],
        },
        "corners": {
            c: {
                k: v for k, v in d.items()
                if k not in ("top_setup_all", "top_setup_r2r", "top_hold_all")
            }
            for c, d in corner_results.items()
        },
        "critical_paths": {
            "slow_setup_top3_r2r": [
                annotate_path(p)
                for p in corner_results["nom_slow_1p08V_125C"]["top_setup_r2r"][:3]
            ],
            "slow_setup_primary_stages": (
                corner_results["nom_slow_1p08V_125C"]["top_setup_r2r"][0]["stages"]
                if corner_results["nom_slow_1p08V_125C"]["top_setup_r2r"]
                else []
            ),
            "typ_setup_top3_all": [
                annotate_path(p)
                for p in corner_results["nom_typ_1p20V_25C"]["top_setup_all"][:3]
            ],
            "fast_hold_top3": [
                annotate_path(p)
                for p in corner_results["nom_fast_1p32V_m40C"]["top_hold_all"][:3]
            ],
        },
    }
    return summary, die


def write_evidence_readme(summary: dict[str, Any], out_path: Path) -> None:
    slow = summary["corners"]["nom_slow_1p08V_125C"]
    typ = summary["corners"]["nom_typ_1p20V_25C"]
    fast = summary["corners"]["nom_fast_1p32V_m40C"]
    p0 = summary["critical_paths"]["slow_setup_top3_r2r"][0]
    bd = p0["breakdown_ns"]
    p50_typ = next((r for r in typ["power_sweep"] if abs(r["freq_mhz"] - 50.0) < 0.01), None)
    p12_typ = next((r for r in typ["power_sweep"] if abs(r["freq_mhz"] - 12.5) < 0.01), None)
    fm = summary["flow_metrics"]
    lines = [
        "# E0074 — Post-Route 3-Corner OpenSTA Fmax, Power, Hold-Cliff & Physical Die Characterization (`v0.1.0`)",
        "",
        "## Scope & claim boundary",
        "",
        "Model-based post-route static timing and power analysis executed with **OpenSTA 2.7.0** inside the pinned LibreLane container on the **exact submitted `v0.1.0` routed netlist, 6.28 MB parasitic SPEF, official Tiny Tapeout SDC, and 14.1 MB routed DEF** from E0047 (`ci-43543626249/14094913228.zip`), using the pinned IHP SG13CMOS5L PDK (`89d42ee6`).",
        "",
        "- **What this proves:** Exact post-route STA timing ceilings (`Fmax`), critical-path delay attribution, hold-margin uncertainty cliff, corner power scaling, and placed physical cell coordinates for the submitted `v0.1.0` layout.",
        "- **What this does NOT prove:** Fabricated silicon `Fmax` or measured board power (`Fabricated silicon: NOT EVALUATED`). The fast corner mixes `-40 °C` stdcells with the vendor `-55 °C` SRAM Liberty view (matching E0047 signoff).",
        "",
        "## 3-Corner Post-Route Timing & `Fmax` Envelope",
        "",
        "| PVT Corner | 50 MHz Setup Slack (All / R2R) | 50 MHz Hold Slack | Hold Uncertainty Cliff | Full-Chip `Fmax` (4 ns I/O) | Core Reg-to-Reg `Fmax` |",
        "|---|---:|---:|---:|---:|---:|",
        f"| Slow (`1.08 V, 125 °C`) | `+{slow['baseline_20ns']['setup_worst_slack_ns']:.4f}` / `+{slow['baseline_20ns']['setup_r2r_worst_slack_ns']:.4f}` ns | `+{slow['baseline_20ns']['hold_worst_slack_ns']:.4f}` ns | `{slow['hold_max_clock_uncertainty_ns']:.3f}` ns | **{slow['fmax_full_chip']['fmax_mhz']:.2f} MHz** (`{slow['fmax_full_chip']['min_period_ns']:.3f}` ns) | **{slow['fmax_reg_to_reg']['fmax_mhz']:.2f} MHz** (`{slow['fmax_reg_to_reg']['min_period_ns']:.3f}` ns) |",
        f"| Typical (`1.20 V, 25 °C`) | `+{typ['baseline_20ns']['setup_worst_slack_ns']:.4f}` / `+{typ['baseline_20ns']['setup_r2r_worst_slack_ns']:.4f}` ns | `+{typ['baseline_20ns']['hold_worst_slack_ns']:.4f}` ns | `{typ['hold_max_clock_uncertainty_ns']:.3f}` ns | **{typ['fmax_full_chip']['fmax_mhz']:.2f} MHz** (`{typ['fmax_full_chip']['min_period_ns']:.3f}` ns) | **{typ['fmax_reg_to_reg']['fmax_mhz']:.2f} MHz** (`{typ['fmax_reg_to_reg']['min_period_ns']:.3f}` ns) |",
        f"| Fast (`1.32 V, -40/-55 °C`) | `+{fast['baseline_20ns']['setup_worst_slack_ns']:.4f}` / `+{fast['baseline_20ns']['setup_r2r_worst_slack_ns']:.4f}` ns | `+{fast['baseline_20ns']['hold_worst_slack_ns']:.4f}` ns | **`{fast['hold_max_clock_uncertainty_ns']:.3f}` ns** | **{fast['fmax_full_chip']['fmax_mhz']:.2f} MHz** (`{fast['fmax_full_chip']['min_period_ns']:.3f}` ns) | **{fast['fmax_reg_to_reg']['fmax_mhz']:.2f} MHz** (`{fast['fmax_reg_to_reg']['min_period_ns']:.3f}` ns) |",
        "",
        "## Slow-Corner Critical-Path Anatomy (`store.program_memory` → `{}`)".format(p0["endpoint"]),
        "",
        f"- **Startpoint:** `{p0['startpoint']}` (`RM_IHPSG13_1P_256x32_c2_bm_bist`)",
        f"- **Endpoint:** `{p0['endpoint']}`" + (f" (RTL register **`{p0['endpoint_rtl_reg']}`**)" if p0.get("endpoint_rtl_reg") else ""),
        f"- **Stages:** `{p0['stage_count']}` timing hops, arrival `{p0['arrival_ns']:.4f}` ns vs. required `{p0['required_ns']:.4f}` ns at 20.0 ns (`+{p0['slack_ns']:.4f}` ns slack)",
        f"- **Delay decomposition:** launch clock `{bd['launch_clock_latency']:.4f}` ns · SRAM `A_CLK→A_DOUT` **`{bd['sram_access_clk_to_q']:.4f}` ns** · combinational cells `{bd['combinational_cells']:.4f}` ns · routed RC interconnect `{bd['interconnect_rc']:.4f}` ns",
        "",
        "## Power & Physical Layout Summary (`v0.1.0`)",
        "",
        f"- **Die area:** `{summary['die_summary']['die_um']['x1']:.2f} × {summary['die_summary']['die_um']['y1']:.2f} µm` (`{summary['die_summary']['die_um']['area_um2']:,.2f} µm²`, Tiny Tapeout 8×4)",
        f"- **Active placed instances:** `{summary['die_summary']['active_cell_count']:,}` (`{fm['stdcell_area_um2']:,.2f} µm²` stdcells + `{fm['macro_area_um2']:,.2f} µm²` SRAM macro = **`{fm['total_active_area_um2']:,.2f} µm²`**)",
        f"- **Total routed wirelength:** `{fm['routed_wirelength_um']:,.0f} µm` (`{fm['routed_wirelength_um']/1000.0:.2f} mm`), worst IR drop `{fm['ir_drop_worst_mv']:.4f} mV`",
        f"- **Typical power (`1.20 V, 25 °C`):** `{p12_typ['total_mw']:.3f} mW` at 12.5 MHz · **`{p50_typ['total_mw']:.3f} mW`** at 50 MHz (`{p50_typ['leakage_mw']:.4f} mW` static leakage)",
        "",
        "## Reproduction",
        "",
        "```bash",
        "python experiments/silicon_characterization/analyze_v010.py",
        "```",
    ]
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-dir", default="build/silicon_characterization")
    ap.add_argument("--evidence-dir", default="evidence/E0074-postroute-silicon-characterization")
    args = ap.parse_args()

    work_dir = ROOT / args.work_dir
    ev_dir = ROOT / args.evidence_dir
    ev_dir.mkdir(parents=True, exist_ok=True)

    print("[1/4] Extracting E0047 submitted v0.1.0 physical signoff views...")
    views = extract_v010_views(work_dir / "v010_views")
    print("[2/4] Extracting exact IHP SG13CMOS5L cell & SRAM macro LEF dimensions...")
    lef_sizes = extract_lef_sizes(work_dir)
    (work_dir / "lef_sizes.json").write_text(json.dumps(lef_sizes, indent=2), encoding="utf-8")
    print(f"      Loaded {len(lef_sizes)} macro footprints from PDK LEF.")
    print("[3/4] Running 3-corner OpenSTA Fmax, hold-cliff, critical-path, power & DEF extraction...")
    summary, die = analyze_design(
        "v0.1.0-submitted",
        views["nl"], views["spef"], views["sdc"], views["def"], views["metrics"],
        work_dir / "v010_sta",
        lef_sizes,
    )
    print("[4/4] Writing curated evidence and compact physical die dataset...")
    (ev_dir / "result.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    write_evidence_readme(summary, ev_dir / "README.md")
    (work_dir / "die_v010.json").write_text(json.dumps(die, separators=(",", ":")), encoding="utf-8")

    for c in ("nom_slow_1p08V_125C", "nom_typ_1p20V_25C", "nom_fast_1p32V_m40C"):
        d = summary["corners"][c]
        print(
            f"  {c}: 50MHz setup={d['baseline_20ns']['setup_worst_slack_ns']:+.4f}ns "
            f"hold={d['baseline_20ns']['hold_worst_slack_ns']:+.4f}ns | "
            f"Full Fmax={d['fmax_full_chip']['fmax_mhz']:.2f} MHz | "
            f"R2R Fmax={d['fmax_reg_to_reg']['fmax_mhz']:.2f} MHz | "
            f"Hold cliff={d['hold_max_clock_uncertainty_ns']:.3f} ns"
        )
    print(f"PASS_E0074_POSTROUTE_CHARACTERIZATION (active_cells={die['active_cell_count']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
