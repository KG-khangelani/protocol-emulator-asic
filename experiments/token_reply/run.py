# SPDX-License-Identifier: Apache-2.0
"""Reproduce the single-engine, address-specialized IN responder experiment."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.protocol_pack.run import ROOT, digest, fresh_output, run_cmd
from experiments.resident_io.traces import check
from experiments.token_stream.hdl import check_gpio, compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from .boundaries import limits
from .certificate import certify, programs
from .firmware import compile_endpoint
from .proof import HERE, REPRESENTATIVES, prove
from .stimulus import exhaustive, marker, pack, selected

EVIDENCE = ROOT / "evidence/E0094-token-reply/result.json"


def sources():
    inputs = ["docs/specs/token-reply.md", "tools/production_sram.py", "tools/assembler.py",
              "tools/od128_sim.py", "tools/event_program.py", "experiments/protocol_pack/run.py",
              "evidence/E0049-review-council/panel-c/selector_orders.py"]
    for folder, names in (("resident_io", ("build", "certificates", "firmware", "formal", "traces", "serial")),
                          ("token_stream", ("hdl", "peer"))):
        inputs += [f"experiments/{folder}/{name}.py" for name in names]
    inputs += [p.relative_to(ROOT).as_posix() for p in HERE.iterdir() if p.suffix in (".py", ".sv")]
    return {name: digest(ROOT / name) for name in sorted(inputs)}


def simulate(out, backend, name, expected):
    cmd = [str(out / backend)] if backend == "verilated" else ["vvp", str(out / backend)]
    label = backend + "-" + name
    run_cmd(cmd + [f"+stream={out / (name + '.txt')}"], out, label, 3000)
    log = (out / (label + ".log")).read_text(encoding="utf-8").splitlines()
    check(log.count(marker(expected)) == 1, "missing or incomplete pin sweep " + label)
    print(label, marker(expected), flush=True)
    return expected["edges"]


def run(directory, *, pdk=None, gpio=None, compare=False):
    if gpio and not pdk:
        raise ValueError("the five-opcode comparison requires --pdk-root")
    production, inputs = verify(), sources()
    check(len(production["files_sha256"]) == 20, "unexpected production profile")
    out = fresh_output(directory)
    result = dict(production=production, inputs=inputs, schema="single-endpoint-v1")
    compile_endpoint(63, 10).write(out / "firmware")
    result["certificate"] = certify(programs())
    result["limits"] = limits()
    print(result["certificate"], result["limits"], flush=True)
    selected_run = pack(out / "selected.txt", selected())
    exhaustive_run = pack(out / "exhaustive.txt", exhaustive(programs()))
    check(exhaustive_run["loads"] == 2049 and exhaustive_run["packets"] == 237568 and
          exhaustive_run["replies"] == 38915 and exhaustive_run["longest_stream"] == 196608,
          "incomplete campaign")
    result.update(selected=selected_run, exhaustive=exhaustive_run)
    print("selected", marker(selected_run), "exhaustive", marker(exhaustive_run), flush=True)
    if pdk:
        result["build"] = compile_system(out, production, pdk, gpio, HERE / "endpoint.sv", "endpoint")
        result["formal"] = {str(n): prove(out, n, "prove") for n in REPRESENTATIVES}
        result["control"] = prove(out, 37, "mutant")
        result["directed_cover"] = prove(out, 37, "cover")
        drivers = ["icarus", "verilated", "gates"]
        if gpio:
            drivers.append("gpio5")
        result["backends"] = {k: simulate(out, k, "selected", selected_run) for k in drivers}
        result["backends"]["exhaustive_rtl"] = simulate(out, "verilated", "exhaustive", exhaustive_run)
        if gpio:
            result["gpio5_netlist_sha256"] = check_gpio(gpio)
    check(production == verify() and inputs == sources(), "inputs changed")
    result["status"] = "PASS_SINGLE_ENDPOINT_DIGITAL" if pdk else "PASS_SINGLE_ENDPOINT_MODEL"
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        if not gpio:
            expected["backends"].pop("gpio5", None)
        for k, v in result.items():
            if k == "status" and not pdk:
                continue
            check(json_bytes(v) == json_bytes(expected[k]), f"E0094 mismatch in {k}")
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], out / "result.json")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True, help="new directory below build/")
    cli.add_argument("--pdk-root", type=Path, help="also run formal checks and HDL simulation")
    cli.add_argument("--gpio-netlist", type=Path, help="add the E0092 buffered comparison")
    cli.add_argument("--compare", action="store_true", help="check executed tiers against E0094")
    opts = cli.parse_args()
    run(opts.out, pdk=opts.pdk_root, gpio=opts.gpio_netlist, compare=opts.compare)
