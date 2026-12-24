# SPDX-License-Identifier: Apache-2.0
"""A3. Spend a reserved WAIT_PIN encoding on one exact-time two-target choice."""
from hashlib import sha256

from experiments.dense_store import rtl as dense
from experiments.isa_pareto.run_pareto import replace_once
from experiments.resident_io.traces import check

ID = 0xa3
TARGET = "dense255-a3"
ISSUE = """                                if (instruction[25:24] == 2'b11) begin
                                    // BRANCH_AT clears pending work, then borrows the idle loop-start byte.
                                    abort_to(pc);
                                    state_next = Waiting;
                                    wait_left_next = {7'd0, instruction[7:0], 1'b1};
                                    wait_is_input_next = 1'b1;
                                    wait_pin_next = instruction[29:27];
                                    wait_level_next = instruction[26];
                                    wait_timeout_skip_next = 1'b1;
                                    wait_timeout_jump_next = 1'b1;
                                    wait_failure_pc_next = instruction[23:16];
                                    loop_start_next = instruction[15:8];
                                end else if (!wait_pin_valid) begin"""

CHOICE = """                    end else if (wait_is_input && wait_timeout_skip && wait_timeout_jump) begin
                        if (wait_left == 16'd1)
                            abort_to((latched_input == wait_level) ? loop_start : wait_failure_pc);
                        else
                            wait_left_next = wait_left - 16'd1;
                    end else if (wait_is_input && (latched_input == wait_level)) begin"""


def engine(data):
    code = data.decode("ascii")
    code = replace_once(code, "                                if (!wait_pin_valid) begin", ISSUE, "select mode")
    code = replace_once(code, "                    end else if (wait_is_input && (latched_input == wait_level)) begin",
                        CHOICE, "count then sample")
    return code.encode("ascii")


def sources():
    files = dense.sources("seven")
    files["m1_engine.v"] = engine(files["m1_engine.v"])
    check(files["project.v"].count(b"8'ha2") == 2, "A2 interface changed")
    files["project.v"] = files["project.v"].replace(b"8'ha2", b"8'ha3")
    return files


def identities():
    return {k: sha256(v).hexdigest() for k, v in sources().items()}
