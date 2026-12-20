# SPDX-License-Identifier: Apache-2.0
"""Inductive framing, pin effects and the surviving instruction subset."""
from pathlib import Path

from experiments.four_op.proof import EXPOSE
from experiments.protocol_pack.run import ROOT, digest
from experiments.resident_io.formal import run_sby, write_rom
from experiments.resident_io.traces import check

HERE = Path(__file__).resolve().parent
RTL = ROOT / "src/m1_engine.v"


def task(out, label, top, *, mode="prove", depth=4, flags="", extra=(), image=None, step=None, covers=0):
    job = (out / label).resolve()
    job.mkdir()
    files = [RTL, HERE / (top+".sv"), *extra]
    if image:
        write_rom(job, image)
        files.append(job / "image.vh")
    use_smt = mode == "prove" or (mode == "cover" and top == "projection")
    engine = "smtbmc bitwuzla" if use_smt else "btor btormc"
    resource = "\n".join(map(str, files))
    candidate = ""
    if top == "projection":
        candidate = "read_verilog -formal -sv seven.v\nexpose "+EXPOSE.replace("m1_engine/", "seven/")
    spec = f"""[options]
mode {mode}
depth {depth}
timeout 840
vcd_sim on

[engines]
{engine}

[script]
read_verilog -formal -sv m1_engine.v
expose {EXPOSE}
{candidate}
read_verilog -formal -sv {flags} {top}.sv
prep -top {top}
memory_map
opt -full

[files]
{resource}
"""
    return run_sby(job, spec, mode, engine, depth, image=image, covers=covers,
                   failure=(top, step) if step is not None else None)


def profile(program):
    kind, n = program.params["kind"], program.params["training"]
    check((1 <= n <= 51) or (n == 0 and kind == "pin"), "unsupported induction length")
    declarations = f"""localparam [9:0] Train = 10'd{10*n};
localparam Burst = 1'b{int(kind in ("burst", "pin"))};
localparam TimerPin = 1'b{int(kind == "pin")};
localparam Split = 1'b{int(kind == "split")};
"""
    return declarations.encode("ascii")


def waveform(out, label, program):
    folder = (out / ("profile-"+label)).resolve()
    folder.mkdir()
    file = folder / "profile.vh"
    file.write_bytes(profile(program))
    return dict(task(out, label+"-prove", "cells", image=program.image, extra=[file]),
                profile_sha256=digest(file))


def derivative(label="seven", *, mutant=False):
    from hashlib import sha256
    import json
    from experiments.isa_pareto.run_pareto import make_variant_engine
    from experiments.spi_window.hdl import OLD

    key = "minimal_complete_7op"
    source = make_variant_engine(RTL.read_text(encoding="ascii"), key)
    original = sha256(source.encode("ascii")).hexdigest()
    check(original == json.loads(OLD.read_bytes())["variants"][key]["m1_engine_sha256"], "E0072 drift")
    if mutant:
        check(source.count("!instruction[21] &&") == 2, "wrong drive and sample selector count")
        source = source.replace("!instruction[21] &&", "!instruction_shift_burst &&")
    if label != "m1_engine":
        check(source.count("module m1_engine ") == 1, "engine declaration")
        source = source.replace("module m1_engine ", "module "+label+" ")
    return original, source


def projection(out, mode):
    folder = (out / ("decoder-"+mode)).resolve()
    folder.mkdir()
    rtl = folder / "seven.v"
    original, code = derivative(mutant=mode == "bmc")
    rtl.write_bytes(code.encode("ascii"))
    depth = 24 if mode == "cover" else 6
    return dict(task(out, "pair-"+mode, "projection", mode=mode, depth=depth, extra=[rtl],
                     step=2 if mode == "bmc" else None, covers=4), baseline_sha256=original,
                comparison_sha256=digest(rtl))


def check_all(out, programs):
    waveforms = {k: waveform(out, k, p) for k, p in programs.items()}
    local = dict(proof=task(out, "effects", "effects", depth=6),
                 examples=task(out, "examples", "effects", mode="cover", depth=10, covers=5),
                 drain=task(out, "drain", "effects", mode="bmc", depth=6,
                            flags="-DDENY_OPEN_DRAIN", step=3),
                 loop=task(out, "loop", "effects", mode="bmc", depth=6, flags="-DDENY_REPEAT", step=4))
    return dict(waveforms=waveforms, local=local, projection={
        mode: projection(out, mode) for mode in ("prove", "cover", "bmc")})
