# SPDX-License-Identifier: Apache-2.0
"""Reread the final SDC, nominal SPEF and netlist directly in standalone OpenSTA."""
from __future__ import annotations

import re
import subprocess

from experiments.four_op.lockstep import MACRO
from experiments.protocol_pack.run import digest
from experiments.resident_io.traces import check
from experiments.routed_pareto import closures, run_routed_pareto as flow
from experiments.routed_pareto.audit_routes import CORNERS, FINAL, TOP, sha


def libraries(corner):
    io = dict(zip(CORNERS, ("fast_1p32V_3p6V_m40C", "slow_1p08V_3p0V_125C", "typ_1p2V_3p3V_25C")))
    tag = corner.removeprefix("nom_")
    sram = tag.replace("_m40C", "_m55C")
    base = flow.PDK_BASE+"/ihp-sg13cmos5l/libs.ref/sg13cmos5l_"
    return [base+suffix for suffix in (f"stdcell/lib/sg13cmos5l_stdcell_{tag}.lib",
                                       f"io/lib/sg13cmos5l_io_{io[corner]}.lib",
                                       f"sram/lib/{MACRO}_{sram}.lib")]


def script(corner):
    return "\n".join("read_liberty "+path for path in libraries(corner))+f"""
read_verilog /final/{FINAL["nl_v"]}
link_design {TOP}
read_sdc /final/{FINAL["sdc"]}
read_spef /final/{FINAL["spef"]}
report_worst_slack -max -digits 6
report_worst_slack -min -digits 6
report_check_types -max_slew -max_capacitance -max_fanout -digits 6
puts "A_MEN"
report_check_types -net [get_nets -of_objects [get_pins store.program_memory/A_MEN]] -max_slew -digits 6
"""


def collect(folder, data):
    run = folder / "src/runs/routed"
    final = run / "final"
    sta = closures.stage(run, "openroad-stapostpnr")
    hashes = {k: data["files"][k] for k in ("sdc", "spef", "nl_v")}
    cmd = ["docker", "run", "--rm", "-i", "--pull", "never", "--network", "none", "--cpus", "1",
           "--memory", "1250m", "--mount",
           f"type=volume,source={flow.PDK_VOLUME},target=/pdk,readonly", "--mount",
           f"type=bind,source={final},target=/final,readonly",
           flow.LIBRELANE_IMAGE, "sta", "-no_splash", "-exit", "/dev/stdin"]
    reports = {}
    for corner in CORNERS:
        log = (sta / corner / "sta.log").read_text(encoding="utf-8")
        check(re.findall(r"corner at '([^']+\.lib)'", log) == libraries(corner), "wrong timing libraries")
        query = script(corner).encode()
        out = subprocess.run(cmd, check=True, input=query, capture_output=True, timeout=150)
        check(not out.stderr, "standalone STA diagnostic")
        reports[corner] = dict(script=sha(query), report=out.stdout.decode())
    check(hashes == {k: digest(final / FINAL[k]) for k in hashes}, "changed STA files")
    slow = data["checks"]["paths"][CORNERS[1]]["setup"]
    endpoint = slow[2].split()[1]
    net = (final / FINAL["nl_v"]).read_text(encoding="utf-8")
    pattern = r"sg13cmos5l_dfrbpq_1\s+" + re.escape(endpoint) + r"\s+\([^;]*\);"
    cells = re.findall(pattern, net)
    check(len(cells) == (1 if endpoint.startswith("_") else 0), "unknown slow setup endpoint")
    return dict(inputs=hashes, reports=reports, slow_endpoint=cells)


def assess(data, row, *, require_men_pin=True):
    replay = data["timing"]
    check(replay["inputs"] == {k: row["files"][k] for k in ("sdc", "spef", "nl_v")} and
          set(replay["reports"]) == set(CORNERS), "STA input mismatch")
    summary = {}
    for corner, entry in replay["reports"].items():
        text = entry["report"]
        check(entry["script"] == sha(script(corner).encode()) and
              "Warning:" not in text and "Error:" not in text, "different STA procedure")
        measured = row["quality"]["corners"][corner]
        for label, side in (("setup", "max"), ("hold", "min")):
            match, = re.findall(rf"^worst slack {side} (-?\d+\.\d+)$", text, re.M)
            check(abs(float(match)-measured[label+"_ns"]) <= 1e-6, "STA slack mismatch")
        parts = text.split("\nA_MEN\n")
        check(len(parts) == 2 and re.findall(r"^max (.+)$", parts[0], re.M) ==
              ["slew", "fanout", "capacitance"], "missing electrical check")
        pins = re.findall(r"^(\S+)\s+([\d.]+)\s+([\d.]+)\s+(?:(-?[\d.]+)\s+)?\((VIOLATED|MET)\)$", text, re.M)
        check(len(pins) == 4 and (not require_men_pin or pins[-1][0] == "store.program_memory/A_MEN"),
              "wrong pin checks")
        extrema = {}
        for rule, (pin, limit, value, slack, verdict) in zip(("slew", "fanout", "cap", "men"), pins):
            check(bool(slack) or (rule == "fanout" and verdict == "VIOLATED"), "missing STA margin")
            margin = float(slack) if slack else float(limit)-float(value)
            check(abs(float(limit)-float(value)-margin) < 1.1e-6 and
                  (margin < 0) == (verdict == "VIOLATED"), "invalid limit comparison")
            if rule != "men":
                check((margin < 0) == bool(measured[rule]), "wrong electrical failure")
                if margin < 0:
                    expected = " ".join(f"{rule} {pin} {limit} {value} {slack} (VIOLATED)".split())
                    check(expected in row["pin_violations"][corner], "wrong worst violator")
            extrema[rule] = dict(pin=pin, headroom=margin)
        summary[corner] = extrema
    target = row["critical_paths"][CORNERS[1]]["setup"][1]
    cells = replay["slow_endpoint"]
    if target.startswith("_"):
        check(len(cells) == 1 and cells[0].split()[:2] == ["sg13cmos5l_dfrbpq_1", target], "wrong slow DFF")
        target, = re.findall(r"\.Q\(([^)]+)\)", cells[0])
        target = target.strip().removeprefix("\\")
    else:
        check(not cells, "unexpected endpoint flop")
    return dict(slow_setup_endpoint=target, electrical=summary)
