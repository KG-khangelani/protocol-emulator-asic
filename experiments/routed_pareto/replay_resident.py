# SPDX-License-Identifier: Apache-2.0
"""Replay the hashed resident vectors on an additional routed 5/7-op netlist."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import runpy

from experiments.protocol_pack.run import ROOT, digest, fresh_output, prepare_models, run_cmd
from experiments.resident_io.firmware import HERE
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify


def replay(netlist, vectors, pdk, out, *, seven=False):
    production = verify()
    out = fresh_output(out)
    identity = digest(netlist)
    expected = json.loads((vectors / "model.json").read_bytes())["vectors"]
    lock = runpy.run_path(str(ROOT / "evidence/E0049-review-council/panel-c/selector_orders.py"))
    cells = []
    for name, sha in lock["PDK_FILES"].items():
        path = pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / name
        lock["checked"](path.read_bytes(), sha, name)
        cells.append(str(path))
    models = prepare_models(out, production)
    sram = [str(models / name) for name in sorted(production["model_sha256"])]
    sim = str(out / "gate")
    run_cmd(["iverilog", "-g2012", "-s", "resident_pins", "-o", sim, "-DFUNCTIONAL",
             "-DSYNTHESIS", "-DSIM", f"-I{ROOT/'src'}", *sram, *cells, str(netlist.resolve()),
             str(HERE / "pins.sv")], out, "compile", 240)
    results = {}
    for name in ("events", "uart", "spi") if seven else ("events", "uart"):
        path = vectors.resolve() / f"{name}.hex"
        raw = bytes.fromhex(path.read_text(encoding="ascii"))
        sha = hashlib.sha256(raw).hexdigest()
        count = expected[name]["edges"]
        check(sha == expected[name]["vectors_sha256"] and len(raw) == 6*count, "vector mismatch")
        run_cmd(["vvp", sim, f"+vectors={path}"], out, name, 1800)
        log = (out / f"{name}.log").read_text(encoding="utf-8")
        check(log.splitlines().count(f"PIN_EDGES={count}") == 1, "incomplete replay")
        results[name] = expected[name]
        print(name, count, flush=True)
    check(production == verify() and digest(netlist) == identity, "inputs changed")
    report = dict(netlist_sha256=identity, vectors=results, status="PASS_ROUTED_RESIDENT_REPLAY")
    (out / "replay.json").write_bytes(json_bytes(report))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--netlist", type=Path, required=True)
    cli.add_argument("--vectors", type=Path, required=True, help="fresh E0091 replay directory")
    cli.add_argument("--pdk-root", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--seven", action="store_true", help="also test arbitrary-payload SPI")
    args = cli.parse_args()
    replay(args.netlist, args.vectors, args.pdk_root, args.out, seven=args.seven)
