# SPDX-License-Identifier: Apache-2.0
"""Reconcile the post-native DEF with the final signal and clock nets."""
from __future__ import annotations

import re

from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import sha
from tools.assembler import json_bytes
from . import route


def read(path):
    text = path.read_bytes().decode()
    check("UNITS DISTANCE MICRONS 1000 ;" in text, "unexpected DEF units")
    parts = text.split("\nCOMPONENTS ")[1].split("\nEND COMPONENTS")[0]
    cells = {name: (cell, int(x), int(y)) for name, cell, x, y in re.findall(
        r"^ +\- (\S+) (\S+) .*?(?:PLACED|FIXED) \( (\d+) (\d+) \)", parts, re.M)}
    check(int(parts.split()[0]) == len(cells), "incomplete component list")
    diodes = {n for n, (c, _, _) in cells.items() if c == "sg13cmos5l_antennanp"}
    logic = {n: c for n, (c, _, _) in cells.items()
             if n not in diodes and not c.startswith(("sg13cmos5l_decap_", "sg13cmos5l_fill_"))}
    body = text.split("\nNETS ")[1].split("\nEND NETS")[0]
    nets, removed = {}, {}
    for name, connections, use in re.findall(r" - (\S+) ([^;]*?) \+ USE (SIGNAL|CLOCK)", body):
        pins = []
        for instance, pin in re.findall(r"\( (\S+) (\S+) \)", connections):
            if instance in diodes:
                check(pin == "A" and instance not in removed, "unexpected diode connection")
                removed[instance] = name
            else:
                check(instance in logic or instance == "PIN", "unknown DEF component")
                pins.append(instance+"/"+pin)
        check(name not in nets and len(set(pins)) == len(pins), "duplicate connection")
        nets[name] = (use, sorted(pins))
    check(len(nets) == int(body.split()[0]) and removed.keys() == diodes, "incomplete DEF nets")
    return logic, cells, nets, removed


def long_nets(cells, nets):
    """Rounded half-perimeter in micrometres, using the placed instance origins."""
    result = {}
    for name, (use, pins) in nets.items():
        instances = [pin.split("/")[0] for pin in pins]
        if use != "SIGNAL" or len(pins) != 9 or {"PIN", "store.program_memory"} & set(instances):
            continue
        coordinates = [cells[n][1:] for n in instances]
        span = sum(max(v)-min(v) for v in zip(*coordinates))
        if round(span/1000) >= 400:
            result[name] = span
    return result


def collect(native, final):
    logic, cells, nets, diodes = read(native)
    active, placed, actual, added = read(final)
    check(not diodes and logic.items() <= active.items(), "changed post-native logic")
    before = sha(json_bytes(dict(logic=logic, nets=nets)))
    spans = long_nets(cells, nets)
    edits = {}
    for name in sorted(active.keys()-logic.keys()):
        cell = active.pop(name)
        check(re.fullmatch(r"relief_\d+", name) and re.fullmatch(r"sg13cmos5l_buf_[48]", cell),
              "unexpected post-native cell")
        source, = [n for n, (_, pins) in actual.items() if name+"/A" in pins]
        target, = [n for n, (_, pins) in actual.items() if name+"/X" in pins]
        check(source in nets and target not in nets and actual[source][0] == actual[target][0] == "SIGNAL",
              "unrecognized inserted branch")
        _, loads = actual.pop(target)
        loads.remove(name+"/X")
        edits[target] = dict(buffer=name, source=source, sinks=loads, size=int(cell[-1]),
                             legal_xy=list(placed[name][1:]))
        old = actual[source][1]
        old.remove(name+"/A")
        old.extend(loads)
        old.sort()
    check(actual == nets and active == logic, "buffer collapse did not restore the original DEF")
    return dict(before=before, collapsed=sha(json_bytes(dict(logic=active, nets=actual))),
                original_cells=len(logic), clocks=sum(use == "CLOCK" for use, _ in nets.values()),
                nets=len(nets), long_nets=spans, edits=edits, antenna_nets=added)


def evaluate(data):
    record, audit = data["interconnect"], data["native"]
    check(re.fullmatch("[0-9a-f]{64}", record["before"]) and record["before"] == record["collapsed"] and
          record["original_cells"] == audit["original_instances"]+9 and record["nets"] > record["clocks"] > 0,
          "unconfirmed final connectivity")
    actual = record["edits"]
    check(len(actual) == len(data["buffers"]) and len(record["antenna_nets"]) == data["diodes"],
          "wrong number of buffers or antenna diodes")
    sources = set()
    for line in data["buffers"]:
        _, index, _, _, size, *pins = line.replace("{", "").replace("}", "").split()
        nets = [name for name, entry in actual.items() if sorted(pins) == entry["sinks"]]
        check(len(nets) == 1 and nets[0].startswith("relieved_"+index), "missing final buffer branch")
        edit = actual[nets[0]]
        check(edit["buffer"].startswith("relief_"+index) and edit["size"] == int(size) and
              len(edit["legal_xy"]) == 2 and all(type(n) is int and n > 0 for n in edit["legal_xy"]),
              "different final buffer")
        if not pins[0].startswith("store."):
            sources.add(edit["source"])
    if (data["variant"], data["plan"]) == ("full", "branches"):
        check(len(sources) == len(route.LONG) and sources == set(record["long_nets"]) and
              all(round(n/1000) >= 400 for n in record["long_nets"].values()), "uncovered long branch")
    return dict(clock_nets=record["clocks"], clock_and_signal_nets=record["nets"],
                native_connectivity_sha256=record["before"], long_branches=len(record["long_nets"]))
