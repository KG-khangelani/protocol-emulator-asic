# SPDX-License-Identifier: Apache-2.0
"""Test a one-shot arrival window or two parallel exact-time decoders on v1."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.protocol_pack.run import ROOT, digest, fresh_output, run_cmd
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from experiments.token_stream.hdl import compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import certificate, exact, proof, stimulus

EVIDENCE = {key: ROOT / "evidence" / folder / "result.json" for key, folder in
            (("window", "E0105-arrival-windows"), ("exact", "E0106-exact-arrival"))}
BENCH = proof.HERE / "arrival.sv"


def sources():
    paths = ["docs/specs/arrival.md", "tools/production_sram.py", "tools/assembler.py",
             "tools/od128_sim.py", "tools/event_program.py", "experiments/protocol_pack/run.py",
             "evidence/E0049-review-council/panel-c/selector_orders.py", "experiments/token_stream/hdl.py",
             "experiments/subset_frontier/proof.py", "experiments/four_op/proof.py"]
    paths.extend("experiments/resident_io/"+p+".py" for p in
                 ("build", "certificates", "firmware", "formal", "traces", "serial"))
    paths += ["experiments/arrival/"+name for name in
              ("firmware.py", "certificate.py", "decode.py", "exact.py", "run.py",
               "proof.py", "rules.sv", "stimulus.py", "arrival.sv")]
    return {name: digest(ROOT / name) for name in sorted(paths)}


def parse(lines, trials, tables, manifest, decode=stimulus.interpret):
    """Accept one ordered, complete record for every bank including negative controls."""
    lanes, clocks = manifest["lanes"], manifest["clocks"]
    check([s for s in lines if s.startswith("CHECKED")] ==
          [f"CHECKED {lanes} {len(trials)} {clocks}"], "incomplete simulation")
    rows = [tuple(map(int, s.split()[1:])) for s in lines if s.startswith("READ")]
    check(len(rows) == lanes*len(trials), "wrong number of captures")
    captures = {}
    for i, trial in enumerate(trials):
        data = rows[i*lanes:(i+1)*lanes]
        check(all(len(row) == 5 and row[:2] == (i, j) for j, row in enumerate(data)), "wrong capture ID")
        readings = [list(row[2:]) for row in data]
        decoded = decode(trial, readings, tables)
        check(decoded == manifest["cases"][trial.name]["expected"], "decoder disagrees")
        captures[trial.name] = dict(raw_pc_gpio_oe=readings, decoded=decoded)
    return dict(clocks=clocks, engine_edges=clocks*lanes, captures=captures)


def hardware(out, production, pdk, top, model, trials, tables, decode=stimulus.interpret):
    checks = proof.run(out)
    build = compile_system(out, production, pdk, None, BENCH, top)
    backends = {}
    for mode, backend in (("short", "verilated"), ("long", "verilated"),
                          ("short", "icarus"), ("short", "gates")):
        path = out / (mode+".txt")
        label = backend+"-"+mode
        identity = model[mode]["input_sha256"]
        check(digest(path) == identity, "stimulus changed")
        cmd = [str(out / backend)] if backend == "verilated" else ["vvp", str(out / backend)]
        run_cmd(cmd+[f"+stream={path}"], out, label, 3600)
        lines = (out / (label+".log")).read_text(encoding="utf-8").splitlines()
        measured = parse(lines, trials[mode], tables, model[mode], decode)
        check(digest(path) == identity, "changed during replay")
        backends[label] = measured
        if mode == "short":
            check(measured == backends["verilated-short"], "terminal observations differ")
        print(label, measured["clocks"], measured["engine_edges"], flush=True)
    return dict(proofs=checks, build=build, backends=backends)


def run(directory, mode, *, pdk=None, compare=False):
    production, bound = verify(), sources()
    out = fresh_output(directory)
    images = stimulus.programs(mode)
    write_examples(out / "firmware", images)
    schedules = {key: certificate.certify(p) for key, p in images.items()}
    mutations = {key: certificate.mutations(p) for key, p in images.items()}
    model, trials, tables = stimulus.prepare(out, mode, images)
    result = dict(schema="arrival-"+mode+"-v1", production=production, inputs=bound,
                  programs={k: p.summary() for k, p in images.items()}, schedules=schedules,
                  mutations=mutations, model=model)
    if mode == "exact":
        result["uniqueness"] = exact.certificate()
    print(mode, "short", model["short"]["clocks"], "long", model["long"]["clocks"], flush=True)
    if pdk:
        top = "arrival_one" if mode == "window" else "arrival_many"
        result["digital"] = hardware(out, production, pdk, top, model, trials, tables)
    result["status"] = "PASS_ARRIVAL_"+mode.upper()+("_DIGITAL" if pdk else "_MODEL")
    check(production == verify() and bound == sources(), "input drift")
    if compare:
        expected = json.loads(EVIDENCE[mode].read_bytes())
        for key, row in result.items():
            if key != "status" or pdk:
                check(json_bytes(row) == json_bytes(expected[key]), mode+" mismatch in "+key)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mode", choices=tuple(EVIDENCE), required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, args.mode, pdk=args.pdk_root, compare=args.compare)
