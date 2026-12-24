# SPDX-License-Identifier: Apache-2.0
"""Inject a single data-order or ownership error and demand its first public discrepancy."""
from __future__ import annotations

from experiments.timed_choice.assembler import bind
from experiments.timed_rows import controls as base
from . import hdl, model, rtl, workloads

CHANGES = {
    "late": ("project.v", b".stage_byte(scratch)", b".stage_byte(shift_result_data)"),
    "absent": ("m1_engine.v", b"stage_write = taking && operand[0]", b"stage_write = 1'b0"),
    "paused": ("m1_engine.v", b"stage_write = taking && operand[0]",
               b"stage_write = rst_n && instruction_valid && rule == Act && action == Take && operand[0]"),
    "early": ("project.v", b".shift_result_data(shift_result_data), .data_out",
              b".shift_result_data(scratch), .data_out"),
    "clear": ("m1_data_store.v", b"if (stage_write) tx_payload <= stage_byte;",
              b"if (stage_write) begin tx_payload <= stage_byte; rx_valid <= 1'b0; end"),
}


def control(name):
    tr = model.Trace()
    before = ["LITERAL value=84"]
    if name == "clear":
        before.append("TAKE rx=0 bit=0 commit=1")
    tr.load(name, workloads.image(*before, f"STAGE rx=0 bit=0 commit={int(name != 'clear')}", "HALT", idle=1))
    for _ in before:
        tr.edge(1)
    tr.edge(1, ui=0x61, enable=name != "paused")
    diff = dict(late=dict(status=85), absent=dict(status=150), paused=dict(status=84),
                early=dict(rx=84), clear=dict(valid=0))
    return tr, diff[name]


def mutate(data, name):
    file, before, after = CHANGES[name]
    data[file] = rtl.edit(data[file], before, after)


def run(name, out=None):
    file = CHANGES[name][0]
    execute = bind(base.run, rtl=rtl, hdl=hdl, ENGINE=file, control=control, mutate=mutate)
    result = execute(name, out)
    result["altered_file"] = file
    result["altered_sha256"] = result.pop("altered_engine_sha256")
    return result
