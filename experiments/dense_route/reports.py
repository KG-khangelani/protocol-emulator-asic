# SPDX-License-Identifier: Apache-2.0
"""Check DRC, LVS and the actual path endpoints in addition to aggregate metrics."""
from __future__ import annotations

import re
from xml.etree import ElementTree

from experiments.four_op.lockstep import MACRO
from experiments.protocol_pack.run import ROOT, digest
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import CORNERS, TOP, load, sha
from experiments.routed_pareto.closures import stage
from experiments.routed_pareto.quality import metric
from tools.assembler import json_bytes
from . import route

# The E0114 KLayout main deck, including total. Recommendations were disabled.
RULES = "76407c89f9cd38f0d0a97ed4270c60abbe0c9a320d22f879a9de179b74b38c8b"
VERDICT = "Final result: Circuits match uniquely."
PATHS = {"hold": "min", "setup": "max"}
PINS = {"ena", "clk", "rst_n", "VGND", "VPWR"} | {
    f"{bus}[{i}]" for bus in ("ui_in", "uo_out", "uio_in", "uio_out", "uio_oe") for i in range(8)}


def first_path(path):
    """Retain just the first reported path of this delay type."""
    lines = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if (line.startswith(("Startpoint: ", "Endpoint: ", "Path Type: ")) or " Corner " in line or
                    ("store.program_memory/A_" in line and "A_CLK" not in line)):
                lines.append(line.strip())
            if "slack (" in line:
                return lines + [line.strip()]
    raise ValueError("no path in "+str(path))


def collect(run, files):
    """Read only verified workspace paths named by the flow's own step inputs."""
    def handoff(path):
        prefix = "/workspace/"+run.relative_to(ROOT).as_posix()+"/"
        check(path.startswith(prefix), "unexpected step input")
        return digest(route.literal(run / path.removeprefix(prefix)))

    sta = stage(run, "openroad-stapostpnr")
    drc = stage(run, "klayout-drc")
    ext = stage(run, "magic-spiceextraction")
    lvs = stage(run, "netgen-lvs")
    timing, layout, extraction, circuits = (load(p / "state_in.json") for p in (sta, drc, ext, lvs))
    check(timing["nl"] == circuits["nl"] and timing["pnl"] == circuits["pnl"] and
          extraction["def"] == layout["def"] == timing["def"] and list(timing["spef"]) == ["nom_*"],
          "unmatched analysis inputs")
    paths = dict(nl_v=timing["nl"], sdc=timing["sdc"], spef=timing["spef"]["nom_*"],
                 gds=layout["gds"], **{"def": extraction["def"]})
    check({k: handoff(v) for k, v in paths.items()} == files, "wrong final files")
    drc_args = (drc / "COMMANDS").read_text(encoding="utf-8").splitlines()[0].split()
    deck = route.flow.PDK_BASE+"/ihp-sg13cmos5l/libs.tech/klayout/tech/drc/ihp-sg13cmos5l.drc"
    check({deck, "input="+layout["gds"], "topcell="+TOP, "no_recommended=true", "run_mode=deep"}
          <= set(drc_args), "unexpected DRC invocation")
    xml = ElementTree.parse(drc / "reports/drc.klayout.lyrdb")
    check(xml.findtext("cells/cell/name") == TOP and xml.find("items") is not None and
          len(xml.find("items")) == 0, "unclean KLayout database")
    check(load(ext / "config.json")["MAGIC_EXT_USE_GDS"] is False and
          "> def read "+extraction["def"]+" " in (ext / "magic-spiceextraction.log").read_text(encoding="utf-8"),
          "changed Magic extraction")
    script = (lvs / "lvs_script.lvs").read_text(encoding="utf-8")
    check("readnet spice "+circuits["spice"]+"]" in script and
          "readnet verilog "+circuits["pnl"]+" $circuit2" in script, "unmatched LVS inputs")
    report = (lvs / "reports/lvs.netgen.rpt").read_text(encoding="utf-8").strip().splitlines()
    check("Cell pin lists are equivalent." in report and report[-1] == ".", "incomplete LVS report")
    return dict(klayout=load(drc / "reports/drc.klayout.json"), gds=files["gds"], extracted_def=files["def"],
                powered=handoff(circuits["pnl"]), spice=handoff(circuits["spice"]),
                netgen=load(lvs / "reports/lvs.netgen.json")[-1], verdict=report[-2],
                paths={c: {k: first_path(sta / c / (v+".rpt")) for k, v in PATHS.items()} for c in CORNERS})


def evaluate(record, row, raw):
    rules, top = record["klayout"], record["netgen"]
    check(sha(json_bytes(sorted(rules))) == RULES and all(type(v) is int and v == 0 for v in rules.values())
          and row["quality"]["checks"]["klayout"] == 0 and record["gds"] == row["files"]["gds"],
          "missing or failed KLayout rule")
    check(record["verdict"] == VERDICT and record["extracted_def"] == row["files"]["def"] and
          all(re.fullmatch("[a-f0-9]{64}", record[k]) for k in ("spice", "powered")) and
          record["spice"] != record["powered"], "inconsistent extraction")
    check(top["name"] == [TOP, TOP] and top["badnets"] == top["badelements"] == [] and
          all(len(top[k]) == 2 and top[k][0] == top[k][1] for k in ("pins", "devices", "nets")) and
          len(top["pins"][0]) == len(PINS) and set(top["pins"][0]) == PINS and top["nets"][0] > 0 and
          row["quality"]["checks"]["lvs"] == 0, "unconfirmed LVS match")
    devices = dict(top["devices"][0])
    check(len(devices) == len(top["devices"][0]) and all(type(v) is int and v > 0 for v in devices.values())
          and devices[MACRO] == metric(raw, "design__instance__count__class:macro") == 1 and
          devices["sg13cmos5l_dfrbpq_1"] == row["ff"], "wrong top-level device counts")
    paths, memory = {}, {}
    check(set(record["paths"]) == set(CORNERS), "missing path corner")
    for corner, reports in record["paths"].items():
        paths[corner], memory[corner] = {}, {}
        for side, limit in PATHS.items():
            header, start, end, kind, *pins, slack = reports[side]
            value = row["quality"]["corners"][corner][side+"_ns"]
            check(f" {corner} Corner " in header and start.startswith("Startpoint: ") and
                  end.startswith("Endpoint: ") and kind == "Path Type: "+limit and
                  slack.endswith("slack (MET)") and abs(float(slack.split()[0])-value) <= 1e-6,
                  "inconsistent critical path")
            paths[corner][side] = [start.split()[1], end.split()[1]]
            check(len(pins) == paths[corner][side].count("store.program_memory") and
                  all(s.endswith("("+MACRO+")") for s in pins), "missing SRAM path endpoint")
            memory[corner][side] = [line.split("store.program_memory/")[1].split()[0] for line in pins]
    return dict(klayout_rules=len(rules)-1, lvs_pins=len(PINS), lvs_devices=sum(devices.values()),
                lvs_nets=top["nets"][0], critical_paths=paths, critical_memory_pins=memory)
