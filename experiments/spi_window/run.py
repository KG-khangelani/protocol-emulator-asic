# SPDX-License-Identifier: Apache-2.0
"""Compare exact SPI transitions and requester sampling on one failure policy."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from experiments.four_op.programs import spi
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from experiments.spi_aperture import proof as links, strict_bound
from experiments.spi_deadline import run as deadline
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import firmware, hdl, limit, peer, proof, public
from .graph import Graph

EVIDENCE = ROOT / "evidence/E0112-spi-window/result.json"
EXTENDED = ("legacy", "wide", "one_guard", "overrun", "triple", "unchecked")
BOUNDS = {"exact": (15, 16), "four": (15, 22), "adaptive": (15, 23), "compact": (15, 21),
          "omitted": (15, 23), "wide": (7, 81), "triple": (15, 17)}
PRIMARY = ("exact", "compact", "four", "adaptive", "triple", "wide")
COVERS = ("four", "adaptive", "triple", "wide")


def sources():
    paths = [ROOT / "docs/specs/spi-window.md", hdl.OLD, hdl.TRIM, hdl.REPAIR, deadline.EVIDENCE,
             ROOT / "experiments/trimmed/engine.py", ROOT / "experiments/four_op/route.py"]
    paths += [proof.HERE / n for n in ("firmware.py", "graph.py", "peer.py", "limit.py",
                                       "proof.py", "shadow.sv", "public.py", "hdl.py", "run.py")]
    return {**deadline.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in paths}}


def collection(out=None):
    programs = dict(exact=spi(), four=firmware.four(), adaptive=firmware.production(),
                    compact=firmware.seven(), omitted=firmware.production(omitted=True),
                    initial=firmware.seven(initial=True))
    if out is not None:
        write_examples(out / "firmware", {n: programs[n] for n in programs if n in PRIMARY})
    images = {k: p.image for k, p in programs.items()}
    images.update(legacy=firmware.polling(32, 0), wide=firmware.polling(),
                  one_guard=firmware.polling(32, 1), overrun=firmware.polling(40),
                  triple=firmware.triple(), unchecked=firmware.triple(unchecked=True))
    graphs = {k: Graph(v, extended=k in EXTENDED) for k, v in images.items()}
    return images, graphs


def examine(key, img, g):
    row = dict(words=len(g.words), binary_sha256=img["binary_sha256"],
               implementation="E0072-extension" if g.extended else "v1",
               safety=peer.safety(g), **g.record())
    if key in BOUNDS:
        clock = BOUNDS[key]
        row["success"] = peer.transfer(g, clock, clock, exact=key in ("triple", "exact"))
        check(row["safety"]["high_cs"] <= 4 and
              all(row["safety"]["stationary_"+p]["halt"] <= 93 for p in "01"),
              "recovery bound "+key)
    return row


def controls(records):
    cases = {k: v["public"] for k, v in records.items()}
    for key in (*BOUNDS, "legacy"):
        hist = cases[key]["historical"]
        lo, hi = (7, 66) if key == "legacy" else BOUNDS[key]
        check(hist["fixed_ticks_delivered"] == list(range(lo, min(hi, 68)+1)) and
              hist["uneven"] == ("delivered" if key in ("legacy", "wide") else "stall"),
              "fixed or uneven "+key)
    check(cases["initial"] == dict(rejected="late_release", final_off=9), "release control")
    check(len(cases["omitted"]["erased_low"]["done"]) == 13 and
          all(not cases[n]["erased_low"]["done"] for n in ("four", "adaptive", "compact")),
          "erased phase sensitivity")
    check(cases["unchecked"]["no_final_fall"]["done"] and
          cases["triple"]["no_final_fall"]["stall"] and
          all(not r["no_final_fall"]["done"] for k, r in cases.items()
              if k != "unchecked" and "no_final_fall" in r), "final edge sensitivity")
    old, repaired = cases["legacy"], cases["wide"]
    check(old["after_rise"]["release"] == 7 and old["boundary"]["first_timeout"]["off"] == 8
          and old["boundary"]["short_high"]["halt"] == 130
          and old["boundary"]["no_deselect"]["halt"] == 127, "legacy deadlines")
    check(old["last_fall"]["early_done"] and old["last_fall"]["early_halt"]
          and old["last_fall"]["rx"] == 0x69 and old["last_fall"]["valid"] == 1
          and repaired["last_fall"]["retry"] == "delivered" and repaired["last_fall"]["rx"] == 0x96,
          "lost false completion")
    check(cases["one_guard"]["boundary"]["exhausted"]["off"] == 7 and
          cases["overrun"]["boundary"]["park"]["halt"] == 96 and
          repaired["boundary"]["park"]["halt"] == 94 and
          [repaired["boundary"][n] for n in ("6", "81", "82")] == ["miso_aperture", "delivered", "stall"],
          "recovery controls")
    check(records["four"]["success"]["byte_schedule_pairs"] == 2**64, "four-class coverage")


def model(out, images, graphs):
    records = {}
    for name, image in images.items():
        graph = graphs[name]
        row = examine(name, image, graph)
        trace, row["public"] = public.probes(name, image, graph, BOUNDS.get(name))
        row["trace"] = public.store(out, name, trace)
        records[name] = row
        print(name, row["states"], "states", row["trace"]["edges"], "public edges", flush=True)
    controls(records)
    return records


def formal(out, images, graphs):
    jobs = {}
    for k in images:
        jobs[k] = proof.prove(out, k, images[k], graphs[k])
    jobs["trimmed"] = proof.prove(out, "trimmed", images["four"], graphs["four"], trimmed=True)
    for k in COVERS:
        jobs[k+"_witness"] = proof.prove(out, k, images[k], graphs[k], mode="cover")
    jobs["bad_transition"] = proof.prove(out, "four", images["four"], graphs["four"], "bmc", mutant=True)
    return dict(graphs=jobs, address=deadline.proof.lemmas(out), pins=links.links(out),
                noninterference=strict_bound.prove(out))


def audit(report):
    """Replay the finite proof and bind each controller to its induction and gate record."""
    images, graphs = collection()
    records = report["model"]
    digital = report["digital"]
    jobs = digital["checks"]["graphs"]
    builds = digital["build"]["alternatives"]
    check(set(records) == set(images) and report["lower"] == limit.certificate(),
          "changed programme or bound")
    controls(records)
    for k, g in graphs.items():
        expected = examine(k, images[k], g)
        check({n: records[k][n] for n in expected} == expected, "graph drift "+k)
        label = "extension" if g.extended else "v1"
        implementation = (builds[label]["engine"] if g.extended else
                          report["production"]["source_sha256"]["m1_engine.v"])
        table = sha256(proof.graph_table(g).encode("ascii")).hexdigest()
        for job in [k] + ([k+"_witness"] if k in COVERS else []) + (["trimmed"] if k == "four" else []):
            r = jobs[job]
            check(r["status"] == "PASS" and r["mode"] == ("cover" if job.endswith("_witness") else "prove")
                  and r["engine_sha256"] == (builds["four"]["engine"] if job == "trimmed" else implementation)
                  and r["binary_sha256"] == expected["binary_sha256"] and r["table_sha256"] == table
                  and all(r[n] == v for n, v in g.record().items()), "proof binding "+job)
            if r["mode"] == "cover":
                check(len(r["reached_steps"]) == 3, "missing example "+job)
    check(jobs["bad_transition"]["status"] == "FAIL" and jobs["bad_transition"]["counterexample_step"] == 3,
          "missing bad graph control")
    normal = {k: r["trace"]["edges"] for k, r in records.items() if k not in EXTENDED}
    extra = {k: records[k]["trace"]["edges"] for k in EXTENDED}
    subset = {k: normal[k] for k in ("exact", "four")}
    for key, expected in (("gates", normal), ("extension_gates", extra), ("four_gates", subset)):
        check(digital["backends"][key] == expected, "gate binding "+key)
    for label, path, key in (("extension", hdl.REPAIR, "extended"), ("four", hdl.TRIM, "four-address")):
        arch = json.loads(path.read_bytes())["routes"][key]
        identity = (json.loads(hdl.OLD.read_bytes())["variants"][hdl.KEY]["m1_engine_sha256"]
                    if label == "extension" else arch["engine_sha256"])
        check(builds[label] == dict(engine=identity, netlist=arch["files"]["nl_v"]),
              "wrong route "+label)


def run(directory, *, pdk=None, extended=None, four=None, compare=False):
    check(bool(pdk) == bool(extended) == bool(four), "provide PDK and both comparison netlists together")
    production, bound = verify(), sources()
    out = fresh_output(directory)
    images, graphs = collection(out)
    records = model(out, images, graphs)
    result = dict(schema="spi-window-v1", production=production, inputs=bound, lower=limit.certificate(),
                  model=records)
    if pdk:
        verified = hdl.cores(out, production)
        build = hdl.build(out, pdk, production, extended, four, verified)
        replays = hdl.play(out, {n: r["trace"] for n, r in records.items()}, EXTENDED)
        result["digital"] = dict(build=build, backends=replays, checks=formal(out, images, graphs))
    result["status"] = "PASS_SPI_WINDOW_DIGITAL" if pdk else "PASS_SPI_WINDOW_MODEL"
    check(production == verify() and bound == sources(), "changed inputs")
    if pdk:
        audit(result)
    if compare:
        previous = json.loads(EVIDENCE.read_bytes())
        for k, v in result.items():
            if k != "status" or pdk:
                check(json_bytes(v) == json_bytes(previous[k]), "E0112 mismatch in "+k)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--extended", type=Path, help="E0096 extended netlist")
    cli.add_argument("--four", type=Path, help="E0108 four-address netlist")
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, pdk=args.pdk_root, extended=args.extended, four=args.four, compare=args.compare)
