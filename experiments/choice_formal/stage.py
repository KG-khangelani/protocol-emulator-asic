# SPDX-License-Identifier: Apache-2.0
"""Build isolated A3 formal inputs. The original A2 and A3 files remain unchanged."""
from __future__ import annotations

from pathlib import Path
import re

from experiments.dense_formal import stage as dense
from experiments.dense_formal.stage import Task, replace
from experiments.dense_store import rtl as a2
from experiments.protocol_pack.run import require
from experiments.timed_choice import rtl as a3

HERE = Path(__file__).resolve().parent
ENGINE = "m1_engine.v"
TOP = "project.v"


def append(raw, name):
    return replace(raw, b"endmodule", (HERE / name).read_bytes() + b"\nendmodule")


def instruments(raw):
    """Expose each clocked field and D input, plus all original output bits."""
    code = raw.decode("ascii")
    fields = re.findall(r"^\s*(\w+) <= \1_next;", code, re.M)
    outputs = re.findall(r"output (?:reg|wire) (?:\[(\d+):0\] )?(\w+)", code)
    widths = {k: int(w or 0)+1 for w, k in re.findall(r"\breg (?:\[(\d+):0\] )?(\w+)", code)}
    require(len(set(fields)) == len(fields) == 26 and sum(widths[k] for k in fields) == 128 and
            code.count("always @(posedge clk)") == 1 and
            re.findall(r"^\s*(\w+) <= ", code, re.M) == fields, "engine state list changed")
    require(len(outputs) == 27 and sum(int(w or 0)+1 for w, _ in outputs) == 136,
            "engine outputs changed")
    hook = b"    output wire [7:0] prefetch_pc\n);"
    ports = hook[:-3] + b""",
    output wire [127:0] f_q, f_d, output wire [135:0] f_ports,
    output wire f_tags, f_pending
);"""
    taps = f"""
    assign f_q = {{{', '.join(fields)}}};
    assign f_d = {{{', '.join(k + '_next' for k in fields)}}};
    assign f_ports = {{{', '.join(k for _, k in outputs)}}};
    assign f_tags = wait_timeout_skip && wait_timeout_jump;
    assign f_pending = f_tags && wait_is_input && state == 1;
endmodule"""
    return replace(replace(raw, hook, ports), b"endmodule", taps.encode())


def projection():
    files = {"relation.sv": (HERE / "relation.sv").read_bytes()}
    for prefix, raw in (("a2", a2.sources("seven")[ENGINE]), ("a3", a3.sources()[ENGINE])):
        files[prefix + ".v"] = replace(instruments(raw), b"module m1_engine ",
                                       f"module {prefix}_engine ".encode())
    return Task("projection", "relation", files)


def monitor():
    raw = append(instruments(a3.sources()[ENGINE]), "monitor.svh")
    return Task("choice", "m1_engine", {ENGINE: raw})


def integrated(observe=False):
    files = {**dense.vendor(), **a3.sources()}
    require(files[dense.STORE] == a2.sources("seven")[dense.STORE] == a2.sources()[dense.STORE],
            "A3 store drift")
    if observe:
        files.update(dense.observe())
    top = dense.append(files[TOP], "top.svh").replace(b"F_ABI", b"8'ha3")
    files[TOP] = append(top, "top.svh")
    engine = dense.append(files[ENGINE], "engine.svh")
    # A3 can also jump to address zero on its delayed matching edge.
    engine = replace(engine, b"latched_input != wait_level && wait_timeout_jump && wait_failure_pc == 0",
                     b"""wait_timeout_jump &&
                 ((latched_input != wait_level && wait_failure_pc == 0) ||
                  (latched_input == wait_level && wait_timeout_skip && loop_start == 0))""")
    files[ENGINE] = append(instruments(engine), "monitor.svh")
    return Task("top-memory" if observe else "top", dense.TOP, files)


def induction():
    yield projection()
    yield monitor()
    yield integrated()
    yield integrated(observe=True)
