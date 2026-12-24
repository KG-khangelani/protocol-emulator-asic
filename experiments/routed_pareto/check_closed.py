# SPDX-License-Identifier: Apache-2.0
"""Rescore a repaired route with the unchanged E0091 and E0095 oracles."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import runpy

from experiments.line_rate.run import MODES
from experiments.protocol_pack.run import ROOT, digest, fresh_output, prepare_models, run_cmd
from experiments.resident_io.build import examples
from experiments.resident_io.compare import comparison, council_image
from experiments.resident_io.firmware import HERE
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import run_routed_pareto as flow
from .audit_routes import E72, E91, FINAL, load, require
from .close import SEVEN, EXTENDED

E95 = ROOT / "evidence/E0095-manchester-pipeline/result.json"


def jobs(key, e91, e95):
    rates = {**e95["bytes"], "gpio": e95["frames"]["gpio"]}
    if key == EXTENDED:
        rates.update({k: e95["frames"][k] for k in ("compact", "slots")})
    return {"resident": e91["model"]["vectors"], "rate": rates}


def check_vectors(path, record):
    data = bytes.fromhex(path.read_text(encoding="ascii"))
    require(hashlib.sha256(data).hexdigest() == record["vectors_sha256"]
            and len(data) == 6*record["edges"], f"changed vector file {path.name}")
    return record["edges"]


def replay(folder, vectors, rates, pdk, destination):
    folder = flow.resolve_variant_dir(folder.name, folder)
    key = folder.name
    require(key in (SEVEN, EXTENDED), "expected seven or extended route")
    src = folder / "src"
    production, e91, e95 = verify(), load(E91), load(rates / "result.json")
    require(e91["production"] == e95["production"] == production, "wrong production inputs")
    require(e95["status"] == "PASS_LINE_RATE_DIGITAL", "need completed rate run")
    expected = load(E72)["variants"][key]["m1_engine_sha256"]
    require(digest(src / "m1_engine.v") == expected, "unknown engine")
    nl = src / "runs/routed/final" / FINAL["nl_v"]
    identity = digest(nl)
    label = "min7" if key == SEVEN else "council"
    out = fresh_output(destination)
    lock = runpy.run_path(str(ROOT / "evidence/E0049-review-council/panel-c/selector_orders.py"))
    cells = []
    for name, sha in lock["PDK_FILES"].items():
        path = pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / name
        lock["checked"](path.read_bytes(), sha, name)
        cells.append(str(path))
    models = prepare_models(out, production)
    sram = [str(models / name) for name in sorted(production["model_sha256"])]
    rtl = [str(src / "m1_engine.v") if name == "m1_engine.v" else str(ROOT / "src" / name)
           for name in sorted(production["source_sha256"])]
    gate = ["-DSIM", *cells, str(nl)]
    for name, top, sources, bench in (
            (label, "resident_pins", rtl, HERE / "pins.sv"),
            (label+"_gates", "resident_pins", gate, HERE / "pins.sv"),
            ("rate", "rate", gate, HERE.parent / "line_rate/rate.sv")):
        run_cmd(["iverilog", "-g2012", "-s", top, "-o", str(out / name), "-DFUNCTIONAL",
                 "-DSYNTHESIS", f"-I{ROOT/'src'}", *sram, *sources, str(bench)], out, "compile-"+name, 180)
    image = council_image(out) if key == EXTENDED else examples()["spi"].image
    summary = comparison(out, image, council=key == EXTENDED, routed=True)
    require(summary == e91["hardware"]["comparison"][label], "SPI comparison changed")
    print(label, "matched SPI", summary["cases"], summary["edges"], flush=True)
    checked = {}
    for group, records in jobs(key, e91, e95).items():
        is_rate = group == "rate"
        sim = out / ("rate" if is_rate else label+"_gates")
        checked[group] = {}
        for name, record in records.items():
            path = (rates if is_rate else vectors).resolve() / (name + ".hex")
            n = check_vectors(path, record)
            args = [f"+mode={MODES[record.get('feedback', 'none')]}"] if is_rate else []
            run_cmd(["vvp", str(sim), f"+vectors={path}", *args], out, name, 3000)
            marker = "PIN_EDGES" + (" " if is_rate else "=") + str(n)
            log = (out / (name + ".log")).read_text(encoding="utf-8").splitlines()
            require(log.count(marker) == 1 and check_vectors(path, record) == n, "incomplete " + name)
            checked[group][name] = n
            print(label, name, n, flush=True)
    result = dict(status="PASS_REPAIRED_GATE_REPLAY", engine=expected, netlist=identity,
                  cell_sha256=lock["PDK_FILES"], comparison=summary, checked=checked,
                  rate_result=digest(rates / "result.json"))
    require(verify() == production and digest(nl) == identity, "production or netlist drift")
    (out / "replay.json").write_bytes(json_bytes(result))
    print(result["status"], key, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="repaired variant folder")
    cli.add_argument("--vectors", type=Path, required=True, help="E0091 replay folder")
    cli.add_argument("--rates", type=Path, required=True, help="E0095 digital replay folder")
    cli.add_argument("--pdk-root", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    replay(args.folder, args.vectors, args.rates, args.pdk_root, args.out)
