# SPDX-License-Identifier: Apache-2.0
"""Encode the control graph as a candidate invariant and prove it on m1_engine."""
from pathlib import Path

from experiments.four_op.proof import EXPOSE
from experiments.protocol_pack.run import ROOT, digest
from experiments.resident_io.formal import run_sby, write_rom
from experiments.resident_io.traces import check

HERE = Path(__file__).resolve().parent


def graph_table(graph, wrong=False):
    check(len(graph.nodes) < 2048, "controller ID overflow")
    lines = [f"localparam integer States = {len(graph.nodes)};",
             f"localparam Split = 1'b{int(graph.split)};", "always @* begin", "case (q)"]
    control = "{address, timeout_left, count, begin_pc, end_pc, sent, taken, display, status, stopped, send, take}"
    for i, n in enumerate(graph.nodes):
        lo, hi = graph.body[n.pc] if n.remaining else (0, 0)
        send, take = graph.actions.get(n.pc, (False, False))
        fields = [n.pc, n.left, n.remaining, lo, hi, n.sent, n.taken, n.display,
                  n.marker % 4, n.halt, send, take]
        val = 0
        for x, b in zip(fields, [8]*5+[4]*3+[2, 1, 1, 1], strict=True):
            check(0 <= x < 2**b, "abstract field overflow")
            val = (val << b) | x
        a, b, c, d = graph.edges[i]
        if wrong and i == 0:
            a = b = c = d = 0
        if a == b == c == d:
            expression = f"11'd{a}"
        elif a == b and c == d:
            expression = f"pins[2] ? 11'd{c} : 11'd{a}"
        else:
            check(a == c and b == d, "not a one-pin edge")
            expression = f"pins[0] ? 11'd{b} : 11'd{a}"
        lines.append(f"11'd{i}: begin {control} = 57'h{val:x}; next_q = {expression}; end")
    lines += [f"default: begin {control} = 0; next_q = 0; end", "endcase", "end"]
    return "\n".join(lines)+"\n"


def prove(out, name, image, graph, mode="prove", *, mutant=False, trimmed=False):
    job = out / (name+"-"+("mutant" if mutant else mode))
    job.mkdir()
    write_rom(job, image)
    table = job / "graph.vh"
    table.write_bytes(graph_table(graph, mutant).encode("ascii"))
    rtl = out / "council.v" if graph.extended else ROOT / "src/m1_engine.v"
    if trimmed:
        rtl = out / "trimmed.v"
    engine = "smtbmc bitwuzla" if mode == "prove" else "btor btormc"
    depth = 4 if mode != "cover" else 310
    define = "-DSHOW_WITNESSES" if mode == "cover" else ""
    spec = f"""[options]
mode {mode}
depth {depth}
timeout 840
vcd_sim on

[engines]
{engine}

[script]
read_verilog -formal -sv {rtl.name}
expose {EXPOSE}
read_verilog -formal -sv {define} shadow.sv
prep -top shadow
memory_map
opt -full

[files]
{rtl}
{HERE / 'shadow.sv'}
graph.vh
image.vh
"""
    receipt = run_sby(job, spec, mode, engine, depth, image=image, covers=3,
                      failure=("shadow", 3) if mutant else None)
    return dict(receipt, table_sha256=digest(table), engine_sha256=digest(rtl), **graph.record())
