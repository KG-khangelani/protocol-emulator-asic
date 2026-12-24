# SPDX-License-Identifier: Apache-2.0
"""Check actual production engine against the MSB-first protocol observer."""
from pathlib import Path

from experiments.resident_io.formal import run_sby, write_rom
from .firmware import HERE


def prove(out: Path, image: dict, task: str):
    job = out / f"crc-{task}"
    job.mkdir()
    write_rom(job, image)
    lines = ["always @* case (q)"]
    for q in range(32):
        key = "r" + str(int(f"{q:05b}"[::-1], 2))
        lines.append(f"5'd{q}: address = 8'd{image['labels'][key]};")
    (job / "address.vh").write_text("\n".join([*lines, "endcase", ""]), encoding="ascii")
    depth, engine, extra = (4, "smtbmc bitwuzla", "-DINDUCTION") if task == "prove" else (100, "btor btormc", "")
    spec = f"""[options]
mode {task}
depth {depth}
timeout 300
vcd_sim on

[engines]
{engine}

[script]
read_verilog -formal -sv m1_engine.v
expose m1_engine/w:wait_timeout_jump m1_engine/w:wait_failure_pc
read_verilog -formal -sv {extra} crc.sv
prep -top crc
memory_map
opt -full

[files]
{HERE.parents[1] / 'src/m1_engine.v'}
{HERE / 'crc.sv'}
image.vh
address.vh
"""
    return run_sby(job, spec, task, engine, depth, image=image, covers=4)
