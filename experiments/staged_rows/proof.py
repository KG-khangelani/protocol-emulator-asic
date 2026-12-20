# SPDX-License-Identifier: Apache-2.0
"""B2 against B1, and independent data timing inside the top and the observed SRAM."""
from __future__ import annotations

from experiments.dense_formal import stage as base
from experiments.resident_io.traces import check
from experiments.timed_choice.assembler import bind
from experiments.timed_rows import proof as b1
from . import rtl

HERE = rtl.HERE


def compatible():
    old = base.replace(rtl.ENGINE.read_bytes(), b"module m1_engine (", b"module reference_b1 (")
    files = {"reference_b1.v": old, "m1_engine.v": rtl.sources()["m1_engine.v"],
             "compatible.sv": (HERE / "compatible.sv").read_bytes()}
    return base.Task("compatible", "compatible", files, depth=4)


def integrated(memory):
    original = b1.integrated(memory)
    files = dict(original.files)
    data = rtl.sources()
    check(files["m1_input_sync.v"] == data["m1_input_sync.v"] and
          data[base.STORE] == rtl.base.sources()[base.STORE], "B2 changed sync or program store")
    # Keep the complete B1 loader proof, changing both of its expected ID values.
    top = base.replace(files["project.v"], rtl.base.sources()["project.v"].split(b"endmodule")[0],
                       data["project.v"].split(b"endmodule")[0])
    top = rtl.edit(top, b"8'hb1", b"8'hb2", 2)
    top = base.replace(top, (b1.choice.HERE / "top.svh").read_bytes(), (HERE / "data.svh").read_bytes())
    files.update({"project.v": top, "m1_engine.v": data["m1_engine.v"], "m1_data_store.v": data["m1_data_store.v"]})
    return base.Task(original.name, base.TOP, files, depth=original.depth)


def tasks():
    return [compatible(), integrated(False), integrated(True)]


MODELS = {
    "compatible": (4, [4, 3, 2], "cb35a86b484cebd4aacdb3ff4013f3d11e4919820fa861790b5fa50ebbca929c"),
    "top": (63, [6, 5, 4, 3], "23f40fcb7e1b2b68e3803696b6fdc75580b881f071a636a5f5ce765412938bdb"),
    "memory": (84, [6, 5, 4, 3], "bc1c1d1be151fe510ea55d542343bea3a0692463386c95b19b0b24057171b708"),
}

# Apply the same file, model, assertions, assumptions and engine-run checks as B1.
audit = bind(b1.audit, MODELS=MODELS)
run = bind(b1.run, tasks=tasks, audit=audit)
