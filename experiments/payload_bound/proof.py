# SPDX-License-Identifier: Apache-2.0
"""Observe the two actual B1 tops without forcing their internal states or memory contents."""
from __future__ import annotations

from pathlib import Path

from experiments.dense_formal import stage
from experiments.timed_rows import rtl

HERE = Path(__file__).resolve().parent
NEGATIVE = {
    "COUNT_RX": "if (attempt && at_turn && same && valid_pair) assert (rx == ry);",
    "DROP_PC": "if (attempt && at_turn && x[7:0] == y[7:0] && hx == hy && valid_pair) assert (same);",
    "DROP_LEFT": "assert (x[41:40] == y[41:40]);",
    "DROP_SCRATCH": "assert (x[49:42] == y[49:42]);",
    "DROP_TX": "ix == iy && valid_pair && ix[12:8] == 5'b11010)) assert (public_equal);",
}


def observed():
    files = rtl.sources()
    # Reuse the E0118 read-only array port. No monitor assumptions from earlier jobs.
    watched = stage.observe()
    for name in (stage.CORE, stage.WRAPPER):
        files[name] = watched[name]
    replace = stage.replace
    store = files[stage.STORE]
    store = replace(store, b"output wire instruction_valid", b"""output wire instruction_valid,
    output wire [31:0] image_probe, zero_probe, output wire write_probe""")
    store = replace(store, b".A_BIST_BM(32'd0)", b".A_BIST_BM(32'd0), .F_ADDR(pc), .F_WORD(image_probe)")
    files[stage.STORE] = replace(store, b"endmodule", b"""    assign zero_probe = word_zero;
    assign write_probe = program_write;
endmodule""")
    sync = replace(files["m1_input_sync.v"], b"output reg [7:0] sampled_in",
                   b"output reg [7:0] sampled_in, output wire [7:0] meta_probe")
    files["m1_input_sync.v"] = replace(sync, b"endmodule",
                                         b"    assign meta_probe = metastability_stage;\nendmodule")
    top = replace(files["project.v"], b"input wire rst_n", b"""input wire rst_n,
    output wire [49:0] snapshot, output wire [15:0] history_bits,
    output wire [64:0] frozen, output wire [8:0] receive, output wire [32:0] row,
    output wire [31:0] current_word""")
    top = replace(top, b"    wire load_mode =", b"""    wire [31:0] image_probe, zero_probe;
    wire [7:0] meta_probe;
    wire write_probe;
    wire load_mode =""")
    top = replace(top, b"    m1_program_store store (", b"""    m1_program_store store (
        .image_probe(image_probe), .zero_probe(zero_probe), .write_probe(write_probe),""")
    top = replace(top, b"    m1_input_sync input_sync (", b"""    m1_input_sync input_sync (
        .meta_probe(meta_probe),""")
    files["project.v"] = replace(top, b"endmodule", (HERE / "cut.svh").read_bytes()+b"\nendmodule")
    files["pair.sv"] = (HERE / "pair.sv").read_bytes()
    return files


WIDTHS = {"s": 50, "h": 16, "i": 33, "f": 65, "r": 9}


def signal(prefix, side):
    return ("" if prefix == "s" else prefix)+side


def where(pair):
    before, fetch = [], []
    for side, (old, new) in zip("xy", pair, strict=True):
        for label, bits in WIDTHS.items():
            value = old[label]
            before.append(f"{signal(label, side)} == {bits}'h{value:x}")
        before.append(f"pins == 8'h{new['h'] >> 8:x}")
        fetch.append(f"i{side} == 33'h{new['i']:x}")
    return (" && ".join(before)).encode(), (" && ".join(fetch)).encode()


def task(name, probes):
    files = observed()
    opts = {}
    if name != "projection":
        if name not in NEGATIVE:
            raise ValueError("unrecognized counterexample")
        before, after = where(probes[name])
        pair = stage.replace(files["pair.sv"], b"prior_probe = 1'b0", b"prior_probe = "+before)
        pair = stage.replace(pair, b"next_fetch = 1'b0", b"next_fetch = "+after)
        files["pair.sv"] = b"`define "+name.encode()+b"\n"+pair
        opts = dict(mode="bmc", expected="FAIL")
    return stage.Task(name, "payload_pair", files, depth=4, solver="smtbmc z3", **opts)
