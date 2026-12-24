# SPDX-License-Identifier: Apache-2.0
"""Relate three symbolic production-engine programs to a clocked pin observer."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from experiments.resident_io.formal import run_sby, write_rom
from experiments.resident_io.traces import check
from experiments.token_stream.peer import encode, field
from .certificate import IN
from .firmware import compile_endpoint

HERE = Path(__file__).resolve().parent
REPRESENTATIVES = {35: 0, 36: 2047, 37: 1343}


def concrete(payload):
    return compile_endpoint(payload & 127, payload >> 7).image


def specialize(template, symbols):
    """Specialize the same symbolic word overlay that is proved in monitor.sv."""
    words = [int(x, 16) for x in template["words"]]
    for i, symbol in enumerate(symbols[16:-3]):
        check(symbol in (1, 2), "ordinary J or K required")
        for p in (0, 1):
            pc = 40 + 3*i + p
            words[pc] = (words[pc] & ~(1 << 26)) | ((symbol >> p) & 1) << 26
    return [f"{w:08x}" for w in words]


def symbolic(length):
    lines = ["always @* begin", "word = instruction;", "case (pc)"]
    for i in range(length-19):
        for pin in (0, 1):
            expression = ("!" if pin else "") + f"pattern[{i}]"
            lines.append(f"8'd{40+3*i+pin}: word[26] = {expression};")
    return "\n".join([*lines, "default: ;", "endcase", "end", ""])


def witnesses(length):
    """Cover only. A nominal peer, or a short invalid sequence followed by a runt."""
    cells = encode(field(REPRESENTATIVES[length]), pid=IN)[0]
    pattern = sum((v & 1) << i for i, v in enumerate(cells[16:-3]))
    lines = [f"localparam [17:0] pattern = {pattern};", "reg [11:0] tick = 0;",
             "always @(posedge clk) tick <= tick + 1'b1;", "(* anyconst *) reg invalid;",
             "reg [7:0] pins;", "always @* begin", "pins = 2;",
             "if (invalid) begin",
             "    if (tick == 1 || tick == 19) pins = 1;",
             "end else begin"]
    for i, value in enumerate(cells):
        lo, hi = 1 + 100*i//3, 1 + 100*(i+1)//3
        lines.append(f"    if (tick >= {lo} && tick < {hi}) pins = {value};")
    return "\n".join([*lines, "end", "end", ""])


def observations(length):
    """Expected samples from the separate packet oracle, indexed by time only."""
    sync_in = encode("", pid=IN)[0][:16]
    lines = [f"localparam [9:0] FinalSample = {16+(100*(length-16)+1)//3};",
             "always @* begin", "mismatch = 0;"]
    for mode, start, stop in (("Head", 0, 15), ("Body", 15, length)):
        lines.extend([f"if (mode == {mode}) begin", "case (age)"])
        for i in range(start, stop):
            if i < 6:
                t = 16 + 33*i + i//2
            elif i < 15:
                t = 217 + 33*(i-6) + (i-6)//3
            else:
                t = 16 + (100*(i-15)+1)//3
            for p in range(1 if i == length-1 else 2):
                if i < 16 or i >= length-3:
                    value = sync_in[i] if i < 16 else (2 if i == length-1 else 0)
                    bit = f"1'b{(value >> p) & 1}"
                else:
                    bit = ("!" if p else "") + f"pattern[{i-16}]"
                lines.append(f"10'd{t+p}: mismatch = pins[{p}] != {bit};")
        lines.extend(["default: ;", "endcase", "end"])
    return "\n".join([*lines, "end", ""])


def relations(program):
    """Candidate invariant only. Neither the oracle nor the inputs consult it."""
    words = [int(x, 16) for x in program["words"]]
    drain, reply = (program["labels"][k] for k in ("drain", "reply"))
    claims = defaultdict(list)

    def emit(pc, mode, when, in_loop="!loop"):
        claims[pc].append(f"(mode == {mode} && {in_loop} && ({when}))")

    def sequence(mode, start, end, initial):
        t, pc = initial, start
        def add(i, current, loop="!loop"):
            cycles = 1 + (words[i] & 65535 if words[i] >> 16 == 0x4000 else 0)
            when = f"(state == 0 && age == {current})"
            if cycles > 1:
                when += f" || (state == 1 && age + wait_left == {current + cycles})"
            emit(i, mode, when, loop)
            return current + cycles

        while pc < end:
            word = words[pc]
            t = add(pc, t)
            pc += 1
            if word >> 29 == 3:
                limit = pc + ((word >> 24) & 31)
                for count in range(word & 255, 0, -1):
                    live = f"loop && first == {pc} && last == {limit} && remaining == {count}"
                    for i in range(pc, limit):
                        t = add(i, t, live)
                pc = limit

    for pc, mode in ((0, "Idle"), (drain, "Seek")):
        emit(pc, mode, "age == 0 && !state[1]")
    for pc, mode in ((35, "Lock"), (drain-1, "Guard"), (drain+1, "Quiet")):
        emit(pc, mode, f"state == 0 && age == 0 || state == 1 && age + wait_left == {(words[pc] & 65535)+1}")
    for pc, mode in ((drain+2, "Check"), (len(words)-2, "Done")):
        emit(pc, mode, "age == 0 && state == 0")
    for pc in (drain+3, len(words)-1):
        emit(pc, "Stop", "age == 0 && state != 1")
    sequence("Head", 1, 35, 1)
    sequence("Body", 36, drain-1, 1)
    sequence("Tx", reply, len(words)-2, 0)
    check(set(claims) == set(range(len(words))), "missing PC")
    return "\n".join(["case (pc)", *[f"{pc}: assert ({' || '.join(conditions)});"
                      for pc, conditions in sorted(claims.items())], "default: assert (0);", "endcase", ""])


def prove(out, length, task):
    job = out / f"proof-{length}-{task}"
    job.mkdir()
    program = concrete(REPRESENTATIVES[length])
    if task == "mutant":
        # Turn the first K check into a premature drive. Require a public
        # output assertion to fail even without the auxiliary invariant.
        program["words"][3] = "00030301"
    write_rom(job, program)
    for name, text in (("observations", observations(length)), ("relations", relations(program)),
                       ("symbolic", symbolic(length))):
        (job / f"{name}.vh").write_text(text, encoding="ascii")
    mode = "bmc" if task == "mutant" else task
    depth = {"bmc": 24, "prove": 4, "cover": 2070}[mode]
    solver = "smtbmc bitwuzla" if mode == "prove" else "btor btormc"
    extra = {"prove": "-DINDUCTION", "cover": "-DDIRECTED_COVER", "bmc": ""}[mode]
    (job / "examples.vh").write_text(witnesses(length), encoding="ascii")
    spec = f"""[options]
mode {mode}
depth {depth}
vcd_sim on
timeout 780

[engines]
{solver}

[script]
read_verilog -formal -sv m1_engine.v
expose m1_engine/w:wait_timeout_jump m1_engine/w:wait_failure_pc
read_verilog -formal -sv {extra} monitor.sv
prep -top monitor
memory_map
opt -full

[files]
{HERE.parents[1] / 'src/m1_engine.v'}
{HERE / 'monitor.sv'}
image.vh
observations.vh
relations.vh
symbolic.vh
examples.vh
"""
    return run_sby(job, spec, mode, solver, depth, covers=4,
                   failure=("monitor", 19) if task == "mutant" else None)
