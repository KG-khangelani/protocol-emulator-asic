# SPDX-License-Identifier: Apache-2.0
"""Rebuild only the isolated engine. Drive identical public vectors on three backends."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess

from experiments.isa_pareto.run_pareto import make_variant_engine
from experiments.protocol_pack.run import ROOT, digest, fresh_output, prepare_models, require, run_cmd
from tools.assembler import json_bytes
from tools.production_sram import verify
from .cases import loading, trials, vector
from .firmware import EXAMPLES, LEGACY

HERE = Path(__file__).resolve().parent
OLD = ROOT / "evidence/E0072-isa-pareto-ablation/pareto_report.json"
ROUTE = ROOT / "evidence/E0096-repaired-routes/result.json"
ORDER = ROOT / "evidence/E0049-review-council/panel-c/selector_orders.py"
SPI = ROOT / "evidence/E0030-timed-gpio-comparison/comparison/compact10/public-icarus/records/cases.jsonl.gz"
KEY = "minimal_complete_7op"
BENCH = HERE / "serial.sv"
BACKENDS = ("icarus", "verilator", "gates")
SWEEPS = ("tx2", "pin4", "center4")


def sources():
    names = ("tools/assembler.py", "tools/production_sram.py", "tools/workbench/toolchain.lock.json",
             "tools/spi_four_mode_oracle.py", "tools/uart_rx_oracle.py", "tools/uart_rx_host_service.py",
             "tools/m1_contract_model.py", "test/test.py", "test/test_spi_timed_gpio.py",
             "test/test_uart_rx_public.py", "docs/specs/seven-serial.md", "docs/specs/p-uart-rx-8n1.md",
             "docs/specs/p-uart-tx-8n1.md", "docs/specs/p-uart-rx-host-service.md",
             "docs/specs/p-spi-host-4mode.md", "experiments/isa_pareto/run_pareto.py",
             "experiments/protocol_pack/run.py", "experiments/spi_phase/timed_gpio_programs.py",
             "experiments/spi_phase/phase_programs.py", "experiments/spi_phase/four_mode_programs.py")
    paths = [ROOT / name for name in names]
    paths += [HERE / f for f in ("firmware.py", "cases.py", "hdl.py", "serial.sv")]
    paths += [OLD, ROUTE, ORDER, SPI, LEGACY, *sorted(EXAMPLES.glob("spi_mode*.asm"))]
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in paths}


def inputs():
    production = verify()
    engine = make_variant_engine((ROOT / "src/m1_engine.v").read_text(encoding="ascii"), KEY)
    engine_id = sha256(engine.encode("ascii")).hexdigest()
    ref = json.loads(OLD.read_bytes())["variants"][KEY]["m1_engine_sha256"]
    require(engine_id == ref, "changed E0072 engine")
    require(all(f"wire phase_{word}_word = instruction[29] && !instruction[21]" in engine
                for word in ("drive", "sample")) and "wire shift_valid = 1'b0;" in engine,
            "unexpected bit 21 gate")
    route = json.loads(ROUTE.read_bytes())["routes"]["seven-triple"]
    require(route["variant"] == KEY and route["quality"]["status"] == "PASS_MEASURED_CHECKS",
            "wrong E0096 route")
    hardware = dict(variant=KEY, engine_sha256=engine_id, route="seven-triple",
                    netlist_sha256=route["files"]["nl_v"], cells=runpy.run_path(str(ORDER))["PDK_FILES"])
    return dict(production=production, hardware=hardware, inputs=sources()), engine


def build(out, pdk, netlist, info, engine):
    generated = out / "m1_engine.v"
    generated.write_bytes(engine.encode("ascii"))
    hw, production = info["hardware"], info["production"]
    require(digest(netlist) == hw["netlist_sha256"], "wrong netlist")
    libs = []
    for name, identity in hw["cells"].items():
        lib = pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / name
        require(digest(lib) == identity, "changed gate model "+name)
        libs.append(str(lib))
    memory = prepare_models(out, production)
    common = ["-DFUNCTIONAL", "-DSYNTHESIS", f"-I{ROOT/'src'}",
              *(str(memory / name) for name in sorted(production["model_sha256"]))]
    rtl = [str(generated if n == "m1_engine.v" else ROOT / "src" / n)
           for n in sorted(production["source_sha256"])]
    for key, src in (("icarus", rtl), ("gates", ["-DSIM", *libs, str(netlist.resolve())])):
        run_cmd(["iverilog", "-g2012", "-s", "serial_public", "-o", str(out / key),
                 *common, *src, str(BENCH)], out, "build-"+key, 180)
    run_cmd(["verilator", "--binary", "--timing", "-j", "2", "--top-module", "serial_public",
             "--Mdir", str(out / "obj"), "-o", str(out / "verilator"), "-Wno-TIMESCALEMOD",
             "-Wno-WIDTHEXPAND", "-Wno-WIDTHTRUNC", *common, *rtl, str(BENCH)],
            out, "build-verilator", 300)
    return {cmd: subprocess.check_output([cmd, flag], stderr=subprocess.STDOUT, text=True).splitlines()[0]
            for cmd, flag in (("iverilog", "-V"), ("vvp", "-V"), ("verilator", "--version"))}


def vectors():
    cases = trials()
    waves = {"public": b"".join(map(vector, cases))}
    for image in SWEEPS:
        example = next(case for case in cases if case.image == image)
        waves[image] = loading(example.load())
    return waves


def run(directory, pdk, netlist):
    out = fresh_output(directory)
    info, engine = inputs()
    versions = build(out, pdk, netlist, info, engine)
    stimuli = vectors()
    for name, data in stimuli.items():
        (out / f"{name}.in").write_bytes(b"".join(
            data[i:i+6].hex().encode()+b"\n" for i in range(0, len(data), 6)))
    runs = {}
    reference = None
    for key in ("verilator", *SWEEPS, "icarus", "gates"):
        item = key if key in SWEEPS else "public"
        backend = "verilator" if key in SWEEPS else key
        command = (["vvp"] if backend != "verilator" else []) + [str(out / backend)]
        target = out / f"{key}.hex"
        command += [f"+vectors={out / item}.in", f"+observations={target}"]
        if key in SWEEPS:
            command += [f"+sweep={1+SWEEPS.index(key)}"]
        print("running", key, len(stimuli[item])//6, "input edges", flush=True)
        receipt = run_cmd(command, out, "test-"+key, 1800)
        log = (out / ("test-"+key+".log")).read_text(encoding="ascii")
        data = bytes.fromhex(target.read_text(encoding="ascii"))
        edges = len(stimuli[item])//6
        require(len(data) == edges*7, "wrong output size "+key)
        if item == "public":
            if reference is None:
                reference = data
                (out / "capture.bin").write_bytes(data)
            require(data == reference, "public-pin mismatch "+key)
        runs[key] = dict(backend=backend, exit=receipt["returncode"],
                         edges=edges, stimulus=sha256(stimuli[item]).hexdigest(),
                         observations=sha256(data).hexdigest(),
                         lines=[s for s in log.splitlines() if s.startswith(("PUBLIC ", "SWEEP ", "RETAINED "))])
    require(inputs() == (info, engine) and digest(netlist) == info["hardware"]["netlist_sha256"],
            "changed simulation inputs")
    (out / "receipt.json").write_bytes(json_bytes(dict(**info, versions=versions, runs=runs)))
    print("CAPTURED_SEVEN_SERIAL", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pdk-root", type=Path, required=True)
    parser.add_argument("--netlist", type=Path, required=True)
    args = parser.parse_args()
    run(args.out, args.pdk_root, args.netlist)
