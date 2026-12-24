# SPDX-License-Identifier: Apache-2.0
"""Build isolated tops in a fresh directory and check public rows on each backend."""
from __future__ import annotations

from hashlib import sha256
import json
import runpy
import subprocess

from experiments.protocol_pack.run import ROOT, digest, prepare_models, run_cmd
from experiments.resident_io.traces import check
from tools.production_sram import verify
from . import rtl

BENCH = rtl.HERE / "public.sv"
ORDER = ROOT / "evidence/E0049-review-council/panel-c/selector_orders.py"
ROUTES = ROOT / "evidence/E0119-dense-route/result.json"
RTL = ("icarus", "verilator")
ALL = (*RTL, "gates")


def cells():
    return runpy.run_path(str(ORDER))["PDK_FILES"]


def netlist_id(kind):
    report = json.loads(ROUTES.read_bytes())
    check(report["status"] == "PASS_DENSE_ROUTES", "incomplete physical evidence")
    row = report["routes"][report["selected"][kind]]
    check(row["sources"] == rtl.identities(kind), "different routed sources")
    return row["files"]["nl_v"]


def versions():
    return {cmd: subprocess.check_output([cmd, flag], stderr=subprocess.STDOUT, text=True).splitlines()[0]
            for cmd, flag in (("iverilog", "-V"), ("vvp", "-V"), ("verilator", "--version"))}


def build(out, kind, *, pdk=None, netlist=None, mutation=None):
    """Compile RTL, optionally also the identified E0119 functional netlist."""
    check(bool(pdk) == bool(netlist) and not (netlist and mutation), "incomplete gate inputs")
    production = verify()
    data = rtl.sources(kind)
    if mutation:
        mutation(data)
    for name, code in data.items():
        (out / name).write_bytes(code)
    models = prepare_models(out, production)
    common = ["-DFUNCTIONAL", "-DSYNTHESIS", f"-I{out}",
              *(str(models / n) for n in sorted(production["model_sha256"]))]
    top = "dense_public"
    libs = [str(out / n) for n in sorted(data)]
    targets = {"icarus": libs}
    if netlist:
        check(digest(netlist) == netlist_id(kind), "unrecognized gate netlist")
        files = []
        for n, sha in cells().items():
            lib = pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / n
            check(digest(lib) == sha, "gate library mismatch")
            files.append(str(lib))
        targets["gates"] = ["-DSIM", *files, str(netlist.resolve())]
    for name, src in targets.items():
        run_cmd(["iverilog", "-g2012", "-s", top, "-o", str(out / name),
                 *common, *src, str(BENCH)], out, "build-"+name, 180)
    run_cmd(["verilator", "--binary", "--timing", "-j", "2", "--top-module", top,
             "--Mdir", str(out / "obj"), "-o", str(out / "verilator"), "-Wno-TIMESCALEMOD",
             "-Wno-WIDTHEXPAND", "-Wno-WIDTHTRUNC", *common, *libs, str(BENCH)],
            out, "build-verilator", 360)
    check(all((out / n).read_bytes() == raw for n, raw in data.items()), "changed RTL while building")
    result = dict(versions=versions(), sources={n: digest(out / n) for n in data})
    if netlist:
        check(digest(netlist) == netlist_id(kind), "changed gate file")
        result.update(cells=cells(), netlist=digest(netlist))
    return result


def inspect(path, row):
    raw = path.read_bytes()
    check(len(raw) == row["edges"]*23 and sha256(bytes.fromhex(raw.decode("ascii"))).hexdigest()
          == row["vectors_sha256"], "trace changed")


def command(out, name, key, edges):
    return (["vvp"] if name != "verilator" else []) + [str(out / name), f"+vectors={out / (key+'.hex')}",
                                                      f"+expected={edges}"]


def run(out, traces, *, gates=False):
    results = {}
    for name in (ALL if gates else RTL):
        counts = {}
        for key, trace in traces.items():
            inspect(out / (key+".hex"), trace)
            label, edges = name+"-"+key, trace["edges"]
            print("checking", out.name, label, edges, flush=True)
            task = run_cmd(command(out, name, key, edges), out, label, 5400)
            tokens = (out / (label+".log")).read_text(encoding="utf-8").splitlines()
            check(task["status"] == "PASS_COMMAND" and
                  [s for s in tokens if s.startswith("DENSE PUBLIC")] == ["DENSE PUBLIC edges="+str(edges)],
                  "incomplete public replay")
            inspect(out / (key+".hex"), trace)
            counts[key] = edges
        results[name] = counts
    return results
