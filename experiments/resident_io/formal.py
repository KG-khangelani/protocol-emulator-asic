# SPDX-License-Identifier: Apache-2.0
"""Drive symbolic checks against the exact production engine and compiled ROMs."""
from __future__ import annotations

from pathlib import Path
import re
import subprocess

from tools.assembler import assemble
from .firmware import HERE, event_profile, event_source, spi_source
from .traces import check


def serial_relations(image: dict, bits: int) -> str:
    """Candidate PC/receiver relations, proved with the protocol assertions.

    Use raw branch destinations to collect all compatible prefix weights.
    The receiver's oracle computes its own count and never consults this map.
    """
    rom = [int(w, 16) for w in image["words"]]
    weights, entries = {}, {}
    for symbol in range(1 << bits):
        pc, ones = 3, 0
        for depth in range(bits + 1):
            interval = 16
            if depth == bits:
                if rom[pc] == 0x40000000 or rom[pc] >> 29 == 3:
                    entries.setdefault(pc, set()).add(ones)
                    interval = 15
                    pc += 1 + ((rom[pc] >> 24) & 31)
                weights.setdefault((pc, depth, interval), set()).add(ones)
                break
            weights.setdefault((pc, depth, interval), set()).add(ones)
            branch = rom[pc + 1]
            sample = (symbol >> depth) & 1
            ones += sample
            pc = pc + 2 if sample == (branch >> 26) & 1 else (branch >> 16) & 255
    cases = {
        0: "mode == Idle && expected == 0",
        1: "mode == Start && left == (state == 1 ? wait_left+1 : 8) && expected == 0",
        2: "mode == Start && left == 1 && expected == 0",
    }
    for pc, possible in entries.items():
        allowed = " || ".join(f"ones == {n}" for n in sorted(possible))
        cases[pc] = f"mode == StopBit && expected == 0 && left == 16 && ({allowed})"
    for (pc, depth, interval), possible in weights.items():
        allowed = " || ".join(f"ones == {n}" for n in sorted(possible))
        mode = f"mode == Data && count == {bits-depth}" if depth < bits else "mode == StopBit"
        shape = f"{mode} && expected == 0 && ({allowed})"
        cases[pc] = shape + f" && left == (state == 1 ? wait_left+1 : {interval})"
        cases[pc+1] = shape + " && left == 1"
        if depth == bits:
            marker = rom[pc+2] & 255
            cases[pc+2] = f"mode == Mark && strobe == {marker} && expected == 0"
            cases[pc+3] = f"mode == Clear && strobe == {marker} && expected == strobe"
            cases[pc+4] = "mode == Guard && expected == 0"
            cases[pc+5] = "mode == Halt && expected == 0"
    end = len(rom)
    cases[end-5] = "mode == Mark && strobe == 64 && expected == 0"
    cases[end-4] = "mode == Clear && strobe == 64 && expected == strobe"
    cases[end-3] = "mode == BreakWait && expected == 0"
    cases[end-2] = "mode == Guard && expected == 0"
    cases[end-1] = "mode == Halt && expected == 0"
    lines = [f"{pc}: assert ({clause});" for pc, clause in sorted(cases.items())]
    return "\n".join(["case (pc)", *lines, "default: assert (0);", "endcase", ""])


def write_rom(job: Path, image: dict):
    words = image["words"]
    lines = [f"localparam [7:0] Length = 8'd{len(words)};", "always @* case (pc)"]
    lines.extend(f"8'd{i}: instruction = 32'h{word};" for i, word in enumerate(words))
    lines.append("default: instruction = 32'hffffffff;\nendcase")
    (job / "image.vh").write_text("\n".join(lines) + "\n", encoding="ascii")


def prove(folder: Path, name: str, image: dict, task: str) -> dict:
    job = folder / (name + "-" + task)
    job.mkdir()
    write_rom(job, image)
    failed_control = task == "mutant"
    mode = "bmc" if failed_control else task
    solver = "btor btormc" if mode == "cover" else "smtbmc bitwuzla"
    serial = name in ("parity", "majority")
    if mode == "prove":
        depth = 24 if name == "spi" else 4
    else:
        depth = 16 if failed_control else 185 if serial else 50
    relations = serial_relations(image, 9 if name == "parity" else 8) if serial else ""
    (job / "relations.vh").write_text(relations, encoding="ascii")
    extra = "-DINDUCTION" if mode == "prove" else ""
    spec = f"""[options]
mode {mode}
vcd_sim on
depth {depth}
timeout 600

[engines]
{solver}

[script]
read_verilog -formal -sv m1_engine.v
expose m1_engine/w:wait_timeout_jump m1_engine/w:wait_failure_pc m1_engine/w:phase_active m1_engine/w:phase_prepared
read_verilog -formal -sv {extra} -D{name.upper()} properties.sv
prep -top resident_properties
memory_map
opt -full

[files]
{HERE.parents[1] / 'src/m1_engine.v'}
{HERE / 'properties.sv'}
{HERE / 'strengthen.svh'}
image.vh
relations.vh
"""
    return run_sby(job, spec, mode, solver, depth, image=image,
                   failure=("properties", 10) if failed_control else None,
                   covers=3 if serial else 2)


