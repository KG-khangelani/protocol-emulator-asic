# SPDX-License-Identifier: Apache-2.0
"""Compile a public-pin bench with the frozen RTL and retained post-route inputs."""
from __future__ import annotations

import hashlib
import json
import runpy
import subprocess

from experiments.protocol_pack.run import (ROOT, DEFAULT_G4_ZIP, digest, prepare_models,
                                           read_bounded_netlist, run_cmd)
from experiments.resident_io.traces import check


def check_gpio(gpio):
    summary = json.loads((ROOT / "evidence/E0092-routed-controls/result.json").read_bytes())
    expected = summary["routes"]["buffered"]
    identity = digest(gpio)
    check(expected["quality"]["status"] == "PASS_MEASURED_CHECKS" and
          identity == expected["files"]["nl_v"], "unqualified GPIO comparison netlist")
    return identity


def compile_system(out, production, pdk, gpio, bench, top):
    lock = runpy.run_path(str(ROOT / "evidence/E0049-review-council/panel-c/selector_orders.py"))
    cells = []
    for name, sha in lock["PDK_FILES"].items():
        path = pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / name
        lock["checked"](path.read_bytes(), sha, name)
        cells.append(str(path))
    models = prepare_models(out, production)
    sram = [str(models / name) for name in sorted(production["model_sha256"])]
    raw = read_bounded_netlist(DEFAULT_G4_ZIP)
    check(hashlib.sha256(raw).hexdigest() == production["qualified_netlist_sha256"], "G4 netlist")
    netlist = out / "submitted.v"
    netlist.write_bytes(raw)
    rtl = [str(ROOT / "src" / name) for name in sorted(production["source_sha256"])]
    common = ["-DFUNCTIONAL", "-DSYNTHESIS", f"-I{ROOT/'src'}", *sram]
    tb = str(bench)
    builds = {"icarus": rtl, "gates": ["-DSIM", *cells, str(netlist)]}
    if gpio:
        check_gpio(gpio)
        builds["gpio5"] = ["-DSIM", *cells, str(gpio.resolve())]
    for label, src in builds.items():
        run_cmd(["iverilog", "-g2012", "-s", top, "-o", str(out / label),
                 *common, *src, tb], out, f"compile-{label}", 180)
    run_cmd(["verilator", "--binary", "--timing", "-j", "2", "--top-module", top,
             "--Mdir", str(out / "obj"), "-o", str(out / "verilated"), "-Wno-TIMESCALEMOD",
             "-Wno-WIDTHEXPAND", "-Wno-WIDTHTRUNC", *common, *rtl, tb], out, "compile-verilated", 300)
    return dict(cells=lock["PDK_FILES"], versions={
        cmd: subprocess.check_output([cmd, arg], stderr=subprocess.STDOUT, text=True).splitlines()[0]
        for cmd, arg in (("iverilog", "-V"), ("verilator", "--version"), ("sby", "--version"),
                         ("yosys", "-V"), ("btormc", "--version"), ("bitwuzla", "--version"))})
