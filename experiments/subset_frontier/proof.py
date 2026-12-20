# SPDX-License-Identifier: Apache-2.0
"""Additional necessary conditions and an independent five-class witness."""
from pathlib import Path

from experiments.four_op.proof import EXPOSE
from experiments.protocol_pack.run import ROOT
from experiments.resident_io.formal import run_sby, write_rom
from experiments.resident_io.traces import check

HERE = Path(__file__).resolve().parent
CONTROLS = {"DONE": 11, "BURST": 18, "NO_PATH": 17}


def task(out, name, *, top="exclude", flag="", mode="prove", depth=4, failure=None,
         image=None, modules=(), files=(), covers=0):
    job = out / name
    job.mkdir()
    solver = "smtbmc bitwuzla" if mode == "prove" else "btor btormc"
    sources = [ROOT / "src/m1_engine.v", *modules]
    extras = "\n".join(map(str, (*sources, *files)))
    if image:
        write_rom(job, image)
        extras += "\nimage.vh"
    spec = f"""[options]
mode {mode}
depth {depth}
vcd_sim on
timeout 840

[engines]
{solver}

[script]
read_verilog -formal -sv {" ".join(p.name for p in sources)}
expose {EXPOSE}
read_verilog -formal -sv {flag} {files[0].name}
prep -top {top}
memory_map
opt -full

[files]
{extras}
"""
    return run_sby(job, spec, mode, solver, depth, image=image, failure=failure, covers=covers)


def exclusion(out, name, *, control=False):
    check(name in CONTROLS, "unexpected exclusion")
    return task(out, name.lower() + ("-control" if control else ""),
                flag=f"-D{name}" + (" -DCONTROL" if control else ""),
                modules=[ROOT / "src/m1_data_store.v"], files=[HERE / "exclude.sv"],
                depth=22 if control or name == "BURST" else 4, mode="bmc" if control else "prove",
                failure=("exclude", CONTROLS[name]) if control else None)


def inputs(out, *, control=False):
    """Allow arbitrary non-issued words, even encodings of WAIT_PIN."""
    text = (HERE.parent / "four_op/pair.sv").read_text(encoding="ascii")
    old = "assume (word[31:30] != 2'b11);"
    check(text.count(old) == 1 and "assign control = {pc, state, value" in text, "pair monitor changed")
    # Bits 119:112 carry PC and 111:110 carry state on each side.
    text = text.replace(old, "if (started && rst_n && enable && valid && a[111:110] == 0) " + old)
    monitor = out / "pair.sv"
    monitor.write_text(text, encoding="ascii")
    return task(out, "input" + ("-control" if control else ""), top="pair",
                flag="-DCONTROL" if control else "", files=[monitor],
                mode="bmc" if control else "prove", failure=("pair", 2) if control else None)


def split_monitor():
    """Keep the G24 peer and pin assertions. Change only the binary relations."""
    monitor = (HERE.parent / "four_op/stream.sv").read_text(encoding="ascii")
    changes = (
        ("wire [7:0] first = 2 + 13", """wire [3:0] sampled = last ? 8 : half[4:1] + (odd && age >= 3);
    wire [7:0] first = 2 + 14"""),
        ("!phase && !prepared && period == 0", "phase == shift && (shift || !prepared) && period == 0"),
        ("half == 14 && age == 2", "half == 15 && age == 2"),
        ("bits == sent[2:0] && shift == (sent > 0 && sent < 8)",
         """bits == sampled[2:0] && shift == (sent > 0 && sampled < 8));
            assert (prepared == (sent > sampled)"""),
        ("rx == (request >> (8-sent))", "rx == (request >> (8-sampled))"),
        ("age <= 2 + !odd", "age <= 3"),
        ("odd ? 8 : 2", "odd ? 9 : 2"),
        ("odd ? 10 : 4", "odd ? 11 : 4"),
        ("pc == 105", "pc == 113"),
        ("pc == 108", "pc == 116"),
        ("pc == 109", "pc == 117"),
        ("pc == 110", "pc == 118"),
    )
    for old, new in changes:
        check(monitor.count(old) == (2 if old == "pc == 108" else 1), "monitor changed " + old)
        monitor = monitor.replace(old, new)
    return monitor


def split_relations():
    """All PC invariants below must themselves pass induction."""
    relations = ["always @(posedge clk) if (started) begin",
                 "assert (!loop && phase == shifting && shift_period == 0);",
                 "assert (shifting == (pc >= 4 && pc <= 108));",
                 "if (shifting) assert (msb && tx == 3 && rx == 1);",
                 "if (pc < 11 || pc > 108) assert (bits == 0);"]
    prepared = []
    for bit in range(8):
        lo = 4 + 14*bit
        prepared.append(f"(pc >= {lo} && pc <= {lo+6})")
        if bit < 7:
            relations.append(f"if (pc >= {lo+7} && pc <= {lo+20}) assert (bits == {bit+1});")
    relations.append("assert (prepared == (" + " || ".join(prepared) + "));")
    relations.append("""if (state == 1) begin
        assert (instruction[31:30] == 3 && input_wait);
        assert (wait_left > 0 && wait_left <= instruction[15:0]);
        assert (pin == instruction[29:27] && level == instruction[26]);
        assert (jump == instruction[24] && skip == instruction[25]);
        if (jump) assert (failure == instruction[23:16]);
    end
    if (state == 2) assert (pc == 118 || pc == 121);
    assert (oe[3] == (pc >= 4 && pc <= 115 || pc == 119) || pc == 0 || pc == 120);
    assert (!value[3] || oe[3]);
    if (pc == 118 || pc == 121) assert (oe == 48 && value == (pc == 118 ? 16 : 32));
    if (stationary >= 20 && state != 2) begin
        assert (pc == 116 || pc == 120 || pc == 121);
        if (pc == 116) assert (state == 1 && stationary + wait_left <= 90);
        if (pc == 120) assert (stationary <= 90);
        if (pc == 121) assert (stationary <= 91);
    end
end""")
    return "\n".join(relations) + "\n"


def constructive(out, image, name, *, cover=False):
    check(name in ("recovery", "stream"), "unknown constructive check")
    mode = "cover" if cover else "prove"
    label = name + ("-cover" if cover else "")
    if name == "stream":
        monitor = out / "stream.sv"
        monitor.write_text(split_monitor(), encoding="ascii")
        return task(out, label, top="stream", mode=mode, depth=300 if cover else 10,
                    image=image, files=[monitor], covers=3)
    props = HERE.parent / "resident_io/properties.sv"
    relations = out / "strengthen.svh"
    relations.write_text(split_relations(), encoding="ascii")
    return task(out, label, top="resident_properties", mode=mode, depth=40 if cover else 24,
                flag="-DSPI" + ("" if cover else " -DINDUCTION"),
                image=image, files=[props, relations], covers=2)
