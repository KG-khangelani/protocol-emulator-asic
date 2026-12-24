# SPDX-License-Identifier: Apache-2.0
"""Capture both dense layouts and independently reconcile the measured checks."""
from __future__ import annotations

import gzip
import json
import re

from experiments.four_op import price as reference
from experiments.held_route import physical as held
from experiments.protocol_pack.run import ROOT, digest
from experiments.resident_io.traces import check
from experiments.routed_pareto import closures
from experiments.routed_pareto.audit_routes import CORNERS, FINAL, fanout_components, load, sha
from experiments.routed_pareto.quality import metric
from experiments.routed_pareto.route_records import assess_route
from tools.assembler import json_bytes
from . import interconnect, reports, route


def collect(folder, plan, *, variant=route):
    """Authenticate the whole system. Only the generated five-file RTL set can vary."""
    folder, net, design = variant.design(folder)
    key = folder.name
    script, plugin, _ = variant.plan(key, plan)
    src = folder / "src"
    run = src / "runs/routed"
    for name in route.flow.PLUGIN_FILES:
        check(digest(folder / name) == digest(ROOT / name), "plugin drift "+name)
    check((folder / "tt_block_8x4_pgvdd.def").read_bytes() ==
          gzip.decompress(route.flow.TEMPLATE_DEF_GZ.read_bytes()), "wrong outline")
    command, lines = closures.receipt(folder, "lint")
    check(command == variant.lint_command(folder), "different lint invocation")
    resolved = load(run / "resolved.json")
    before, native, audit = closures.native_stage(run)
    stages = [before, native]
    sta = closures.stage(run, "openroad-stapostpnr")
    data = dict(engine=design["engine"], sources=design["sources"], variant=key, plan=plan,
                lint=lines, native=audit, config=load(src / "config_routed.json"),
                resolved={k: resolved[k] for k in closures.settings(key)},
                files={k: digest(run / "final" / name) for k, name in FINAL.items()},
                metrics=(run / "final/metrics.json").read_bytes().decode(),
                reports={k: (sta / k / "checks.rpt").read_bytes().decode() for k in CORNERS},
                power={}, buffers=[], repair={})
    for name in ("openroad-generatepdn", "project-checksrampower", "openroad-irdropreport"):
        log = (closures.stage(run, name) / (name+".log")).read_bytes().decode()
        data["power"][name] = [line for line in log.splitlines() if "PSM-0040]" in line or "[ERROR" in line]
    if script:
        added = closures.stage(run, "experiment-pinbuffers")
        check(load(native / "state_out.json")["odb"] == load(added / "state_in.json")["odb"],
              "repair bypassed the native checkpoint")
        stages.append(added)
        for name, body in (("pin_buffers.tcl", script), ("pin_repair.py", plugin)):
            check((folder / name).read_bytes() == body.encode(), "repair drift "+name)
            data["repair"][name] = sha(body.encode())
        log = (added / "experiment-pinbuffers.log").read_bytes().decode()
        data["buffers"] = [line for line in log.splitlines() if line.startswith("RELIEF ")]
    else:
        check(not list(run.glob("*-experiment-pinbuffers")), "unrequested repair")
    data["steps"] = [int(p.name.split("-")[0]) for p in stages]
    nl = net.read_bytes().decode()
    data["fanout"] = fanout_components(nl, data["reports"][CORNERS[0]])
    data["diodes"] = len(re.findall(r"^ +sg13cmos5l_antennanp ", nl, re.M))
    data["loads"] = [line.strip() for line in nl.splitlines() if re.search(r"\bclkload\d+\b", line)]
    data["slacks"] = {k: {f"{stat}.{side}": (sta / k / f"{stat}.{side}.rpt").read_bytes().decode()
                          for stat in held.REPORTS for side in held.PATHS.values()} for k in CORNERS}
    data["annotations"] = {k: (sta / k / "filter_unannotated.log").read_bytes().decode() for k in CORNERS}
    logs = {"global": closures.stage(run, "openroad-repairantennas") /
            "1-openroad-diodeinsertion/openroad-diodeinsertion.log",
            "detailed": closures.stage(run, "openroad-detailedrouting") / "openroad-detailedrouting.log"}
    data["antennas"] = {
        k: [line for line in p.read_bytes().decode().splitlines()
            if line.startswith(("[INFO GRT-0012]", "[INFO GRT-0015]", "[INFO ANT-0001]", "[INFO ANT-0002]"))]
        for k, p in logs.items()}
    data["checks"] = reports.collect(run, data["files"])
    data["interconnect"] = interconnect.collect(native / (reports.TOP+".def"), run / "final" / FINAL["def"])
    check(variant.design(folder)[2] == design and data["files"]["nl_v"] == design["files"]["nl_v"],
          "changed layout")
    return data


