# SPDX-License-Identifier: Apache-2.0
"""Derive B2 from the isolated B1 implementation. No new memory, ports on the chip, or state."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from experiments.protocol_pack.run import fresh_output
from experiments.resident_io.traces import check
from experiments.timed_rows import rtl as base
from tools.production_sram import verify

ID = 0xb2
TARGET = "rows255-b2"
HERE = Path(__file__).resolve().parent
ENGINE = base.ENGINE


def edit(raw, before, after, count=1):
    check(raw.count(before) == count, ("different B1 source", before))
    return raw.replace(before, after)


def engine(raw):
    raw = edit(raw, b"// B1.", b"// B2.")
    raw = edit(raw, b"localparam [", b"localparam reg [", 3)
    raw = edit(raw, b" || (rule == Act && bad_action);", b" ||\n                 (rule == Act && bad_action);")
    raw = edit(raw, b"    output wire shift_result_write,",
               b"    output wire stage_write,\n    output wire shift_result_write,")
    raw = edit(raw, b"(action == Take && operand[0]) || ", b"")
    return edit(raw, b"    assign shift_result_write =",
                b"    assign stage_write = taking && operand[0];\n    assign shift_result_write =")


def store(raw):
    raw = edit(raw, b"    input wire shift_result_write,",
               b"    input wire stage_write, input wire [7:0] stage_byte,\n    input wire shift_result_write,")
    return edit(raw, b"            if (shift_result_write) begin",
                b"            if (stage_write) tx_payload <= stage_byte;\n"
                b"            if (shift_result_write) begin")


def wrapper(raw):
    raw = edit(raw, b"8'hb1", b"8'hb2", 2)
    raw = edit(raw, b"    wire shift_result_write;", b"    wire shift_result_write;\n    wire stage_write;")
    raw = edit(raw, b"        .register_select(data_store_selected),",
               b"        .stage_write(stage_write), .stage_byte(scratch),\n"
               b"        .register_select(data_store_selected),")
    raw = edit(raw, b"        .scratch(scratch),", b"        .stage_write(stage_write),\n        .scratch(scratch),")
    return edit(raw, b"wait_left, program_length, scratch, rx_result", b"wait_left, program_length, rx_result")


def sources():
    data = base.sources()
    for name, change in {"m1_engine.v": engine, "m1_data_store.v": store, "project.v": wrapper}.items():
        data[name] = change(data[name])
    return data


def identities():
    return {n: sha256(code).hexdigest() for n, code in sources().items()}


def write(folder):
    verify()
    out = fresh_output(folder)
    for name, data in sources().items():
        (out / name).write_bytes(data)
    return identities()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    print(write(cli.parse_args().out))
