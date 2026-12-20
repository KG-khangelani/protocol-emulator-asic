# SPDX-License-Identifier: Apache-2.0
"""Check the four- and five-engine clocks on the same public stimulus."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from experiments.arrival import certificate as binary, exact, proof as local
from experiments.arrival.decode import layout
from experiments.arrival.stimulus import boot_rows
from experiments.eight_pins import run as prior
from experiments.protocol_pack.run import ROOT, digest, fresh_output, run_cmd
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from experiments.single_tick import bound, campaign
from experiments.single_tick.campaign import Trial
from experiments.token_stream.hdl import compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import certificate, decode, firmware

EVIDENCE = ROOT / "evidence/E0111-four-capture/result.json"
# Three physically identical phase copies are used in both readouts.
LANES = (*decode.FOUR, *decode.FIVE[3:])
N = len(LANES)
CASES = dict(
    short=[Trial("first", 0), Trial("skew", 17, skew=1), Trial("phase-wrap", 63),
           Trial("before", 1085), Trial("after", 1086), Trial("miss", 59846),
           Trial("hit", 59846, 4), Trial("repeat", 59846, second=62065)],
    long=[Trial("last", 49_999_999, deadline=decode.READ_TICK),
          Trial("last-gap", 49_974_331, deadline=decode.READ_TICK),
          Trial("four", 119695, 4, deadline=decode.READ_TICK),
          Trial("five", 119695, 5, deadline=decode.READ_TICK),
          Trial("absent", 0, 0, deadline=decode.READ_TICK)])


def programs():
    base = exact.programs()
    images = firmware.programs()
    check(all(base[n].image == images[n].image for n in decode.FIVE[:3]), "phase images differ")
    return {**images, **{n: base[n] for n in decode.FIVE[3:]}}


def sources():
    here = Path(__file__).resolve().parent
    files = [ROOT / "docs/specs/four-capture.md"]
    files += [here / n for n in ("firmware.py", "decode.py", "certificate.py", "run.py")]
    return {**prior.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in files}}


def interpret(trial, rows, tables):
    check(len(rows) == N, "incomplete bank")
    codes, halts = {}, {}
    for name, (at, pc, gpio, oe) in zip(LANES, rows):
        table = tables[name]
        check(oe == table.mask and gpio & ~oe == 0, "pin ownership")
        if pc == -1:
            check(at == -1 and gpio == 0, "active data disclosed")
            codes[name], halts[name] = None, None
        else:
            check(at >= 0, "missing HALT edge")
            table.pins(pc, gpio, oe)
            codes[name], halts[name] = (pc, gpio >> 2), at
        t = trial.onset + (trial.skew if name == "phase63" else 0)
        hit = t if trial.width and table.sample(t) < t+trial.width else None
        if hit is None and trial.second >= 0:
            check(name == "medium" and table.sample(trial.second) == trial.second, "bad control")
            hit = trial.second
        check(table.lookup(hit) == codes[name] and table.halt(hit) == halts[name],
              "incorrect terminal observation "+name)
    result = dict(codes=codes, halt_edges=halts)
    for names, decoder, skew, repeat in (
            (decode.FOUR, decode.decode_four, 25377237, 49857440),
            (decode.FIVE, decode.decode_five, 12272607, 59846)):
        captured = {n: codes[n] for n in names}
        if not trial.full and None in captured.values():
            continue  # A running prefix is not a terminal observation.
        answer = decoder(captured, elapsed=trial.last if trial.full else decode.READ_TICK)
        want = {"skew": skew, "repeat": repeat}.get(trial.name, trial.onset if trial.width else None)
        check(answer == want, "wrong decoded tick")
        key = "deadline" if trial.full else "latched"
        result[f"{key}_{len(names)}"] = answer
    return result


def model(out, images, tables):
    # Reuse G37's row format. Override its three-copy accounting explicitly.
    spec = SimpleNamespace(THREE=LANES, tables=lambda: tables)
    loads = boot_rows(images)
    jobs = {}
    for label, group in CASES.items():
        check(len({t.name for t in group}) == len(group), "duplicate trial")
        job = campaign.encode(out / (label+".txt"), group, loads, spec)
        job.update(lanes=N, engine_edges=N*job["clocks"])
        jobs[label] = job
    jobs["short"]["observations"] = {
        t.name: interpret(t, [campaign.model_one(t, n, images[n].image, spec) for n in LANES], tables)
        for t in CASES["short"]}
    return jobs


def bench_bytes():
    check(N == 6 and LANES == ("phase63", "phase62", "phase61", "medium", "phase59", "phase5"),
          "bench lane order")
    bench = (bound.HERE / "bank.sv").read_text(encoding="ascii")
    for old, new in (("Three complete", "Six complete"), ("[0:2]", "[0:5]"), ("[2:0]", "[5:0]"),
                     ("<3;", "<6;"), ("mask[1]=28; mask[2]=252;",
                                      "mask[1]=0; mask[2]=0; mask[3]=12; mask[4]=0; mask[5]=0;")):
        check(old in bench, "unexpected G37 bench")
        bench = bench.replace(old, new)
    return bench.encode("ascii")


def parse(lines, label, job, tables):
    group = CASES[label]
    expected = f"CHECKED {len(group)} {job['clocks']}"
    records = [s.strip() for s in lines if s.strip().startswith(("READ", "CHECKED"))]
    check(len(records) == N*len(group)+1 and records[-1] == expected, "incomplete reads")
    results = {}
    for i, trial in enumerate(group):
        rows = []
        for j in range(N):
            fields = records[N*i+j].split()
            check(len(fields) == 7 and fields[:3] == ["READ", str(i), str(j)], "wrong read order")
            rows.append(tuple(map(int, fields[3:])))
        results[trial.name] = interpret(trial, rows, tables)
    if label == "short":
        check(results == job["observations"], "backend disagrees")
    return dict(clocks=job["clocks"], engine_edges=N*job["clocks"], observations=results)


def hardware(out, production, pdk, jobs, tables):
    rules, graph = local.run(out), bound.run(out)
    bench = out / "bank.sv"
    bench.write_bytes(bench_bytes())
    build = compile_system(out, production, pdk, None, bench, "bank")
    build["bench_sha256"] = digest(bench)
    backends = {}
    for backend, label in (("verilated", "short"), ("verilated", "long"),
                           ("icarus", "short"), ("gates", "short")):
        job, path = jobs[label], out / (label+".txt")
        check(digest(path) == job["input_sha256"], "stimulus changed")
        cmd = ([] if backend == "verilated" else ["vvp"]) + [str(out / backend)]
        log = backend+"-"+label
        run_cmd([*cmd, f"+stream={path}"], out, log, 3600)
        lines = (out / (log+".log")).read_text(encoding="utf-8").splitlines()
        check(digest(path) == job["input_sha256"], "stimulus drift")
        backends[log] = parse(lines, label, job, tables)
        print(log, job["clocks"], job["engine_edges"], flush=True)
    return dict(proofs=rules, graph=graph, build=build, backends=backends)


def run(directory, *, pdk=None, compare=False):
    production, inputs = verify(), sources()
    out = fresh_output(directory)
    images = programs()
    write_examples(out / "firmware", images)
    tables = {n: layout(p) for n, p in images.items()}
    schedules = {k: binary.certify(p) for k, p in images.items()}
    result = dict(schema="four-capture-v1", production=production, inputs=inputs, schedules=schedules,
                  mutations={k: binary.mutations(p) for k, p in images.items()},
                  certificate=certificate.certify(), model=model(out, images, tables))
    print(result["certificate"]["status"], result["certificate"]["frontier"], flush=True)
    if pdk:
        result["digital"] = hardware(out, production, pdk, result["model"], tables)
    result["status"] = "PASS_FOUR_CAPTURE_DIGITAL" if pdk else "PASS_FOUR_CAPTURE_MODEL"
    check(production == verify() and inputs == sources(), "input drift")
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        for key, row in result.items():
            if key != "status" or pdk:
                check(json_bytes(row) == json_bytes(expected[key]), "E0111 mismatch in "+key)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, pdk=args.pdk_root, compare=args.compare)