def assess(data, *, variant=route):
    kind, plan = data["variant"], data["plan"]
    hashes = variant.identities(kind)
    check(data["sources"] == hashes, "wrong dense sources")
    check(len(data["lint"]) == 3 and data["lint"][0].startswith("- V e r i l a t i o n   R e p o r t: Verilator ")
          and data["lint"][1].startswith("- Verilator: Built from ") and
          data["lint"][2].startswith("- Verilator: Walltime "), "missing lint receipt")
    check(json_bytes(data["resolved"]) == json_bytes(closures.settings(kind)), "wrong resolved settings")
    audit = data["native"]
    reference.check_stage(audit, data["steps"][:2], [], "plain")
    check(len({c["buffer"] for c in audit["connections"]}) == 9 and
          len({c["new_net"] for c in audit["connections"]}) == 9 and
          all(c["original_net"] != c["new_net"] for c in audit["connections"]), "incomplete native audit")
    script, plugin, count = variant.plan(kind, plan)
    check(data["steps"] == ([38, 39, 40] if script else [38, 39]) and
          data["buffers"] == (variant.REPAIRS[kind, plan][1] if script else []), "wrong repair loads or order")
    for step in ("project-checksrampower", "openroad-irdropreport"):
        check(not any("[ERROR" in line for line in data["power"][step]), "unresolved rail issue")
    row = assess_route(data, kind, hashes["m1_engine.v"], baseline="original",
                       script=script, plugin=plugin, count=count)
    check(min(row["cells_um2"], row["wire_um"], row["ff"]) > 0 and
          all(re.fullmatch("[0-9a-f]{64}", v) for v in row["files"].values()), "invalid physical measurement")
    raw = json.loads(data["metrics"])
    other = ("design__public_pin_power__violations", "timing__drv__floating__nets",
             "timing__drv__floating__pins", "design__lvs_device_difference__count",
             "design__lvs_net_difference__count", "design__lvs_property_fail__count",
             "design__lvs_unmatched_device__count", "design__lvs_unmatched_net__count",
             "design__lvs_unmatched_pin__count")
    check(all(metric(raw, name) == 0 for name in other), "unresolved net, public pin or LVS problem")
    for corner in CORNERS:
        check(re.search(r"check_setup -verbose -unconstrained_endpoints -multiple_clock -no_clock "
                        r"-no_input_delay -loops -generated_clocks\n=+\s*\Z", data["reports"][corner]),
              "unresolved clock or constraint diagnostic")
    drivers = {line.split()[1].split("/")[0] for pins in row["pin_violations"].values()
               for line in pins if line.startswith("fanout ")}
    check(set(data["fanout"]) == drivers and len(drivers) == row["quality"]["worst"]["fanout"],
          "unexplained fanout")
    diodes = data["interconnect"]["antenna_nets"]
    for entry in data["fanout"].values():
        loads = entry["loads"]
        check(len(loads) == 9 and {k for k, v in loads.items() if v == "antennanp"} ==
              {k for k, n in diodes.items() if n == entry["net"]}, "unconfirmed antenna load")
    row.update(variant=kind, plan=plan, sources=hashes, id=variant.rtl.IDS[kind],
               engine_sha256=data["engine"], native_odb=audit["after_odb_sha256"],
               diode_insertions=held.cross_check(data, row), open_clock_loads=len(data["loads"]),
               sequential_um2=metric(raw, "design__instance__area__class:sequential_cell", count=False),
               standard_cells=metric(raw, "design__instance__count__stdcell"),
               **reports.evaluate(data["checks"], row, raw), **interconnect.evaluate(data))
    return row
