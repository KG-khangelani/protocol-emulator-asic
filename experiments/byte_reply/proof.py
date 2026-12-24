# SPDX-License-Identifier: Apache-2.0
"""Check a full arbitrary byte, independent SPI data and repeated service on the actual sequencer."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256

from experiments.dense_store.rtl import sources
from experiments.four_op.proof import EXPOSE
from experiments.isa_pareto.run_pareto import replace_once
from experiments.resident_io.formal import run_sby, write_rom
from experiments.resident_io.traces import check
from experiments.serial_spi.proof import HERE as G32
from . import paths

TEMPLATE = G32 / "bridge.sv"


def mask(values):
    return format(sum(1 << n for n in set(values)), "064x")


def intervals(program, info):
    """For each dispatch PC, yield candidate invariants on position and possible commands."""
    visits = defaultdict(lambda: defaultdict(set))
    rom = paths.words(program)
    for value, decision in enumerate(program.table):
        _, route = paths.walk(rom, value, program.period, info["ready"], decision)
        for pc, t, after in route:
            if not t or t > info["stop_center"]:
                continue
            visits[pc][t, after].add(value)
    lut, cases = [], []
    for pc in sorted(visits):
        choices = []
        for j, ((t, stop), values) in enumerate(sorted(visits[pc].items())):
            name = f"set_{pc}_{j}"
            lut.append(f"    wire [255:0] {name} = 256'h{mask(values)};")
            interval = f"(at_tick == {t} && state == 0)"
            if stop > t+1:
                interval += (f" || (at_tick > {t} && at_tick < {stop} && "
                             f"state == 1 && left + at_tick == {stop})")
            choices.append(f"({name}[symbol[7:0]] && ({interval}))")
        cases.append(f"                        8'd{pc}: assert (" + " || ".join(choices)+");")
    return "\n".join(lut), "\n".join(cases)


def monitor(program):
    """Reuse only the checked G32 peer and its retry/arm invariants. Replace all serial timing and decisions."""
    info = paths.evaluate(program)
    check(program.period == 16 and info["bad"] < 251, "P16 proof layout")
    a, b = info["ready"]
    check(40 <= b-a <= 60 and a < 215 and b < 220, "overlapping service regions")
    src = TEMPLATE.read_text(encoding="ascii")
    anchors = (
        ("pc >= 82 ? 82 : 24", f"pc >= {b} ? {b} : {a}"),
        ("if (pc >= 123)", f"if (pc >= {info['bad']+2})"),
        ("tick >= 166", "tick >= 150"), ("tick < 188", "tick < 172"),
        ("tick >= 195", "tick >= 179"), ("tick >= 202", "tick >= 186"),
        ("wire [10:0] packet = {1'b1, symbol, 1'b0};", "wire [9:0] packet = {1'b1, symbol[7:0], 1'b0};"),
        ("wire even = ~^symbol;",
         f"wire [255:0] truth = 256'h{mask(i for i,t in enumerate(program.table) if t)};\n"
         "    wire even = truth[symbol[7:0]];"),
        ("serviced ? 9'd1 : 9'd0", f"serviced ? 9'd{program.table.index(0)} : 9'd{program.table.index(1)}"),
        ("if (pos == 10) mode", "if (pos == 9) mode"),
        ("mode == Serial && pos == 10", "mode == Serial && pos == 9"),
    )
    for old, new in anchors:
        src = replace_once(src, old, new, "bridge peer")
    definitions, cases = intervals(program, info)
    start = src.index("    // PC, shift and wait invariants")
    end = src.index("    wire listening =", start)
    src = src[:start] + definitions + f"""
    wire [7:0] at_tick = {{pos, age}};
    wire [7:0] arm = even ? {b} : {a};
""" + src[end:]
    start = src.index("                assert (pos <= 10);")
    end = src.index("            Gap: assert", start)
    src = src[:start] + """
                assert (pos <= 9);
                if (at_tick == 0) assert (pc == 0);
                else if (pos == 9 && age > 8) begin
                    if (age <= 11) assert (pc == arm+age-10 && state == 0);
                    else assert (pc == arm+1 && state == 1 && left+age == 92);
                end else begin
                    case (pc)
""" + cases + """
                        default: assert (0);
                    endcase
                end
            end
""" + src[end:]
    return src.replace("even", "choose_first").encode("ascii")


def rom(program, step):
    image = program.image
    if step is not None:
        # Change only the successful arm's DRIVE. The oracle and all
        # instruction timing expectations remain those of the original.
        pc = paths.evaluate(program)["ready"][1]+3
        raw = list(image["words"])
        check(raw[pc] == "b6480000", "unexpected live TX0 selection")
        raw[pc] = "b6480002"
        image = dict(image, words=raw,
                     binary_sha256=sha256(b"".join(int(w, 16).to_bytes(4, "little") for w in raw)).hexdigest())
    return image


def job(out, program, name, mode, depth, *, safety=False, covers=0, step=None, kind="seven"):
    folder = (out / name).resolve()
    folder.mkdir()
    inputs = sources(kind)
    monitor_bytes = monitor(program)
    (folder / "bridge.sv").write_bytes(monitor_bytes)
    for filename in ("m1_engine.v", "m1_data_store.v"):
        (folder / filename).write_bytes(inputs[filename])
    image = rom(program, step)
    write_rom(folder, image)
    solver = "smtbmc bitwuzla" if mode == "prove" else "btor btormc"
    flag = ("-DSAFETY " if safety else "")+("-DINDUCTION" if mode == "prove" else "-DDIRECTED")
    spec = f"""[options]
mode {mode}
depth {depth}
vcd_sim on
timeout 840

[engines]
{solver}

[script]
read_verilog -formal -sv m1_engine.v m1_data_store.v
expose {EXPOSE}
read_verilog -formal -sv {flag} bridge.sv
prep -top bridge
memory_map
opt -full

[files]
m1_engine.v
m1_data_store.v
bridge.sv
image.vh
"""
    info = run_sby(folder, spec, mode, solver, depth, image=image, covers=covers,
                   failure=("bridge", step) if step is not None else None)
    return dict(**info, monitor_sha256=sha256(monitor_bytes).hexdigest(),
                engine_sha256=sha256(inputs["m1_engine.v"]).hexdigest())
