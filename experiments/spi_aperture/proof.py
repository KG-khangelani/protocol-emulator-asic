# SPDX-License-Identifier: Apache-2.0
"""Prove sampling and transfer timing with unconstrained non-sample ticks."""
from __future__ import annotations

from pathlib import Path

from experiments.protocol_pack.run import ROOT
from experiments.resident_io.traces import check
from experiments.subset_frontier.proof import split_monitor, task
from .programs import SHAPES

HERE = Path(__file__).resolve().parent


def monitor(split):
    """Test the original program against a stronger peer.

    Give the engine the correct MOSI only at the one intended observation
    in each bit. All other data ticks, including idle, may vary freely.
    """
    peer = split_monitor() if split else (HERE.parent / "four_op/stream.sv").read_text(encoding="ascii")
    changes = (
        ("input wire extend, interrupt", "input wire extend, interrupt, free_bit"),
        ("Abort=3, Finish=4", "Abort=3, Finish=4, Idle=5"),
        ("!last && request[index]", "(selected && !last && age == 2 && " + ("odd" if split else "!odd") +
         ") ? request[index] : free_bit"),
        ("if (write) assert (data == request);", "if (write && !cut) assert (data == request);"),
        ("Boot: begin mode <= Active; request <= fresh; end",
         """Boot: begin mode <= Idle; age <= 1; end
            Idle: if (age == 6) begin
                mode <= Active;
                age <= 0;
                request <= fresh;
            end else age <= age + 1'b1;"""),
        ("assert (mode <= Finish", "assert (mode <= Idle"),
        ("if (mode == Active) begin", """if (mode == Idle) begin
            // Five public idle steps plus two clocks through m1_input_sync.
            assert (half == 0 && age >= 1 && age <= 6 && idle && !shift &&
                    bits == 0 && oe == 48 && value == 0 && !write);
            if (state == 1) assert (left == 82-age);
        end
        if (mode == Active) begin"""),
    )
    for old, new in changes:
        check(peer.count(old) == 1, "peer changed " + old)
        peer = peer.replace(old, new)
    return peer


def witness(out, kind, image, cover=False):
    check(kind in ("step", "split", *SHAPES), "unknown witness")
    code = out / (kind+".sv")
    text = late_monitor(kind) if kind in SHAPES else monitor(kind == "split")
    code.write_text(text, encoding="ascii")
    return task(out, kind + ("-cover" if cover else "-stream"), top="stream",
                mode="cover" if cover else "prove", depth=300 if cover else 10,
                image=image, files=[code], covers=3)


def late_monitor(kind):
    """Keep the peer and expected output ticks. Change only the sample
    instant and the induction statements relating time to machine state.
    """
    peer = monitor(True)
    last = kind == "last"
    sample = 14 if last else 13
    timing = (("selected && !last && age == 2", f"selected && !last && age == {sample}"),
              ("half == 15 && age == 2", f"half == 15 && age == {sample}"),
              ("odd && age >= 3", f"odd && age >= {sample+1}"))
    for old, new in timing:
        check(peer.count(old) == 1, "unexpected timing statement " + old)
        peer = peer.replace(old, new)
    if last:
        # The skip on high age 15 distinguishes the two possible widths.
        # On the next low edge either this skip or the extra CS guard runs.
        peer = peer.replace("2 + 14*half", "2 + 13*half")
        peer = peer.replace("pc == 116", "pc == 109").replace("pc == 117", "pc == 110")
        peer = peer.replace("pc == 118", "pc == 111")
        peer = peer.replace("left == 68", "left == 59")
        relation = """if (age == 0) begin
                if (half == 0) assert (idle);
                else if (odd) assert (pc == first+6 && (state == 0 || left == 1));
                else assert ((pc == first-2 || pc == first-1) && state == 0);
            end else if (last) begin
                if (age <= 4) assert (pc == 105 + age && state == 0);
                else assert (pc == 109 && state == 1 && left == 75-age);
            end else if (odd) begin
                if (age <= 2) assert (state == 0 && pc == first+6+age);
                else if (age <= 13) assert (state == 1 && pc == first+8 && left == 14-age);
                else assert (state == 0 && pc == first+10+age-14);
            end else begin
                if (age <= 5) assert (state == 0 && pc == first-1+age);
                else if (age <= 14) assert (state == 1 && pc == first+4 && left == 15-age);
                else assert (state == 0 && pc == first+6);
            end"""
    else:
        relation = """if (age == 0) begin
                if (half == 0) assert (idle);
                else assert (pc == first + (odd ? 6 : -1) && (state == 0 || left == 1));
            end else if (last) begin
                if (age <= 3) assert (pc == 113 + age && state == 0);
                else assert (pc == 116 && state == 1 && left == 84-age);
            end else if (age <= (odd ? 2 : 3)) begin
                assert (state == 0 && pc == first + (odd ? 6 : -1) + age);
            end else if (age <= (odd ? 11 : 12)) begin
                assert (state == 1 && pc == first + (odd ? 8 : 2) && left == (odd ? 12 : 13)-age);
            end else assert (state == 0 && pc == first + (odd ? 11 : 4) + age-13);"""
    start = peer.index("if (age == 0) begin", peer.index("if (mode == Active) begin"))
    end = peer.index("\n        end\n        if (mode == Abort)", start)
    return peer[:start] + relation + peer[end:]


