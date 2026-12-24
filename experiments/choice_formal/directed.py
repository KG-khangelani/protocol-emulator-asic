# SPDX-License-Identifier: Apache-2.0
"""Witness harnesses and actual RTL perturbations for the A3 timing contract."""
from __future__ import annotations

from dataclasses import dataclass

from experiments.protocol_pack.run import require
from experiments.timed_choice import rtl

from . import cases
from .stage import ENGINE, TOP, Task, dense, replace


@dataclass(frozen=True)
class Mutation:
    public: bool
    before: bytes
    after: bytes
    label: str
    differences: dict


MUTATIONS = {
    "prefetch": Mutation(False, b"assign prefetch_pc = pc_next;", b"assign prefetch_pc = pc;",
                         "ordinary", {"prefetch_pc": 0}),
    "live-bus": Mutation(False, b"? loop_start : wait_failure_pc);",
                         b"? instruction[15:8] : wait_failure_pc);", "replaced", {"prefetch_pc": 0}),
    "publish": Mutation(True, b"(((state == Run) && instruction_valid && (opcode == OpHalt) &&",
                        b"(((state == Run) && instruction_valid && opcode == OpWaitPin &&"
                        b" instruction[25:24] == 3 && shift_bits_done == 7) ||"
                        b" ((state == Run) && instruction_valid && (opcode == OpHalt) &&",
                        "live", {"shift_result_write": 1}),
    "cleanup": Mutation(True, b"abort_to(pc);", b"/* stale loop and shift */", "clean",
                        dict(loop_active_status=1, loop_remaining_status=2, loop_end_status=21,
                             shift_active_status=1, shift_bits_done_status=7, f_phase=3)),
    "first-match": Mutation(True, b"if (wait_left == 16'd1)\n                            abort_to(",
                            b"if (wait_left == 16'd1 || latched_input == wait_level)\n"
                            b"                            abort_to(", "transient", {"prefetch_pc": 22}),
    "count-disabled": Mutation(True, b"if (ena) begin\n                case (state)",
                               b"if (ena || (state == Waiting && wait_timeout_jump && wait_timeout_skip))"
                               b" begin\n                case (state)", "paused", {"prefetch_pc": 21}),
    "invert": Mutation(True, b"abort_to((latched_input == wait_level) ? loop_start",
                       b"abort_to((latched_input != wait_level) ? loop_start",
                       "expiry", {"prefetch_pc": 21}),
}


def pack(widths, values):
    require(values.keys() <= widths.keys(), "unknown signal")
    data = mask = 0
    for name, bits in widths.items():
        val = values.get(name, 0)
        require(0 <= val < 1 << bits, "signal width " + name)
        data = (data << bits) | val
        mask = (mask << bits) | ((1 << bits) - 1 if name in values else 0)
    return mask, data


def trial(name):
    mutation = MUTATIONS.get(name)
    require(mutation or name in ("engine", "public"), "unknown witness")
    t = cases.public() if (mutation.public if mutation else name == "public") else cases.independent()
    if mutation:
        # Keep the original drive and expected observations through the fault.
        stop = t.labels[mutation.label]
        t.drives = t.drives[:stop+1]
        t.checks = {i: v for i, v in t.checks.items() if i <= stop}
        t.labels = {k: i for k, i in t.labels.items() if i <= stop}
    return t


def harness(t):
    n = sum(t.widths.values())
    m = 18 if t.public else 43
    width = m + 2*n
    cases_out = []
    for i, value in enumerate(t.drives):
        mask, data = pack(t.widths, t.checks.get(i, {}))
        item = (value << (2*n)) | (mask << n) | data
        cases_out.append(f"        10'd{i}: item = {width}'h{item:x};")
    require(len(cases_out) < 1024, "harness counter")
    if t.public:
        dut = f"""{dense.TOP} dut (.clk(clk), .rst_n(drive[17]), .ena(drive[16]),
        .ui_in(drive[15:8]), .uio_in(drive[7:0]), .f_probe(observed));"""
    else:
        dut = """m1_engine dut (.clk(clk), .rst_n(drive[42]), .ena(drive[41]),
        .instruction_valid(drive[40]), .instruction(drive[39:8]), .sampled_inputs(drive[7:0]),
        .tx_payload(8'ha5), .tx_payload_alt(8'h3c), .f_probe(observed));"""
    table = "\n".join(cases_out)
    return f"""module witness(input wire clk);
    reg [9:0] tick = 0;
    reg [{width-1}:0] item;
    always @* begin
        case (tick)
{table}
        default: item = 0;
        endcase
    end
    wire [{n-1}:0] observed, mask, expected;
    wire [{m-1}:0] drive;
    assign {{drive, mask, expected}} = item;
    {dut}
    reg good = 1;
    wire matched = (observed & mask) == expected;
    always @(posedge clk) begin
        tick <= tick + 1;
        good <= good && matched;
    end
    always @* begin
        assert (matched);
        cover (tick == {len(t.drives)-1} && good && matched);
    end
endmodule
""".encode()


def directed(name):
    t = trial(name)
    change = MUTATIONS.get(name)
    src = rtl.sources()
    engine = src[ENGINE]
    if change:
        engine = replace(engine, change.before, change.after)
    size = sum(t.widths.values())
    extra = f",\n    output wire [{size-1}:0] f_probe\n);".encode()
    end = ("assign f_probe = {" + ", ".join(t.widths) + "};\nendmodule").encode()
    hook = b"output wire [7:0] prefetch_pc\n);"
    if t.public:
        src[ENGINE] = replace(engine, hook, hook[:-3] + b",\n    output wire [1:0] f_phase\n);")
        src[ENGINE] = replace(src[ENGINE], b"endmodule",
                              b"assign f_phase = {phase_active, phase_prepared};\nendmodule")
        top = replace(src[TOP], b"input wire rst_n\n);", b"input wire rst_n" + extra)
        top = replace(top, b"    m1_engine engine (",
                      b"    wire [1:0] f_phase;\n    m1_engine engine (\n        .f_phase(f_phase),")
        src[TOP] = replace(top, b"endmodule", end)
        src = {**dense.vendor(), **src}
    else:
        src = {ENGINE: replace(replace(engine, hook, hook[:-3] + extra), b"endmodule", end)}
    src["witness.sv"] = harness(t)
    return Task(("mutant-" if change else "cover-") + name, "witness", src, len(t.drives),
                "bmc" if change else "cover", "FAIL" if change else "PASS", "btor btormc")


def witnesses():
    for name in ("engine", "public", *MUTATIONS):
        yield directed(name)