def exchange(folder: Path, image: dict, *, control=False):
    job = folder / ("wrong-slot" if control else "spi-exchange")
    job.mkdir()
    if control:
        image = assemble(spi_source().replace("mask=0 value=0", "mask=0 value=0 payload=TX1"))
    write_rom(job, image)
    depth = 16 if control else 280
    spec = f"""[options]
mode bmc
depth {depth}
vcd_sim on
timeout 900

[engines]
btor btormc

[script]
read_verilog -formal -sv m1_engine.v exchange.sv
prep -top exchange
memory_map
opt -full

[files]
{HERE.parents[1] / 'src/m1_engine.v'}
{HERE / 'exchange.sv'}
image.vh
"""
    return run_sby(job, spec, "bmc", "btor btormc", depth, image=image,
                   failure=("exchange", 6) if control else None)


def payload(folder: Path, *, control=False):
    job = folder / ("payload-production" if control else "payload-gpio5")
    job.mkdir()
    rtl = HERE.parents[1] / "src/m1_engine.v" if control else folder / "gpio5.v"
    mode, depth = ("bmc", 7) if control else ("prove", 4)
    extra = "-DCONTROL" if control else ""
    spec = f"""[options]
mode {mode}
depth {depth}
vcd_sim on
timeout 180

[engines]
smtbmc bitwuzla

[script]
read_verilog -formal -sv {rtl.name}
expose m1_engine/w:wait_timeout_jump m1_engine/w:wait_failure_pc
read_verilog -formal -sv {extra} payload.sv
prep -top payload
opt -full

[files]
{rtl}
{HERE / 'payload.sv'}
"""
    return run_sby(job, spec, mode, "smtbmc bitwuzla", depth,
                   failure=("payload", 3) if control else None)


def run_sby(job, spec, mode, solver, depth, *, image=None, failure=None, covers=0):
    (job / "check.sby").write_text(spec, encoding="utf-8")
    with (job / "run.log").open("wb") as log:
        proc = subprocess.run(["sby", "-f", "check.sby"], cwd=job, stdout=log,
                              stderr=subprocess.STDOUT, timeout=960)
    status = (job / "check/status").read_text(encoding="utf-8").split()[0]
    log = (job / "run.log").read_text(encoding="utf-8")
    result = dict(status=status, mode=mode, engine=solver, depth=depth)
    if image:
        result["binary_sha256"] = image["binary_sha256"]
    if failure:
        name, step = failure
        check(proc.returncode == 2 and status == "FAIL" and
              (job / "check/engine_0/trace.vcd").stat().st_size > 0 and
              re.search(rf"failed assertion .*{name}\.sv:.* step {step}\b", log),
              f"missing expected counterexample in {job}")
        result["counterexample_step"] = step
    else:
        check(proc.returncode == 0 and status == "PASS", f"formal {status} in {job}")
        if mode == "prove":
            check("successful proof by k-induction" in log, f"induction missing in {job}")
        if mode == "cover":
            # A witness for a later cover can revisit an earlier one.
            reached = {}
            for claim, step in re.findall(r"reached cover statement (\S+) at .* step (\d+)", log):
                reached[claim] = min(int(step), reached.get(claim, int(step)))
            check(len(reached) == covers, f"cover claims missing in {job}")
            result["reached_steps"] = sorted(reached.values())
        if mode == "bmc":
            count = log.count(f"at bound k = {depth-1} UNSATISFIABLE")
            check(count == 8, f"missing bounded properties in {job}")
            result.update(assertions=count, byte_pairs=65536, schedules=65536)
    print(f"{job.name} {status}" + (" (expected)" if failure else ""), flush=True)
    return result


def mutant():
    src = event_source(event_profile("detector"))
    check(src.count("WAIT cycles=5") == 1, "exposure control moved")
    return assemble(src.replace("WAIT cycles=5", "WAIT cycles=4"))
