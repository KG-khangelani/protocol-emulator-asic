# SPDX-License-Identifier: Apache-2.0
"""Run the G2 public bus with the isolated B1 top on RTL or identified gates."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

from experiments.dense_store.hdl import ORDER, cells
from experiments.protocol_pack.run import ROOT, digest, fresh_output, prepare_models, run_cmd
from experiments.resident_io.traces import check
from experiments.seven_i2c.cases import ARCHIVE, BASE
from experiments.timed_rows import rtl
from tools.assembler import json_bytes
from tools.production_sram import verify
from .cases import cases

RTL = ("icarus", "verilator")


def inputs():
    files = [ORDER, ARCHIVE, BASE / "result.json"]
    files += [ROOT / path for path in (
        "docs/specs/p-i2c-controller-100k.md", "docs/specs/rows-i2c.md",
        "experiments/rows_i2c/cases.py", "experiments/rows_i2c/firmware.py",
        "experiments/rows_i2c/simulate.py", "experiments/seven_i2c/cases.py",
        "experiments/i2c/public_bus.py", "experiments/i2c/target.py",
        "experiments/timed_rows/rtl.py", "experiments/timed_rows/engine.v",
        "experiments/timed_rows/assembler.py", "experiments/timed_choice/assembler.py",
        "experiments/dense_store/assembler.py", "experiments/dense_store/hdl.py",
        "experiments/dense_store/rtl.py", "experiments/dense_store/store.v",
        "experiments/isa_pareto/run_pareto.py", "experiments/protocol_pack/run.py",
        "experiments/resident_io/traces.py", "test/Makefile", "test/tb.v", "test/test.py",
        "test/test_rows_i2c_public.py", "tools/m1_contract_model.py",
        "tools/production_sram.py", "tools/assembler.py", "tools/i2c_oracle.py")]
    return dict(production=verify(), hardware=rtl.identities(),
                sources={p.relative_to(ROOT).as_posix(): digest(p) for p in files})


def check_stage(out, lock, gate):
    check(inputs() == lock, "changed simulation sources")
    for subdir, records in (("rtl", lock["hardware"]), ("models", lock["production"]["model_sha256"])):
        check(all(digest(out/subdir/k) == h for k, h in records.items()), "staged file drift")
    if gate:
        pdk, netlist, expected = gate
        check(digest(netlist) == expected, "different routed netlist")
        for name, h in cells().items():
            check(digest(pdk/"ihp-sg13cmos5l/libs.ref"/name) == h, "changed gate model")


def backend(name, out, smoke, gate):
    folder = out/name
    folder.mkdir()
    path = folder/"events.jsonl"
    sim = "verilator" if name == "verilator" else "icarus"
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "HOME", "LD_LIBRARY_PATH")}
    env.update(GENERAL_IO="yes", G2_CURRENT="yes", G2_SRAM="yes", SRAM_MODEL_DIR=str(out/"models"),
               PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0", COCOTB_RANDOM_SEED="20261112",
               ROWS_I2C_BUS="1", ROWS_I2C_EVENTS=str(path), ROWS_I2C_SMOKE=str(int(smoke)))
    cmd = ["make", "-C", str(ROOT/"test"), "SIM="+sim, f"SRC_DIR={out/'rtl'}",
           f"SIM_BUILD={folder/'sim'}", f"COCOTB_RESULTS_FILE={folder/'results.xml'}",
           "COCOTB_TEST_MODULES=test_rows_i2c_public", "FST=", "COCOTB_PLUSARGS=+NO_DUMP"]
    if gate:
        pdk, netlist, _ = gate
        cmd += ["GATES=yes", f"PDK_ROOT={pdk}", f"GATE_LEVEL_NETLIST={netlist}"]
    print("starting", name, flush=True)
    run_cmd(cmd, folder, "public", 10800, env)
    test, = ET.parse(folder/"results.xml").findall(".//testcase")
    banner = "Verilator" if sim == "verilator" else "Icarus Verilog"
    check(test.get("name") == "rows_public" and not list(test)
          and "Running on "+banner in (folder/"public.log").read_text(), "wrong or missing test")
    with path.open() as stream:
        names = [json.loads(line)[0] for line in stream]
    check(names == [c.name for c in cases(smoke)], "incomplete matrix")
    print(name, "passed", len(names), "cases", flush=True)
    return dict(cases=len(names), events_sha256=digest(path))


def run(out, *, smoke=False, only=None, gate=None):
    out = fresh_output(out)
    lock = inputs()
    (out/"rtl").mkdir()
    for name, blob in rtl.sources().items():
        (out/"rtl"/name).write_bytes(blob)
    prepare_models(out, lock["production"])
    check_stage(out, lock, gate)
    versions = {k: subprocess.check_output([k, option], stderr=subprocess.STDOUT,
                text=True).splitlines()[0] for k, option in (("iverilog", "-V"), ("verilator", "--version"),
                                                             ("cocotb-config", "--version"))}
    names = ["gates"] if gate else [only] if only else RTL
    with ThreadPoolExecutor(len(names)) as pool:
        jobs = {k: pool.submit(backend, k, out, smoke, gate) for k in names}
        results = {k: job.result() for k, job in jobs.items()}
    check_stage(out, lock, gate)
    check(all(r == results[names[0]] for r in results.values()), "simulation traces differ")
    data = dict(smoke=smoke, versions=versions, inputs=lock, backends=results)
    if gate:
        data.update(cells=cells(), netlist_sha256=gate[2])
    (out/"simulation.json").write_bytes(json_bytes(data))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--only", choices=RTL)
    cli.add_argument("--smoke", action="store_true")
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--netlist", type=Path)
    cli.add_argument("--qualified")
    args = cli.parse_args()
    gate = None
    if any((args.pdk_root, args.netlist, args.qualified)):
        if args.only or not all((args.pdk_root, args.netlist, args.qualified)):
            cli.error("the gate run needs --pdk-root, --netlist and --qualified SHA-256, without --only")
        gate = (args.pdk_root.resolve(), args.netlist.resolve(), args.qualified)
    run(args.out, smoke=args.smoke, only=args.only, gate=gate)
