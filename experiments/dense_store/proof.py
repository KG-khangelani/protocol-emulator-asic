# SPDX-License-Identifier: Apache-2.0
"""Check the two long images against the same independent 434-clock timer as E0117."""
from __future__ import annotations

from hashlib import sha256

from experiments.four_op.proof import EXPOSE
from experiments.isa_pareto.run_pareto import replace_once
from experiments.resident_io.formal import run_sby, write_rom
from experiments.uart_training.proof import HERE as TRAIN
from . import rtl


def observer(kind):
    text = (TRAIN / "cells.sv").read_text(encoding="ascii")
    if kind == "seven":
        # The unrolled split program spends exactly two words in each
        # cell. Its SAMPLE delays data bits and pin 7 times the others.
        for item, replacement in (
            ("wire [7:0] base = end_word ?", "wire [7:0] base = Split ? 2*pos : end_word ?"),
            ("wire in_loop = (!TimerPin && prefix) || (data_cell && !Burst);",
             "wire in_loop = 1'b0;"),
            ("waiting == (TimerPin && timer)", "waiting == (TimerPin && timer && !data_cell)"),
        ):
            text = replace_once(text, item, replacement, "split program alignment")
    return text.encode("ascii")


def profile(kind):
    n = 12 if kind == "full" else 10
    return (f"localparam [9:0] Train = 10'd{10*n};\n"
            f"localparam Burst = 1'b{int(kind == 'full')};\n"
            "localparam TimerPin = 1'b1;\n"
            f"localparam Split = 1'b{int(kind == 'seven')};\n").encode("ascii")


def files(kind):
    return {"cells.sv": observer(kind), "profile.vh": profile(kind),
            "m1_engine.v": rtl.sources(kind)["m1_engine.v"]}


def identity(kind):
    return {name: sha256(data).hexdigest() for name, data in files(kind).items()}


def prove(out, kind, image):
    folder = (out / "high-program").resolve()
    folder.mkdir()
    write_rom(folder, image)
    code = files(kind)
    for name, data in code.items():
        (folder / name).write_bytes(data)
    sources = "\n".join([*(str(folder / name) for name in code), str(folder / "image.vh")])
    spec = f"""[options]
mode prove
depth 4
timeout 840

[engines]
smtbmc bitwuzla

[script]
read_verilog -formal -sv m1_engine.v
expose {EXPOSE}
read_verilog -formal -sv cells.sv
prep -top cells
memory_map
opt -full

[files]
{sources}
"""
    result = run_sby(folder, spec, "prove", "smtbmc bitwuzla", 4, image=image)
    return dict(**result, sources=identity(kind))
