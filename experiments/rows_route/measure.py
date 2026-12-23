# SPDX-License-Identifier: Apache-2.0
"""Reconcile mapped and extracted device areas in one unit system."""
from __future__ import annotations

from collections import Counter
import re

from experiments.choice_route import area
from experiments.dense_route import price as dense
from experiments.resident_io.traces import check
from experiments.routed_pareto.closures import stage
from experiments.routed_pareto.route_records import unpack
from tools.assembler import json_bytes
from . import route


def router(folder):
    step = stage(folder / "src/runs/routed", "openroad-detailedrouting")
    text = (step / "openroad-detailedrouting.log").read_text(encoding="utf-8")
    return [s for s in text.splitlines() if s.startswith(("[WARNING ", "[ERROR ", "[INFO DRT-0194]",
                                                         "[INFO DRT-0195]", "[INFO DRT-0199]"))]


def iterations(lines, row):
    """Distinguish intermediate route violations from the external layout check."""
    warnings, counts = [], []
    pending = False
    for line in lines:
        if line.startswith("[WARNING "):
            warnings.append(line)
        elif line == "[INFO DRT-0194] Start detail routing.":
            check(not pending, "unfinished routing iteration")
            counts.append([])
        elif line.startswith("[INFO DRT-0195]"):
            m = re.fullmatch(r"\[INFO DRT-0195\] Start (\d+)(?:st|nd|rd|th) .+ iteration\.", line)
            check(counts and not pending and m and int(m[1]) == len(counts[-1]), "wrong DRT step")
            pending = True
        else:
            m = re.fullmatch(r"\[INFO DRT-0199\] +Number of violations = (\d+)\.", line)
            check(pending and m, "error or missing DRT count")
            counts[-1].append(int(m[1]))
            pending = False
    check(not pending and counts and all(v and v[-1] == 0 for v in counts) and
          row["quality"]["checks"]["route"] == row["quality"]["checks"]["klayout"] == 0,
          "incomplete or unclean layout")
    return dict(warnings=warnings, violations=counts)


def reference(folder, old):
    """Read the synthesis step inside the selected A2 run."""
    folder, _, design = route.dense.design(folder)
    check(folder.name == "seven" and old["sources"] == design["sources"] and
          old["files"]["nl_v"] == design["files"]["nl_v"], "wrong A2 mapping source")
    return dict(nl=design["files"]["nl_v"], synthesis=area.mapped(folder, route.dense), tables=area.tables())


def tally(row, data, mapping, tables):
    """Check physical cells by LEF dimensions and synthesis by Liberty area."""
    stats = mapping["stats"]
    design = stats["design"]
    logic = area.count_cells(design["num_cells_by_type"], row)
    devices = dict(data["checks"]["netgen"]["devices"][0])
    routed = area.count_cells(devices, row)
    lib, lef = tables[area.LIB], tables[area.LEF]
    register = {area.FF: row["ff"]}
    check(re.fullmatch("[0-9a-f]{64}", mapping["netlist"]) and
          stats["modules"] == {"\\"+area.TOP: design} and area.LIBRARY+area.LIB in stats["invocation"] and
          sum(logic.values())+1 == design["num_cells"] and area.total(logic, lib) == design["area"] and
          area.total(register, lib) == design["sequential_area"], "unconfirmed synthesis area")
    mapped, final, dff = (area.total(c, lef) for c in (logic, routed, register))
    check(abs(row["cells_um2"]-final) <= .05 and abs(row["sequential_um2"]-dff) <= .05 and
          sum(routed.values()) == row["standard_cells"], "LVS device and area mismatch")
    return dict(mapped_netlist=mapping["netlist"], mapped_cells=sum(logic.values()),
                mapped_liberty_um2=design["area"], mapped_lef_um2=mapped, routed_lef_um2=final,
                registers_um2=dff, mapped_other_um2=round(mapped-dff, 6), layout_growth_um2=round(final-mapped, 6))


def analyze(old, rows, records, winner):
    """Split the final difference into registers, other mapped cells and layout growth."""
    plain = records[route.KEY+"-plain"]
    ref = plain["reference"]
    prior = unpack(dense.E119 / (old["label"]+".json.gz"))
    check(ref["nl"] == old["files"]["nl_v"] == prior["files"]["nl_v"] and
          old["capture_sha256"] == dense.sha(json_bytes(prior)), "unmatched reference cells")
    tables = ref["tables"]
    area.verify_tables(tables)
    mapping = plain["synthesis"]
    check(all(ref["synthesis"]["stats"][k] == mapping["stats"][k] for k in ("creator", "invocation")),
          "different synthesis tools")
    control = tally(old, prior, ref["synthesis"], tables)
    original = area.count_cells(dict(plain["checks"]["netgen"]["devices"][0]), rows[route.KEY+"-plain"])
    trials = {}
    for label, data in records.items():
        check(data["synthesis"] == mapping, "different mapping on retry")
        updated = Counter(original)
        updated.update("sg13cmos5l_buf_"+str(edit["size"]) for edit in data["interconnect"]["edits"].values())
        updated["sg13cmos5l_antennanp"] += data["diodes"]-plain["diodes"]
        found = area.count_cells(dict(data["checks"]["netgen"]["devices"][0]), rows[label])
        check(updated == Counter(found), "unexplained physical device change")
        trials[label] = tally(rows[label], data, mapping, tables)
    fields = ("registers_um2", "mapped_other_um2", "layout_growth_um2")
    delta = {k: round(trials[winner][k]-control[k], 6) for k in fields}
    check(abs(sum(delta.values())-trials[winner]["routed_lef_um2"]+control["routed_lef_um2"]) <= 1e-6,
          "incomplete area accounting")
    return dict(reference=control, trials=trials, change=delta, pdk_files=area.PDK_FILES)
