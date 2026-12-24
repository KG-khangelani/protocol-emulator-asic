# SPDX-License-Identifier: Apache-2.0
"""Generate, decode and verify the E0095 public-pin workload."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.protocol_pack.run import ROOT, digest, fresh_output, run_cmd
from experiments.resident_io.traces import check
from experiments.token_stream.hdl import check_gpio, compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from .oracle import byte_campaign, frame_campaign
from .proof import HERE, prove
from .timing import parse

EVIDENCE = ROOT / "evidence/E0095-manchester-pipeline/result.json"
MODES = {"direct": 1, "delayed": 2, "stuck": 3, "none": 0}


def sources():
    files = ["docs/specs/manchester-pipeline.md", "tools/production_sram.py", "tools/assembler.py",
             "tools/od128_sim.py", "tools/event_program.py", "experiments/protocol_pack/run.py",
             "experiments/token_stream/hdl.py", "experiments/silicon_characterization/analyze_v010.py",
             "evidence/E0049-review-council/panel-c/selector_orders.py"]
    files += [f"experiments/resident_io/{name}.py"
              for name in ("build", "certificates", "firmware", "formal", "traces", "serial")]
    files += [p.relative_to(ROOT).as_posix() for p in HERE.iterdir() if p.suffix in (".py", ".sv")]
    return {name: digest(ROOT / name) for name in sorted(files)}


def check_timing(root, production):
    timing = json.loads((root / "timing.json").read_bytes())
    check(timing["inputs"]["nl_v"] == production["qualified_netlist_sha256"], "wrong STA design")
    check(len(timing["corners"]) == 3, "missing timing corners")
    for corner, row in timing["corners"].items():
        check(corner in ("nom_slow_1p08V_125C", "nom_fast_1p32V_m40C", "nom_typ_1p20V_25C"),
              "unknown timing corner")
        check(parse((root / (corner + ".log")).read_text(encoding="utf-8")) == row, "STA drift")
    return timing


def replay(out, backend, name, record):
    vectors = out / f"{name}.hex"
    label = backend + "-" + name
    mode = MODES[record.get("feedback", "none")]
    cmd = [str(out / backend)] if backend == "verilated" else ["vvp", str(out / backend)]
    run_cmd(cmd + [f"+mode={mode}", f"+vectors={vectors}"], out, label, 3000)
    log = (out / (label + ".log")).read_text(encoding="utf-8").splitlines()
    check(log.count(f"PIN_EDGES {record['edges']}") == 1, f"truncated {label}")
    print(label, record["edges"], flush=True)
    return record["edges"]


def run(directory, *, pdk=None, gpio=None, timing=None, compare=False):
    if gpio and not pdk:
        raise ValueError("the five-opcode comparison requires --pdk-root")
    production, inputs = verify(), sources()
    check(len(production["files_sha256"]) == 20, "unexpected production profile")
    out = fresh_output(directory)
    result = dict(schema="line-rate-v1", production=production, inputs=inputs)
    result["bytes"] = byte_campaign(out)
    result["frames"] = frame_campaign(out)
    if timing:
        result["block_sta"] = check_timing(timing, production)
    if pdk:
        result["build"] = compile_system(out, production, pdk, gpio, HERE / "rate.sv", "rate")
        result["proofs"] = dict(thomas=prove(out), ethernet=prove(out, ethernet=True),
                               delayed=prove(out, delayed=True))
        jobs = {**result["bytes"], **{k: result["frames"][k] for k in ("gpio", "compact", "slots")}}
        result["backends"] = {}
        for backend in ("verilated", "icarus", "gates"):
            result["backends"][backend] = {k: replay(out, backend, k, v) for k, v in jobs.items()}
        if gpio:
            result["backends"]["gpio5"] = {"gpio": replay(out, "gpio5", "gpio", jobs["gpio"])}
            result["gpio5_netlist_sha256"] = check_gpio(gpio)
    check(inputs == sources() and verify() == production, "inputs changed")
    result["status"] = "PASS_LINE_RATE_DIGITAL" if pdk else "PASS_LINE_RATE_MODEL"
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        if not gpio:
            expected["backends"].pop("gpio5", None)
        for k, v in result.items():
            if k == "status" and not pdk:
                continue
            check(json_bytes(v) == json_bytes(expected[k]), "E0095 mismatch in " + k)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], out / "result.json")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True, help="fresh directory below build/")
    cli.add_argument("--pdk-root", type=Path, help="include engine proof and HDL simulation")
    cli.add_argument("--gpio-netlist", type=Path, help="also check the E0092 five-opcode netlist")
    cli.add_argument("--timing", type=Path, help="include the separate extracted STA result")
    cli.add_argument("--compare", action="store_true", help="match completed tiers against E0095")
    opts = cli.parse_args()
    run(opts.out, pdk=opts.pdk_root, gpio=opts.gpio_netlist, timing=opts.timing, compare=opts.compare)
