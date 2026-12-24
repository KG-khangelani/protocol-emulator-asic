# SPDX-License-Identifier: Apache-2.0
"""Run checked public vectors on two RTL simulators and the G4 gate netlist."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess

from experiments.protocol_pack.run import (DEFAULT_G4_ZIP, ROOT, prepare_models,
                                          read_bounded_netlist, run_cmd)
from .firmware import HERE
from .traces import Trace, check


VARIANTS = {"min7": "minimal_complete_7op", "gpio5": "gpio_only_5op_floor",
            "council": "council_non_abort_waitpin"}


def build(out: Path, production: dict, pdk: Path, routed: Path | None = None) -> dict:
    from experiments.isa_pareto.run_pareto import make_variant_engine
    lock = runpy.run_path(str(ROOT / "evidence/E0049-review-council/panel-c/selector_orders.py"))
    cells = []
    for name, digest in lock["PDK_FILES"].items():
        path = pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / name
        lock["checked"](path.read_bytes(), digest, name)
        cells.append(str(path))
    models = prepare_models(out, production)
    sram = [str(models / name) for name in sorted(production["model_sha256"])]
    raw = read_bounded_netlist(DEFAULT_G4_ZIP)
    check(hashlib.sha256(raw).hexdigest() == production["qualified_netlist_sha256"],
          "submitted netlist mismatch")
    netlist = out / "submitted.v"
    netlist.write_bytes(raw)
    rtl = [str(ROOT / "src" / name) for name in sorted(production["source_sha256"])]
    common = ["-DFUNCTIONAL", "-DSYNTHESIS", f"-I{ROOT/'src'}", *sram]
    top = str(HERE / "pins.sv")
    designs = {"icarus": rtl, "gates": ["-DSIM", *cells, str(netlist)]}
    variants = {}
    mapped = json.loads((ROOT / "evidence/E0072-isa-pareto-ablation/pareto_report.json").read_bytes())
    placed = json.loads((ROOT / "evidence/E0075-routed-cmos5l-pareto/gl_verification.json").read_bytes())
    engine = ROOT / "src/m1_engine.v"
    for label, key in VARIANTS.items():
        code = make_variant_engine(engine.read_text(encoding="utf-8"), key).encode()
        sha = mapped["variants"][key]["m1_engine_sha256"]
        check(hashlib.sha256(code).hexdigest() == sha, f"{label} RTL differs from E0072")
        variants[label] = dict(engine_sha256=sha)
        variant = out / (label + ".v")
        variant.write_bytes(code)
        designs[label] = [str(variant) if p == str(engine) else p for p in rtl]
        if routed is not None and label != "gpio5":
            path = routed.resolve() / (key + ".v")
            digest = placed["variants"][key]["routed_netlist_sha256"]
            check(hashlib.sha256(path.read_bytes()).hexdigest() == digest, f"{label} differs from E0075")
            variants[label]["routed_sha256"] = digest
            designs[label+"_gates"] = ["-DSIM", *cells, str(path)]
    for label, sources in designs.items():
        run_cmd(["iverilog", "-g2012", "-s", "resident_pins", "-o", str(out / label),
                 *common, *sources, top], out, "compile-" + label, 180)
    run_cmd(["verilator", "--binary", "--timing", "-j", "4", "--top-module", "resident_pins",
             "--Mdir", str(out / "obj"), "-o", str(out / "verilated"), "-Wno-TIMESCALEMOD",
             *common, *rtl, top], out, "compile-verilator", 300)
    return dict(cell_sha256=lock["PDK_FILES"], variants=variants,
                versions={tool: subprocess.check_output([tool, flag], stderr=subprocess.STDOUT,
                                                         text=True).splitlines()[0]
                          for tool, flag in (("iverilog", "-V"), ("verilator", "--version"))})


def replay(out: Path, label: str, trace: Trace, *, pairs=False, routed=False) -> dict:
    vectors = out / f"{label}.hex"
    trace.write(vectors)
    result = trace.summary()
    result["backends"] = []
    backends = ["verilated", "icarus", "gates", "min7"]
    if routed:
        backends.append("min7_gates")
    if label in ("events", "uart"):
        backends.append("gpio5")
    for backend in (["verilated"] if pairs else backends):
        binary = str(out / backend)
        cmd = [binary] if backend == "verilated" else ["vvp", binary]
        name = f"{backend}-{label}"
        run_cmd(cmd + [f"+vectors={vectors}"] + (["+pairs"] if pairs else []),
                out, name, 1800, dict(os.environ))
        messages = (out / f"{name}.log").read_text(encoding="utf-8").splitlines()
        check(messages.count(f"PIN_EDGES={result['edges']}") == 1, f"truncated {name}")
        if pairs:
            check(messages.count("BYTE_PAIRS=65536") == 1, "missing exhaustive sweep")
            check(messages.count("WIDTH_SCHEDULES=65536") == 1, "missing interval sweep")
            result["byte_pairs"] = 65536
            result["width_schedules"] = 65536
        result["backends"].append(backend)
        print(f"{name} passed", flush=True)
    return result
