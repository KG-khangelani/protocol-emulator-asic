# SPDX-License-Identifier: Apache-2.0
"""Generate B1 in isolation. Keep the dense loader, data store and synchronizer unchanged."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from experiments.dense_store import rtl as dense
from experiments.protocol_pack.run import fresh_output
from experiments.resident_io.traces import check
from tools.production_sram import verify

ID = 0xb1
TARGET = "rows255-b1"
HERE = Path(__file__).resolve().parent
ENGINE = HERE / "engine.v"


def splice(text, first, last, change):
    check(text.count(first) == text.count(last) == 1, "wrapper anchors changed")
    i, j = text.index(first), text.index(last)
    check(i < j, "wrong anchor order")
    return text[:i]+change+text[j:]


def wrapper(raw):
    code = raw.decode("ascii")
    check(code.count("8'ha2") == 2, "unexpected ID checks")
    code = code.replace("8'ha2", "8'hb1")
    code = splice(code, "    wire wait_is_input_status;", "    wire [7:0] tx_payload;", "    wire [7:0] scratch;\n")
    code = splice(code, "    wire shift_active_status;", "    wire shift_result_write;", "")
    code = splice(code, "        .wait_is_input_status", "        .shift_result_data(shift_result_data)\n",
                  "        .scratch(scratch), .shift_result_write(shift_result_write),\n")
    code = splice(code, "    wire _unused =", "endmodule",
                  "    wire _unused = &{wait_left, program_length, scratch, rx_result, rx_valid, 1'b0};\n")
    return code.encode("ascii")


def sources():
    data = dense.sources("seven")
    data["project.v"] = wrapper(data["project.v"])
    data["m1_engine.v"] = ENGINE.read_bytes()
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
