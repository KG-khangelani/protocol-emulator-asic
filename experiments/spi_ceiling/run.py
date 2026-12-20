# SPDX-License-Identifier: Apache-2.0
"""Held-output SPI. Qualify an experimental image and retain a wider failure."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess

from experiments.protocol_pack.run import ROOT, digest, fresh_output, prepare_models, run_cmd
from experiments.resident_io.traces import check
from experiments.spi_aperture.run import BENCH, replay
from experiments.spi_deadline import proof as address
from experiments.spi_window import hdl, peer, public, proof as graph_proof, run as window
from experiments.spi_window.graph import Graph
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import firmware, limit, probes, proof

EVIDENCE = ROOT / "evidence/E0113-spi-ceiling/result.json"
MAXIMUM = {"hold": 87, "loose": 88}
LOCK = ROOT / "evidence/E0049-review-council/panel-c/selector_orders.py"
BACKENDS = ("icarus", "verilated", "gates")


def sources():
    paths = [ROOT / "docs/specs/spi-ceiling.md", window.EVIDENCE, LOCK]
    paths += [proof.HERE / n for n in ("firmware.py", "limit.py", "probes.py", "proof.py",
                                       "schedule.sv", "run.py")]
    return {**window.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in paths}}


def collection():
    images = {k: firmware.target(confirmed=(k == "hold")) for k in MAXIMUM}
    return images, {k: Graph(img, extended=True) for k, img in images.items()}


def examine(name, image, graph):
    widths = (7, MAXIMUM[name])
    classes = {0: "SET", 3: "LOOP", 4: "HALT", 5: "SHIFT_STEP", 6: "WAIT_PIN"}
    # The only serial word admitted here is a simultaneous TX0 send and sample.
    serial = [w for w in graph.words if w >> 29 == 5]
    check(serial == [0xb6400000]*8 and image["payloads"] == {"TX0": 165, "TX1": 0}, "serial cost")
    used = {classes[min(w >> 29, 6)] for w in graph.words}
    check(used == set(classes.values()) and len(graph.words) <= 128, "wrong program size")
    safety = peer.safety(graph)
    success = peer.transfer(graph, widths, widths)
    check(success["drive_public_offset"] == [3, 4] and success["setup_min"] == 3 and
          success["release_public_offset"] == [3, 4] and success["schedules"] == (widths[1]-6)**16,
          "held value or range")
    # transfer checks the old or new display on every low step, the
    # new display on every high step, and one send by synchronized age 2.
    halt = [safety["stationary_"+str(x)]["halt"] for x in (0, 1)]
    check(halt == ([93, 93] if name == "hold" else [95, 98]) and safety["high_cs"] == 4,
          "lost recovery distinction")
    return dict(words=len(graph.words), classes=sorted(used), binary_sha256=image["binary_sha256"],
                safety=safety, success=success, boot=probes.reboot(graph), **graph.record())


def model(out, images, graphs):
    records = {}
    for name, image in images.items():
        graph = graphs[name]
        row = examine(name, image, graph)
        trace, row["public"] = probes.sample(image, graph, row["safety"], MAXIMUM[name])
        row["trace"] = public.store(out, name, trace)
        records[name] = row
        print(name, row["states"], "states", row["trace"]["edges"], "public edges", flush=True)
    return records


def build(out, production, pdk, extended):
    route = hdl.cores(out, production)["extension"]
    lock = runpy.run_path(str(LOCK))
    cells = []
    for name, expected in lock["PDK_FILES"].items():
        path = pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / name
        lock["checked"](path.read_bytes(), expected, name)
        cells.append(str(path))
    models = prepare_models(out, production)
    common = ["-DFUNCTIONAL", "-DSYNTHESIS", f"-I{ROOT/'src'}"]
    common += [str(models / name) for name in sorted(production["model_sha256"])]
    rtl = [str(out / "council.v" if k == "m1_engine.v" else ROOT / "src" / k)
           for k in sorted(production["source_sha256"])]
    gate = extended.resolve()
    check(digest(gate) == route["netlist"], "wrong E0096 netlist")
    for label, src in (("icarus", rtl), ("gates", ["-DSIM", *cells, str(gate)])):
        run_cmd(["iverilog", "-g2012", "-s", "resident_pins", "-o", str(out / label),
                 *common, *src, str(BENCH)], out, "compile-"+label, 180)
    run_cmd(["verilator", "--binary", "--timing", "-j", "2", "--top-module", "resident_pins",
             "--Mdir", str(out / "obj"), "-o", str(out / "verilated"), "-Wno-TIMESCALEMOD",
             "-Wno-WIDTHEXPAND", "-Wno-WIDTHTRUNC", *common, *rtl, str(BENCH)], out, "compile-verilated", 300)
    check(digest(gate) == route["netlist"] and digest(out / "council.v") == route["engine"],
          "changed while compiling")
    return dict(route=route, cells=lock["PDK_FILES"], versions={
        cmd: subprocess.check_output([cmd, arg], stderr=subprocess.STDOUT, text=True).splitlines()[0]
        for cmd, arg in (("iverilog", "-V"), ("verilator", "--version"), ("sby", "--version"),
                         ("yosys", "-V"), ("btormc", "--version"), ("bitwuzla", "--version"))})


def formal(out, images, graphs):
    jobs = {k: graph_proof.prove(out, k, images[k], graphs[k]) for k in images}
    jobs["hold_witness"] = graph_proof.prove(out, "hold", images["hold"], graphs["hold"], mode="cover")
    return dict(graphs=jobs, rules=proof.lemmas(out), address=address.lemmas(out))


def audit(report):
    """Regenerate both graph and trace obligations before trusting any count."""
    images, graphs = collection()
    check(set(report["model"]) == set(images) and report["lower"] == limit.certificate(),
          "changed finite argument")
    digital = report["digital"]
    build_info, jobs = digital["build"], digital["checks"]
    prior = json.loads(window.EVIDENCE.read_bytes())
    route = prior["digital"]["build"]["alternatives"]["extension"]
    check(digital["core"] == "E0072" and build_info["route"] == route
          and build_info["cells"] == prior["digital"]["build"]["cells"]
          and jobs["address"] == prior["digital"]["checks"]["address"], "wrong route or address rules")
    engines = {"branch": route["engine"], "v1": report["production"]["source_sha256"]["m1_engine.v"]}
    for key, value in engines.items():
        rules = jobs["rules"][key]
        check({k: (r["engine_sha256"], r["mode"], r["status"]) for k, r in rules.items()} ==
              {"transition": (value, "prove", "PASS"), "inputs": (value, "prove", "PASS"),
               "cover": (value, "cover", "PASS"), "fault": (value, "bmc", "FAIL")}
              and rules["fault"]["counterexample_step"] == 4 and len(rules["cover"]["reached_steps"]) == 2,
              "control lemma "+key)
    edges = {}
    for k, graph in graphs.items():
        image = images[k]
        row = examine(k, image, graph)
        trace, row["public"] = probes.sample(image, graph, row["safety"], MAXIMUM[k])
        row["trace"] = trace.summary()
        check(row == report["model"][k], "program or stimulus drift "+k)
        edges[k] = row["trace"]["edges"]
        table = sha256(graph_proof.graph_table(graph).encode("ascii")).hexdigest()
        for job in ([k, k+"_witness"] if k == "hold" else [k]):
            r = jobs["graphs"][job]
            check(r["status"] == "PASS" and r["mode"] == ("prove" if job == k else "cover")
                  and r["engine_sha256"] == route["engine"] and r["table_sha256"] == table
                  and r["binary_sha256"] == image["binary_sha256"]
                  and all(r[n] == v for n, v in graph.record().items()), "graph proof "+job)
            if job != k:
                check(len(r["reached_steps"]) == 3, "missing positive trace")
    check(digital["backends"] == {k: edges for k in BACKENDS}, "different stimulus counts")


def run(directory, *, pdk=None, extended=None, compare=False):
    check(bool(pdk) == bool(extended), "provide both PDK and extended netlist")
    production, bound = verify(), sources()
    out = fresh_output(directory)
    images, graphs = collection()
    records = model(out, images, graphs)
    result = dict(schema="spi-ceiling-v1", production=production, inputs=bound,
                  lower=limit.certificate(), model=records)
    if pdk:
        info = build(out, production, pdk, extended)
        traces = {k: v["trace"] for k, v in records.items()}
        replayed = {k: replay(out, k, traces) for k in BACKENDS}
        result["digital"] = dict(core="E0072", build=info, backends=replayed,
                                 checks=formal(out, images, graphs))
        audit(result)
    result["status"] = "PASS_SPI_CEILING_DIGITAL" if pdk else "PASS_SPI_CEILING_MODEL"
    check(production == verify() and bound == sources(), "changed inputs")
    if compare:
        previous = json.loads(EVIDENCE.read_bytes())
        for k, v in result.items():
            if k != "status" or pdk:
                check(json_bytes(v) == json_bytes(previous[k]), "E0113 mismatch in "+k)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--extended", type=Path, help="E0096 extended netlist")
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, pdk=args.pdk_root, extended=args.extended, compare=args.compare)
