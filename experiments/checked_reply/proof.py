# SPDX-License-Identifier: Apache-2.0
"""Prove the alternating SE0 and J checks on each symbolic endpoint ROM."""
from __future__ import annotations

from pathlib import Path

from experiments.resident_io.formal import run_sby, write_rom
from experiments.resident_io.traces import check
from experiments.token_reply import proof as baseline
from .firmware import compile_endpoint

HERE = Path(__file__).resolve().parent
REPRESENTATIVES = baseline.REPRESENTATIVES
specialize = baseline.specialize


def concrete(payload):
    return compile_endpoint(payload & 127, payload >> 7).image


def observations(length):
    """Reuse G20 through the last data cell. The new observer takes over at FirstZero."""
    first = 16 + (100*(length-18)+1)//3
    return f"localparam [9:0] FirstZero = {first};\n" + baseline.observations(length)


def relations(program):
    """Candidate assertions linking physical instructions to the observer clock.

    For a loop of period P, age + P * remaining is constant at each issue
    point across all iterations. Waiting adds wait_left to the same sum.
    Derive these invariants from the ROM, independently of the pin oracle.
    """
    words = [int(word, 16) for word in program["words"]]
    reply, drain = (program["labels"][key] for key in ("reply", "drain"))
    claims = {}

    def emit(pc, mode, condition, control="!loop"):
        check(pc not in claims, "overlapping instruction ranges")
        claims[pc] = f"{pc}: assert (mode == {mode} && {control} && ({condition}));"

    def ticks(pc):
        word = words[pc]
        return 1 + (word & 65535 if word >> 16 == 0x4000 else 0)

    def timed(pc, mode, due, duration, control="!loop", clock="age"):
        clause = f"(state == 0 && {clock} == {due})"
        if duration > 1:
            clause += f" || (state == 1 && {clock} + wait_left == {due + duration})"
        emit(pc, mode, clause, control)

    def sequence(mode, pc, stop, age):
        while pc < stop:
            word = words[pc]
            timed(pc, mode, age, ticks(pc))
            age += ticks(pc)
            pc += 1
            if word >> 29 == 3:
                end, count = pc + ((word >> 24) & 31), word & 255
                check(pc < end <= stop and count, "unexpected loop")
                period = sum(ticks(i) for i in range(pc, end))
                control = (f"loop && first == {pc} && last == {end} && "
                           f"remaining > 0 && remaining <= {count}")
                age += period * count
                offset = 0
                for i in range(pc, end):
                    timed(i, mode, age + offset, ticks(i), control, f"age + {period} * remaining")
                    offset += ticks(i)
                pc = end

    emit(0, "Idle", "age == 0 && !state[1]")
    sequence("Head", 1, 35, 1)
    timed(35, "Lock", 0, 31)
    sequence("Body", 36, reply, 1)
    sequence("Tx", reply, drain, 0)
    emit(drain, "Seek", "age == 0 && !state[1]")
    timed(drain+1, "Quiet", 0, 246)
    emit(drain+2, "Check", "age == 0 && state == 0")
    emit(drain+3, "Stop", "age == 0 && state != 1")
    check(set(claims) == set(range(len(words))), "missing instruction relation")
    return "\n".join(["case (pc)", *claims.values(), "default: assert (0);", "endcase", ""])


def prove(out, length, task):
    job = out / f"proof-{length}-{task}"
    job.mkdir()
    image = concrete(REPRESENTATIVES[length])
    if task == "mutant":
        # Repeat the G20 premature drive with no auxiliary invariant enabled.
        image["words"][3] = "00030301"
    write_rom(job, image)
    includes = dict(observations=observations(length), relations=relations(image),
                    symbolic=baseline.symbolic(length), examples=baseline.witnesses(length))
    for name, text in includes.items():
        (job / f"{name}.vh").write_text(text, encoding="ascii")
    mode = "bmc" if task == "mutant" else task
    depth = {"bmc": 24, "prove": 4, "cover": 2070}[mode]
    solver = "smtbmc bitwuzla" if mode == "prove" else "btor btormc"
    extra = {"prove": "-DINDUCTION", "cover": "-DDIRECTED_COVER", "bmc": ""}[mode]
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
