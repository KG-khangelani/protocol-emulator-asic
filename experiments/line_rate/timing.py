# SPDX-License-Identifier: Apache-2.0
"""Test a hypothetical 60 MHz clock on a copy of the retained E0047 extraction."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess

from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import E47, E75, REFERENCE, ZIP_DIGEST
from experiments.silicon_characterization import analyze_v010 as sta
from tools.assembler import json_bytes
from tools.production_sram import verify


def script(corner):
    return f"""read_liberty {corner['stdcell_lib']}
read_liberty {corner['sram_lib']}
read_verilog chip.nl.v
link_design tt_um_khangelani_protocol_emulator
read_spef chip.nom.spef
read_sdc chip-60.sdc
report_worst_slack -max -digits 6
report_worst_slack -min -digits 6
# Restrict only these path reports to execution mode. The two above
# retain every operating mode in the archived constraints.
set_case_analysis 1 [get_ports {{rst_n ena}}]
set_case_analysis 0 [get_ports {{ui_in*}}]
foreach kind {{max min}} {{
 puts "=== $kind out"
 report_checks -path_delay $kind -from [all_registers] -to [get_ports {{uio_out[1]}}] -digits 6
 puts "=== $kind oe"
 report_checks -path_delay $kind -from [all_registers] -to [get_ports {{uio_oe[1]}}] -digits 6
 puts "=== $kind in"
 report_checks -path_delay $kind -from [get_ports {{uio_in[1]}}] -to [all_registers] -digits 6
}}
"""


def parse(text):
    def number(body, expression):
        values = re.findall(expression, body, re.M)
        check(len(values) == 1, "missing or ambiguous timing field " + expression)
        return float(values[0])

    check("Warning:" not in text and "Error:" not in text, "OpenSTA diagnostic")
    base = {k: number(text, rf"^worst slack {k} ([-0-9.]+)$") for k in ("min", "max")}
    paths = {}
    for part in text.split("=== ")[1:]:
        key, body = part.split("\n", 1)
        kind, port = key.split()
        pin = f"uio_{port}[1]"
        first, last = ("uio_in[1]", "_7340_") if port == "in" else (
            "_7230_" if port == "out" else "_7238_", pin)
        check(f"Startpoint: {first} " in body and f"Endpoint: {last} " in body, "unexpected feedback path")
        check(key not in paths, "repeated feedback path")
        arrival = number(body, r"^ +([0-9.]+) +data arrival time$")
        slack = number(body, r"^ +([-0-9.]+) +slack \((?:MET|VIOLATED)\)$")
        paths[key] = dict(arrival=arrival, slack=slack, start=first, end=last)
    check(len(paths) == 6, "missing port paths")

    def outgoing(mode, worst):
        return worst(paths[mode + " " + p]["arrival"] for p in ("out", "oe"))

    # For the constrained input slew the setup boundary permits a change
    # 4 ns + setup slack after clock. The hold boundary is 4 ns - hold slack.
    high = 4 + paths["max in"]["slack"] - outgoing("max", max)
    low = 4 - paths["min in"]["slack"] - outgoing("min", min)
    check(min(base.values()) > 0 and high > 0 and low <= 0, "modelled timing requirement failed")
    return dict(full_setup_ns=base["max"], full_hold_ns=base["min"],
                pad_allowance_max_ns=round(high, 6), pad_allowance_min_ns=round(low, 6), paths=paths)


def measure(directory):
    original = verify()
    check(digest(E47) == ZIP_DIGEST, "unknown G4 package")
    out = fresh_output(directory)
    views = sta.extract_v010_views(out)
    hashes = {k: digest(views[v]) for k, v in (("nl_v", "nl"), ("spef", "spef"), ("def", "def"), ("sdc", "sdc"))}
    check(hashes == json.loads(E75.read_bytes())[REFERENCE]["inputs_sha256"], "unmatched extraction")
    constraints = views["sdc"].read_bytes()
    check(constraints.count(b"-period 20.0000") == 1 and
          b"set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {uio_in[1]}]" in constraints,
          "unknown timing contract")
    sdc = out / "chip-60.sdc"
    sdc.write_bytes(constraints.replace(b"-period 20.0000", b"-period 16.666666667"))
    net = views["nl"].read_text(encoding="utf-8")
    for ff, signal in (("_7340_", "input_sync.metastability_stage"), ("_7230_", "engine.gpio_value"),
                       ("_7238_", "engine.gpio_oe")):
        check(f".Q(\\{signal}[1] )" in net.split(f" {ff} (", 1)[1].split(");", 1)[0], "feedback mapping")
    report = dict(schema="scratch-readback-60-v1", inputs=hashes, constrained_copy=digest(sdc),
                  image=sta.LIBRELANE_IMAGE, pdk=sta.PDK_ROOT, corners={})
    for name, libs in sta.CORNERS.items():
        path = out / (name + ".tcl")
        path.write_text(script(libs), encoding="ascii", newline="\n")
        command = ["docker", "run", "--rm", "--network", "none",
                   "--mount", f"type=bind,source={out},target=/work,readonly",
                   "--mount", f"type=volume,source={sta.PDK_VOLUME},target=/pdk,readonly",
                   "-w", "/work", sta.LIBRELANE_IMAGE, "sta", "-no_init", "-exit", path.name]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=240)
        (out / (name + ".log")).write_bytes(result.stdout)
        check(result.returncode == 0, f"STA failure at {name}")
        row = parse(result.stdout.decode().replace("\r\n", "\n"))
        report["corners"][name] = row
        print(name, {k: v for k, v in row.items() if k != "paths"}, flush=True)
    check(original == verify(), "production drift")
    (out / "timing.json").write_bytes(json_bytes(report))
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    opts = cli.parse_args()
    measure(opts.out)