def relations(kind):
    stride, sample, stationary = SHAPES[kind]
    end = 2 + stride*8
    wait = end + (3 if kind == "last" else 2)
    stop = end + 8
    ranges, pending = [], []
    for bit in range(8):
        lo = 2 + bit*stride
        pending.append(f"(pc >= {lo+2} && pc <= {lo+sample})")
        if bit < 7:
            ranges.append(f"if (pc >= {lo+sample+1} && pc <= {lo+stride+sample}) assert (bits == {bit+1});")
    high = end+6 if kind == "last" else end+5
    return f"""always @(posedge clk) if (started) begin
    assert (!loop && phase == shifting && shift_period == 0);
    assert (shifting == (pc >= 4 && pc <= {end-stride+sample}));
    assert (prepared == ({" || ".join(pending)}));
    if (shifting) assert (msb && tx == 3 && rx == 1);
    if (pc <= {2+sample} || pc > {end-stride+sample}) assert (bits == 0);
    {" ".join(ranges)}
    if (state == 1) begin
        assert (instruction[31:30] == 3 && input_wait);
        assert (wait_left > 0 && wait_left <= instruction[15:0]);
        assert (pin == instruction[29:27] && level == instruction[26]);
        assert (jump == instruction[24] && skip == instruction[25]);
        if (jump) assert (failure == instruction[23:16]);
    end
    if (state == 2) assert (pc == {wait+2} || pc == {stop});
    assert (oe[3] == (pc >= 4 && pc <= {end+1}) ||
            pc == 0 || pc == {high} || pc == {stop-1});
    assert (!value[3] || oe[3]);
    if (pc == {wait+2} || pc == {stop}) assert (oe == 48 && value == (pc == {wait+2} ? 16 : 32));
    if (stationary >= {stationary} && state != 2) begin
        assert (pc == {wait} || pc == {stop-1} || pc == {stop} || pc == {high+1});
        if (pc == {wait}) assert (state == 1 && stationary + wait_left <= 90);
        if (pc == {stop-1}) assert (stationary <= 90);
        if (pc == {stop}) assert (stationary <= 91);
    end
end
"""


def recovery(out, kind, image, *, cover=False):
    bound = SHAPES[kind][2]
    original = (HERE.parent / "resident_io/properties.sv").read_text(encoding="ascii")
    check(original.count("stationary >= 20") == 1, "changed safety contract")
    props = out / (kind+"-props.sv")
    props.write_text(original.replace("stationary >= 20", f"stationary >= {bound}")
                     .replace("stationary == 20", f"stationary == {bound}"), encoding="ascii")
    proof = out / kind
    proof.mkdir(exist_ok=True)
    strengthen = proof / "strengthen.svh"
    strengthen.write_text(relations(kind), encoding="ascii")
    return task(out, kind + ("-safe-cover" if cover else "-safe"), top="resident_properties",
                flag="-DSPI" + ("" if cover else " -DINDUCTION"),
                mode="cover" if cover else "prove", depth=48 if cover else bound+5,
                image=image, files=[props, strengthen], covers=2)


def links(out):
    path = HERE / "path.sv"
    return dict(
        sync=task(out, "sync", top="sync", modules=[ROOT / "src/m1_input_sync.v"],
                  files=[HERE / "sync.sv"], depth=6),
        exit_wait=task(out, "wait", top="path", flag="-DEXIT_WAIT", files=[path]),
        path=task(out, "path", top="path", files=[path]),
        different_pins=task(out, "control", top="path", flag="-DCONTROL", files=[path],
                            mode="bmc", failure=("path", 2)),
    )
