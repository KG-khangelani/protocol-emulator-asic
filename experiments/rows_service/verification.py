# SPDX-License-Identifier: Apache-2.0
"""Inductive checks, cover and falsification on the same B1 engine and binary."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from experiments.resident_io.formal import run_sby, write_rom
from experiments.timed_rows import rtl
from tools.assembler import json_bytes

HERE = Path(__file__).resolve().parent


def setup(top, mode, depth, *, flags="", extra=None):
    solver = "smtbmc bitwuzla" if mode == "prove" else "btor btormc"
    define = "-DINDUCTION" if mode == "prove" else "-DDIRECTED"
    data = {"m1_engine.v": rtl.ENGINE.read_bytes(), "core.svh": (HERE / "core.svh").read_bytes(),
            top+".sv": (HERE / (top+".sv")).read_bytes(), **(extra or {})}
    resources = "\n".join(data)
    if top != "latency":
        resources += "\nimage.vh"
    spec = f"""[options]
mode {mode}
depth {depth}
timeout 840
vcd_sim on

[engines]
{solver}

[script]
read_verilog -formal -sv m1_engine.v
read_verilog -formal -sv {flags} {define} {top}.sv
prep -top {top}
memory_map
opt -full

[files]
{resources}
"""
    return data, spec, solver


def job(out, name, image, top, mode, depth, *, flags="", extra=None, step=None, covers=0):
    data, spec, solver = setup(top, mode, depth, flags=flags, extra=extra)
    info = dict(status="FAIL" if step is not None else "PASS", mode=mode, engine=solver, depth=depth)
    if image:
        info["binary_sha256"] = image["binary_sha256"]
    if out:
        folder = out / name
        folder.mkdir()
        for fn, raw in data.items():
            (folder / fn).write_bytes(raw)
        if image:
            write_rom(folder, image)
        info = run_sby(folder, spec, mode, solver, depth, image=image, covers=covers,
                       failure=(top, step) if step is not None else None)
    config = sha256(spec.encode("ascii")).hexdigest()
    files = sha256(json_bytes({k: sha256(v).hexdigest() for k, v in data.items()})).hexdigest()
    return dict(**info, configuration_sha256=config, sources_sha256=files)
