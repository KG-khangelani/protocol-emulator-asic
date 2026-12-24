# SPDX-License-Identifier: Apache-2.0
"""Subtract four operation classes from the isolated E0072 engine."""
from hashlib import sha256
import json

from experiments.isa_pareto.run_pareto import make_variant_engine, replace_once
from experiments.protocol_pack.run import ROOT
from experiments.resident_io.traces import check
from experiments.spi_window.hdl import KEY, OLD
from tools.production_sram import verify


def original():
    verify()
    source = (ROOT / "src/m1_engine.v").read_text(encoding="ascii")
    source = make_variant_engine(source, KEY)
    ref = json.loads(OLD.read_bytes())["variants"][KEY]["m1_engine_sha256"]
    check(sha256(source.encode("ascii")).hexdigest() == ref, "experimental core changed")
    return source.encode("ascii")


def engine(*, constant=True):
    source = original().decode("ascii")
    for key in ("no_phase", "no_burst"):
        source = make_variant_engine(source, key)
    source = replace_once(source, "wire wait_valid = (instruction[29:16] == 14'b0);",
                          "wire wait_valid = 1'b0;", "no immediate wait")
    source = replace_once(source, "wire shift_manual_valid = !instruction_shift_burst &&",
                          "wire shift_manual_valid = !instruction[21] &&", "retain burst exclusion")
    if constant:
        source = replace_once(source, "    reg [15:0] shift_period;",
                              "    wire [15:0] shift_period = 16'd0;", "constant shift period")
        source = replace_once(source, "        shift_period <= shift_period_next;\n", "", "constant period")
    return source.encode("ascii")
