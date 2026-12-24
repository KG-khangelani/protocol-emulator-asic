# SPDX-License-Identifier: Apache-2.0
"""Run the same public matrix on isolated E0072 RTL and the repaired E0096 gates."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import subprocess
import xml.etree.ElementTree as ET

from experiments.isa_pareto.run_pareto import make_variant_engine
from experiments.protocol_pack.run import digest, fresh_output, prepare_models, run_cmd
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify
from .cases import ARCHIVE, BASE, LEGACY, ROOT, TEMPLATES, cases

KEY = "minimal_complete_7op"
ORIGINAL = ROOT / "evidence/E0072-isa-pareto-ablation/pareto_report.json"
REPAIRED = ROOT / "evidence/E0096-repaired-routes/result.json"
CELLS = ROOT / "evidence/E0049-review-council/panel-c/selector_orders.py"
BACKENDS = ("icarus", "verilator", "gates")


def engine():
    source = (ROOT/"src/m1_engine.v").read_text(encoding="ascii")
    return make_variant_engine(source, KEY).encode("ascii")


def inputs():
    production = verify()
    historical = json.loads(ORIGINAL.read_bytes())["variants"][KEY]["m1_engine_sha256"]
    check(sha256(engine()).hexdigest() == historical, "E0072 engine drift")
    repairs = json.loads(REPAIRED.read_bytes())
    route = repairs["routes"][repairs["selected"][KEY]]
    check(repairs["production"] == production and route["variant"] == KEY and
          route["quality"]["status"] == "PASS_MEASURED_CHECKS", "unexpected E0096 comparison")
    paths = [ORIGINAL, REPAIRED, CELLS, LEGACY, ARCHIVE, BASE/"result.json", *TEMPLATES.values()]
    paths += [ROOT / name for name in (
        "docs/specs/seven-i2c.md", "docs/specs/p-i2c-controller-100k.md",
        "test/Makefile", "test/tb.v", "test/test.py", "test/test_i2c_general_public.py",
        "test/test_seven_i2c_public.py",
        "experiments/i2c/public_bus.py", "experiments/i2c/target.py",
        "experiments/isa_pareto/run_pareto.py", "experiments/protocol_pack/run.py",
        "experiments/resident_io/traces.py", "experiments/seven_i2c/cases.py",
        "experiments/seven_i2c/bench.py", "experiments/seven_i2c/simulate.py",
        "tools/assembler.py", "tools/i2c_oracle.py", "tools/production_sram.py")]
    return dict(production=production, engine_sha256=historical,
                netlist_sha256=route["files"]["nl_v"], cells=runpy.run_path(str(CELLS))["PDK_FILES"],
                sources={f.relative_to(ROOT).as_posix(): digest(f) for f in paths})


def validate(out, pdk, netlist, lock):
    check(inputs() == lock, "changed simulation inputs")
    check(digest(netlist) == lock["netlist_sha256"], "wrong repaired netlist")
    for name, h in lock["cells"].items():
        check(digest(pdk/"ihp-sg13cmos5l/libs.ref"/name) == h, "wrong cell model "+name)
    for folder, hashes in (("models", lock["production"]["model_sha256"]),
                           ("rtl", dict(lock["production"]["source_sha256"],
                                        **{"m1_engine.v": lock["engine_sha256"]}))):
        for name, h in hashes.items():
            check(digest(out/folder/name) == h, "changed staged file "+name)


def run_backend(label, out, pdk, netlist, smoke):
    stage = out/label
    stage.mkdir()
    sim = "verilator" if label == "verilator" else "icarus"
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LD_LIBRARY_PATH")}
    env.update(GENERAL_IO="yes", G2_CURRENT="yes", G2_SRAM="yes", SRAM_MODEL_DIR=str(out/"models"),
               I2C_GENERAL_VARIANT="od128", I2C_GENERAL_SMOKE=str(int(smoke)), I2C_GENERAL_RECORD_DIR=str(stage),
               COCOTB_RANDOM_SEED="20261112", PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1",
               SEVEN_I2C_BUS="1")
    cmd = ["make", "-C", str(ROOT/"test"), "SIM="+sim, f"SRC_DIR={out/'rtl'}",
           f"SIM_BUILD={stage/'sim'}", "COCOTB_TEST_MODULES=test_seven_i2c_public",
           f"COCOTB_RESULTS_FILE={stage/'results.xml'}", "FST=", "COCOTB_PLUSARGS=+NO_DUMP"]
    if label == "gates":
        cmd += ["GATES=yes", f"GATE_LEVEL_NETLIST={netlist}", f"PDK_ROOT={pdk}"]
    print(f"starting {label}", flush=True)
    run_cmd(cmd, stage, "public", 10800, env)
    test, = ET.parse(stage/"results.xml").findall(".//testcase")
    log = (stage/"public.log").read_text()
    banner = "Icarus Verilog" if sim == "icarus" else "Verilator"
    check(test.get("name") == "seven_public" and not list(test) and "Running on "+banner in log,
          "wrong simulator or missing run")
    with (stage/"events.jsonl").open() as stream:
        names = [json.loads(line)[0] for line in stream]
    check(names == [case.name for case in cases(smoke)], "incomplete "+label)
    receipt = dict(cases=len(names), events_sha256=digest(stage/"events.jsonl"),
                   faults=json.loads((stage/"removed.json").read_bytes()))
    (stage/"measured.json").write_bytes(json_bytes(receipt))
    print(f"{label} passed {len(names)} bus cases and 2 decoder controls", flush=True)
    return receipt


def run(out, pdk, netlist, smoke=False, backends=BACKENDS):
    out = fresh_output(out)
    lock = inputs()
    (out/"rtl").mkdir()
    for name in lock["production"]["source_sha256"]:
        (out/"rtl"/name).write_bytes(engine() if name == "m1_engine.v" else (ROOT/"src"/name).read_bytes())
    prepare_models(out, lock["production"])
    validate(out, pdk, netlist, lock)
    versions = {k: subprocess.check_output([k, flag], stderr=subprocess.STDOUT,
                text=True).splitlines()[0] for k, flag in (("iverilog", "-V"), ("verilator", "--version"),
                                                           ("cocotb-config", "--version"))}
    with ThreadPoolExecutor(len(backends)) as pool:
        jobs = {b: pool.submit(run_backend, b, out, pdk, netlist, smoke) for b in backends}
        records = {b: job.result() for b, job in jobs.items()}
    validate(out, pdk, netlist, lock)
    check(all(row == records[backends[0]] for row in records.values()), "public observations differ")
    result = dict(smoke=smoke, inputs=lock, backends=records, versions=versions)
    (out/"simulation.json").write_bytes(json_bytes(result))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path, required=True)
    cli.add_argument("--netlist", type=Path, required=True)
    cli.add_argument("--smoke", action="store_true")
    cli.add_argument("--only", choices=BACKENDS)
    args = cli.parse_args()
    run(args.out, args.pdk_root.resolve(), args.netlist.resolve(), args.smoke,
        [args.only] if args.only else BACKENDS)
