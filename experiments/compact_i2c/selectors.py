# SPDX-License-Identifier: Apache-2.0
"""Every-clock public register readback for changes hidden by the ordinary status byte."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import subprocess

from experiments.dense_store import hdl as public, run as store
from experiments.dense_store.model import execute
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.timed_rows import hdl, model, rtl
from tools.assembler import json_bytes
from . import cases, replay, simulate

NAMES = ("write_read-00", "write_read-nack-read_address", "write_read-seam-37-199672",
         "write_read-deadline-late-38", "before", "warm", "before-3", "partial-3")


def inputs():
    files = (Path(__file__), Path(replay.__file__), Path(hdl.__file__), Path(model.__file__),
             Path(store.__file__), ROOT/"experiments/dense_store/model.py", ROOT/"tools/od128_sim.py",
             public.BENCH, store.LOCK)
    return dict(simulation=sha256(json_bytes(simulate.inputs())).hexdigest(),
                sources={p.relative_to(ROOT).as_posix(): digest(p) for p in files})


def vectors():
    """Expand the target feedback into pre-edge inputs and check every post-edge observation."""
    table = {c.name: c for c in cases.cases()}
    trace = model.Trace()
    hits = Counter()
    first = None
    for name in NAMES:
        case = table[name]
        trace.mark(name)
        execute(trace._tick, dict(steps=list(cases.loader(case))))
        rows = cases.simulate(case)
        i = 0
        for t in range(4, rows[-1]["t"]+1, 4):
            while rows[i+1]["t"] < t:
                i += 1
            before = rows[i]
            actual = trace.edge(before["bus"])
            if rows[i+1]["t"] == t:
                i += 1
            r = rows[i]
            state = ("RUN", "WAIT", "HALT", "FAULT").index(r["state"])
            status = 64*state + 32 + (r["pc"] & 31)
            check(actual == (status, r["out"], r["oe"], r["pc"], 128, 0, r["rx"], r["rx_valid"]),
                  ("edge and event models disagree", name, t))
            if before["pc"]+32 == r["pc"] and before["state"] == r["state"]:
                hits[str(before["pc"])] += 1
                if first is None:
                    first = len(trace.records)//11-1
    check(set(hits) == set(map(str, replay.ALIASES)), "missing full-PC witness")
    return trace, dict(hits), first


def bad_pc(trace, index, out=None):
    """Change only the full PC. The ordinary status, GPIO and inputs still match."""
    row = trace.records[index*11:(index+1)*11]
    changed = bytearray(row)
    changed[6] -= 32
    if out is not None:
        path = out/"wrong.hex"
        good = out/"selectors.hex"
        path.write_bytes(good.read_bytes()[:23*index]+changed.hex().encode("ascii")+b"\n")
    return f"edge {index} stimulus {row[:3].hex()} expected {changed[3:].hex()} got {row[3:].hex()}"


def experiment(*, out=None, pdk=None, netlist=None, qualified=None):
    source = inputs()
    trace, hits, first = vectors()
    summary = trace.summary()
    if out:
        trace.save(out/"selectors.hex")
    failure = bad_pc(trace, first, out)
    build = dict(versions=store.versions(), sources=rtl.identities())
    names = public.RTL
    if qualified:
        build.update(netlist=qualified, cells=public.cells())
        names = public.ALL
    counts = {n: dict(selectors=summary["edges"]) for n in names}
    negative = {n: failure for n in names if n != "verilator"}
    if out:
        check(hdl.build(out, pdk=pdk, netlist=netlist, qualified=qualified) == build, "different build")
        check(hdl.run(out, {"selectors": summary}, gates=bool(qualified)) == counts, "incomplete replay")
        for name in negative:
            job = subprocess.run(public.command(out, name, "wrong", first+1), cwd=ROOT,
                                 capture_output=True, text=True, timeout=240)
            message = job.stdout+job.stderr
            (out/("wrong-"+name+".log")).write_text(message, encoding="utf-8")
            check(job.returncode != 0 and failure in message, "did not detect the changed full PC")
        check(source == inputs(), "changed selector inputs")
    return dict(inputs=source, build=build, backends=counts, trace=summary,
                high_address_changes=hits, negative=negative)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--netlist", type=Path)
    cli.add_argument("--qualified")
    args = cli.parse_args()
    if any((args.pdk_root, args.netlist, args.qualified)) and not all(
            (args.pdk_root, args.netlist, args.qualified)):
        cli.error("gates need --pdk-root, --netlist and --qualified together")
    out = fresh_output(args.out)
    data = experiment(out=out, pdk=args.pdk_root, netlist=args.netlist, qualified=args.qualified)
    (out/"selectors.json").write_bytes(json_bytes(data))
    print("PASS", data["trace"]["edges"], "fully observed clocks")
