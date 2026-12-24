# SPDX-License-Identifier: Apache-2.0
"""Map compact cyclic code to the E0100 peer and E0091 safety observer."""
from __future__ import annotations

from pathlib import Path

from experiments.resident_io.traces import check
from experiments.spi_aperture.proof import monitor
from experiments.subset_frontier.proof import task
from .loop import schedule

HERE = Path(__file__).resolve().parent


def wait_state():
    return """if (state == 1) begin
        assert (left != 0 && left <= instruction[15:0]);
        assert (input_wait == (instruction[31:30] == 3));
        if (input_wait) begin
            assert (pin == instruction[29:27] && level == instruction[26]);
            assert (!skip && jump && failure == instruction[23:16]);
        end else assert (instruction == 32'h40000001);
    end"""


def cyclic_peer(program):
    """Keep the clock, abort and output assertions independent of the ROM."""
    k = program.params["first_valid"]
    lo, hi, end, _ = schedule(program)
    rise, fall = lo[-1][0], hi[-1][0]
    check(end == fall+2, "loop boundary")
    peer = monitor(k != 2)
    if k > 17:
        peer = peer.replace("selected && !last && age == 2", f"selected && !last && age == {k-15}")
        peer = peer.replace("half == 15 && age == 2", f"half == 15 && age == {k-15}")
        peer = peer.replace("odd && age >= 3", f"odd && age >= {k-14}")
    peer = peer.replace("wire [7:0] pc,", "wire [7:0] remaining, first_pc, end_pc;\n    wire [7:0] pc,")
    peer = peer.replace(".loop_active_status(loop)", """.loop_start_status(first_pc), .loop_end_status(end_pc),
        .loop_remaining_status(remaining), .loop_active_status(loop)""")
    peer = peer.replace("state != 3 && !loop &&", "state != 3 &&")
    start = peer.index("if (state == 1) begin")
    stop = peer.index("\n        end\n        if (mode == Boot)", start)
    peer = peer[:start] + wait_state() + f"""
            assert (loop == (pc >= 3 && pc < {end}));
            if (loop) assert (first_pc == 3 && end_pc == {end} && remaining > 0 && remaining <= 8);
""" + peer[stop:]
    row = []
    for age, ((lc, lw), (hc, hw)) in enumerate(zip(lo, hi), 2):
        row.append(f"{age}: assert (pc == (odd ? {hc} : {lc}) && state == (odd ? {hw} : {lw}));")
    body = f"""if (loop) assert (remaining == 8 - half[4:1] + (!odd && age <= 1));
            if (age == 0) begin
                if (half == 0) assert (idle);
                else assert (pc == (odd ? {rise} : {fall}) && (state == 0 || left == 1));
            end else if (age == 1) begin
                assert (state == 0 && pc == (half == 0 ? 2 : odd ? {rise+1} : {fall+1}));
            end else if (last) begin
                if (age <= 3) assert (pc == {end-2} + age && state == 0);
                else assert (pc == {end+1} && state == 1 && left == 84-age);
            end else case (age)
                {" ".join(row)}
                default: assert (0);
            endcase"""
    start = peer.index("if (age == 0) begin", peer.index("if (mode == Active) begin"))
    stop = peer.index("\n        end\n        if (mode == Abort)", start)
    peer = peer[:start] + body + peer[stop:]
    finish = 108 if k == 2 else 116
    for j in range(3):
        old = f"pc == {finish+j}"
        check(peer.count(old) == 1, "unexpected terminal map")
        peer = peer.replace(old, f"pc == {end+1+j}")
    return peer


def invariant(program):
    k = program.params["first_valid"]
    _, _, end, capture = schedule(program)
    halt, late = end+3, end+4
    bad = len(program.image["words"])-1
    phase = ("!phase && !prepared" if k == 2 else
             f"phase == shifting && prepared == (pc >= 4 && pc <= {capture})")
    late_guard = f" || pc == {late+1}" if k == 28 else ""
    return f"""always @(posedge clk) if (started) begin
    assert (shift_period == 0);
    {wait_state().replace("left", "wait_left")}
    if (state == 2) assert (pc == {halt} || pc == {bad});
    assert (loop == (pc >= 3 && pc < {end}));
    if (loop) begin
        assert (first == 3 && last == {end} && remaining >= 1 && remaining <= 8);
        assert (bits == (pc <= {capture} ? 8-remaining : (9-remaining) % 8));
        assert (shifting == ((pc == 3 && remaining != 8) ||
                (pc >= 4 && pc <= {capture}) || (pc > {capture} && remaining != 1)));
        if (shifting) assert (msb && tx == 3 && rx == 1);
    end else assert (!shifting && bits == 0);
    assert ({phase});
    assert (oe[3] == (pc >= 4 && pc <= {end} || pc == {late} || (pc == 3 && remaining < 8))
            || pc == 0 || pc == {bad-1});
    assert (!value[3] || oe[3]);
    if (pc == {halt} || pc == {bad}) assert (oe == 48 && value == (pc == {halt} ? 16 : 32));
    if (stationary >= 20 && state != 2) begin
        assert (pc == {end+1} || pc == {bad-1} || pc == {bad}{late_guard});
        if (pc == {end+1}) assert (state == 1 && stationary + wait_left <= 90);
        if (pc == {bad-1}) assert (stationary <= 90);
        if (pc == {bad}) assert (stationary <= 91);
    end
end
"""


def run(out, name, program, kind, *, cover=False):
    job = name + "-" + kind + ("-cover" if cover else "")
    obs = out / ("monitors-" + name)
    obs.mkdir(exist_ok=True)
    if kind == "stream":
        src = obs / "stream.sv"
        src.write_text(cyclic_peer(program), encoding="ascii")
        return task(out, job, top="stream", files=[src], image=program.image, covers=3,
                    mode="cover" if cover else "prove", depth=300 if cover else 10)
    check(kind == "recovery", "unknown proof")
    src = obs / "strengthen.svh"
    src.write_text(invariant(program), encoding="ascii")
    props = HERE.parent / "resident_io/properties.sv"
    return task(out, job, top="resident_properties", files=[props, src], image=program.image, covers=2,
                flag="-DSPI" + ("" if cover else " -DINDUCTION"),
                mode="cover" if cover else "prove", depth=50 if cover else 25)
