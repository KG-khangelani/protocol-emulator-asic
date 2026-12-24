# SPDX-License-Identifier: Apache-2.0
"""Direct SAT obligations from arbitrary synchronous reset on the held layout."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from experiments.four_op import lockstep as sat
from experiments.protocol_pack.run import digest, fresh_output
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import TOP, sha
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import qualify, route


def inventory(retained):
    """The trimmed four-class design plus all 25 loop bits, with no tied gate DFFs."""
    base = sat.expected_relation("trim-four", retained=retained)
    loop = {"engine.loop_active"} | {f"engine.loop_{field}[{i}]"
                                     for field in ("start", "end", "remaining") for i in range(8)}
    paired = sorted(set(base["paired"]) | loop)
    extra = base["rtl_only"]
    check(len(paired) == 334, "wrong held state count")
    return dict(paired=paired, rtl_only=extra, reset_zero=True,
                zero=dict(gate=[], gold=list(range(len(paired), len(paired)+len(extra)))))


def match(gold, gate):
    """Use RTL-visible names, including both loop addresses. Require a bijection."""
    def aliases(bits):
        names = {n: q for q, group in bits.items() for n in group}
        check(len(names) == sum(map(len, bits.values())), "ambiguous Q alias")
        return names

    rtl, mapped = aliases(gold), aliases(gate)
    relation = inventory({"engine.phase_active", "engine.phase_prepared"} & rtl.keys())
    shared = relation["paired"]
    watches = {}
    for key, bits, names, ordered in (("gate", gate, mapped, shared),
                                      ("gold", gold, rtl, shared+relation["rtl_only"])):
        check(set(ordered) <= names.keys(), "missing Q alias "+key)
        watches[key] = [names[n] for n in ordered]
        check(len(watches[key]) == len(bits) and set(watches[key]) == set(bits), "unwatched Q bit "+key)
    return watches, relation


def validate(result, ids):
    """Check the correspondence, both SAT programs and each solver transcript offline."""
    check(ids["netlist_sha256"] != ids["mutant_sha256"] and
          all(re.fullmatch("[a-f0-9]{64}", h) for h in ids.values()), "invalid direct inputs")
    relation = inventory(result["relation"]["rtl_only"])
    sizes = dict(gate=len(relation["paired"]), gold=len(relation["paired"])+len(relation["rtl_only"]))
    bench = sat.miter({k: range(n) for k, n in sizes.items()}, relation)
    jobs = {}
    for name in sat.obligations(relation):
        job = result["jobs"][name]
        check(re.fullmatch("[a-f0-9]{64}", job["log_sha256"]), "invalid direct log hash")
        fields = sat.inspect_job(name, job["transcript"], relation)
        jobs[name] = dict(log_sha256=job["log_sha256"], transcript=job["transcript"], **fields)
    expected = dict(status="PASS_RESET_LOCKSTEP", variant=route.NAME, **ids, relation=relation, jobs=jobs,
                    miter_sha256=sha(bench.encode()),
                    scripts={k: sha(sat.solve_script(k, relation).encode()) for k in ("gate", "mutant")})
    check(json_bytes(result) == json_bytes(expected), "inconsistent direct comparison")
    return dict(status=expected["status"], state_bits=sizes, zero_bits={k: len(v) for k, v in relation["zero"].items()},
                public_outputs=24, sram_inputs=sum(sat.OUTPUTS.values())-24, shared_read_data=32,
                mutant_differences=jobs["control"]["differences"])


def run(folder, destination, models):
    production = verify()
    folder, net, design = qualify.design(folder)
    models = qualify.base.literal(models)
    cells = qualify.base.literal(models / "cells.v")
    out = fresh_output(qualify.base.literal(destination))
    cell_hash = digest(cells)
    qualify.base.eq.make_single_gate_mutant(net, out / "mutant.v")
    mutant_hash = digest(out / "mutant.v")
    check(mutant_hash == digest(qualify.base.literal(models / "mutant.v")) != design["files"]["nl_v"],
          "different inversion control")
    sat.yosys(out, "prepare", sat.prepare(folder, net, cells))

    def read(name):
        return json.loads((out / ("state-"+name+".json")).read_bytes())["modules"][TOP]

    for stem in ("gate", "mutant"):
        gold, gate = read("gold"), read(stem)
        watches, pairing = match(sat.state(gold), sat.state(gate))
        if stem == "gate":
            relation = pairing
        check(pairing == relation, "mutation changed the proof relation")
        modules = dict(gold=sat.instrument(gold, watches["gold"]), gate=sat.instrument(gate, watches["gate"]))
        (out / (stem+".json")).write_bytes(json.dumps(dict(modules=modules)).encode())
        (out / (stem+"-pair.v")).write_bytes(sat.miter(watches, relation).encode())
        print(stem, {k: len(v) for k, v in watches.items()}, flush=True)
        sat.yosys(out, stem, sat.solve_script(stem, relation))
    check(verify() == production and qualify.design(folder)[2] == design and cell_hash == digest(cells)
          and digest(out / "mutant.v") == mutant_hash == digest(models / "mutant.v")
          and digest(out / "gate-pair.v") == digest(out / "mutant-pair.v"), "direct inputs changed")
    ids = dict(engine_sha256=design["engine"], netlist_sha256=design["files"]["nl_v"],
               model_sha256=cell_hash, mutant_sha256=mutant_hash, production_profile=production["profile_sha256"])
    result = dict(status="PASS_RESET_LOCKSTEP", variant=route.NAME, **ids, relation=relation,
                  miter_sha256=digest(out / "gate-pair.v"),
                  scripts={k: digest(out / (k+".ys")) for k in ("gate", "mutant")},
                  jobs={k: sat.receipt(out / (k+".txt"), k, relation) for k in sat.obligations(relation)})
    print(validate(result, ids), flush=True)
    (out / "lockstep.json").write_bytes(json_bytes(result))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--models", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    run(args.folder, args.out, args.models)
