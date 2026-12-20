# SPDX-License-Identifier: Apache-2.0
"""Reproduce G19, from the compiler and fixtures through linked public-port replay."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from experiments.protocol_pack.run import ROOT, digest, fresh_output, run_cmd
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify

from .cases import pipeline, sweep
from .firmware import HERE, examples, receiver
from .hdl import check_gpio, compile_system
from .proof import prove
from .timing import certificate

EVIDENCE = ROOT / "evidence/E0093-token-stream/result.json"


def sources():
    files = ["docs/specs/token-stream.md", "tools/production_sram.py", "tools/assembler.py",
             "tools/od128_sim.py", "tools/event_program.py", "experiments/protocol_pack/run.py",
             "evidence/E0049-review-council/panel-c/selector_orders.py"]
    for folder in (HERE, HERE.parent / "resident_io"):
        files += [path.relative_to(ROOT).as_posix() for path in folder.iterdir()
                  if path.suffix in (".py", ".sv") and (folder == HERE or path.stem in
                  ("build", "certificates", "firmware", "formal", "traces", "serial"))]
    return {name: digest(ROOT / name) for name in sorted(files)}


def replay(out, backend, runs):
    summary = {}
    for name, run in runs.items():
        label = f"{backend}-{name}"
        cmd = [str(out / backend)] if backend == "verilated" else ["vvp", str(out / backend)]
        cmd.append(f"+root={out/name}")
        exhaustive = backend == "verilated" and name == "selected"
        if exhaustive:
            cmd.append(f"+sweep={out/'sweep.txt'}")
        run_cmd(cmd, out, label, 2600)
        lines = (out / f"{label}.log").read_text(encoding="utf-8").splitlines()
        for i, key in enumerate(("line", "crc", "join")):
            expected = run["programs"][key]["load_edges"]
            check(lines.count(f"LOAD {i} {expected}") == 1, ("truncated boot", label))
        check(lines.count(f"WIRE {run['wire_edges']}") == 1, ("truncated trial", label))
        summary[name] = run["wire_edges"]
        if exhaustive:
            check(lines.count("SWEEP 221184 30720") == 1, "missing exhaustive fields")
            summary.update(nominal_cases=196608, extreme_cases=24576, accepted=30720, rejected=190464)
        print(label, "passed", flush=True)
    return summary


def run(out, pdk=None, gpio=None, compare=False):
    if gpio and not pdk:
        raise ValueError("the five-opcode comparison requires --pdk-root")
    production, inputs = verify(), sources()
    check(len(production["files_sha256"]) == 20, "unexpected physical profile")
    out = fresh_output(out)
    programs = examples()
    write_examples(out / "firmware", programs)
    before = dict(programs, line=receiver(relock=False))
    before["line"].write(out / "first-attempt")
    report = dict(schema="token-monitor-v1", production=production, inputs=inputs,
                  timing=certificate(), model={})
    with ThreadPoolExecutor(max_workers=4) as pool:
        if pdk:
            compiler = pool.submit(compile_system, out, production, pdk, gpio, HERE / "chain.sv", "chain")
            proofs = {mode: pool.submit(prove, out, programs["crc"].image, mode)
                      for mode in ("prove", "cover")}
        for name, configs in (("before", before), ("selected", programs)):
            run = pipeline(out / name, configs, before=name == "before")
            run["programs"] = {k: v.summary() for k, v in configs.items()}
            report["model"][name] = run
        report["population"] = sweep(out / "sweep.txt")
        print(report["population"], flush=True)
        if pdk:
            report["build"] = compiler.result()
            targets = ["verilated", "icarus", "gates"]
            if gpio:
                targets.append("gpio5")
                report["gpio5_netlist_sha256"] = check_gpio(gpio)
            jobs = {label: pool.submit(replay, out, label, report["model"]) for label in targets}
            report["crc_proof"] = {key: j.result() for key, j in proofs.items()}
            report["backends"] = {key: j.result() for key, j in jobs.items()}
    check(verify() == production and sources() == inputs, "inputs changed during run")
    if gpio:
        check_gpio(gpio)
    report["status"] = "PASS_TOKEN_MONITOR_DIGITAL" if pdk else "PASS_TOKEN_MONITOR_MODEL"
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        if not gpio:
            expected["backends"].pop("gpio5", None)
        for key, value in report.items():
            if key == "status" and not pdk:
                continue
            check(json_bytes(value) == json_bytes(expected[key]), f"E0093 mismatch in {key}")
    (out / "result.json").write_bytes(json_bytes(report))
    print(report["status"], out / "result.json")


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True, help="new directory below build/")
    cli.add_argument("--pdk-root", type=Path, help="add public-port simulations and formal checks")
    cli.add_argument("--gpio-netlist", type=Path, help="add the separately routed E0092 comparison")
    cli.add_argument("--compare", action="store_true", help="match the executed tiers against E0093")
    args = cli.parse_args(argv)
    run(args.out, args.pdk_root, args.gpio_netlist, args.compare)


if __name__ == "__main__":
    main()
