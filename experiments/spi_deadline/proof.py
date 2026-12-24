# SPDX-License-Identifier: Apache-2.0
"""Prove the v1 timing, noninterference and recovery obligations under two peers."""
from __future__ import annotations

from pathlib import Path

from experiments.resident_io.traces import check
from experiments.spi_aperture.proof import late_monitor
from experiments.subset_frontier.proof import task

HERE = Path(__file__).resolve().parent


def stream_monitor():
    """Retain G27's independent peer, sample at high+14 and all external assertions."""
    peer = late_monitor("last")
    start = peer.index("if (age == 0) begin", peer.index("if (mode == Active) begin"))
    end = peer.index("\n        end\n        if (mode == Abort)", start)
    relation = """if (age == 0) begin
                if (half == 0) assert (idle);
                else if (odd) assert (pc == base+7 && (state == 0 || left == 1));
                else assert ((pc == first-2 || pc == first-1) && state == 0);
            end else if (last) begin
                if (age <= 3) assert (pc == 119 + age && state == 0);
                else assert (pc == 122 && state == 1 && left == 17-age);
            end else if (half == 15) begin
                if (age <= 2) assert (state == 0 && pc == 113+age);
                else if (age <= 13) assert (state == 1 && pc == 115 && left == 14-age);
                else assert (state == 0 && pc == 103+age);
            end else if (odd) begin
                if (age == 1) assert (state == 0 && pc == base+8);
                else if (age <= 11) assert (state == 1 && pc == base+8 && left == 12-age);
                else assert (state == 0 && pc == base+age-2);
            end else begin
                if (age <= (half == 0 ? 3 : 4)) assert (state == 0 && pc == first-1+age);
                else if (age <= 12) assert (state == 1 && pc == base+3 && left == 13-age);
                else assert (state == 0 && pc == base+age-8);
            end"""
    peer = peer[:start] + relation + peer[end:]
    for a, b in (
        ("wire [7:0] first = 2 + 13*half[4:1];",
         "wire [7:0] base = 1 + 15*half[4:1];\n    wire [7:0] first = last ? 120 : half == 0 ? 2 : base;"),
        ("age >= 5) assert (idle", "age >= 7) assert (idle"),
        ("pc == 109 && state == 1 && left == 59", "pc == 122 && state == 1 && left == 1"),
        ("pc == 110", "pc == 123"), ("pc == 111", "pc == 124"),
    ):
        check(peer.count(a) == 1, "unexpected peer relation " + a)
        peer = peer.replace(a, b)
    return peer


def stream(out, image, *, cover=False):
    path = out / "stream.sv"
    path.write_text(stream_monitor(), encoding="ascii")
    return task(out, "stream-cover" if cover else "stream", top="stream",
                mode="cover" if cover else "prove", depth=300 if cover else 12,
                image=image, files=[path], covers=3)


def relations(image):
    drive = [i for i, w in enumerate(image["instructions"]) if w["opcode"] == "DRIVE"]
    sample = [i for i, w in enumerate(image["instructions"]) if w["opcode"] == "SAMPLE"]
    check(len(drive) == len(sample) == 8, "wrong bit count")
    pending = [f"(pc > {lo} && pc <= {hi})" for lo, hi in zip(drive, sample)]
    ranges = [f"if (pc > {lo} && pc <= {hi}) assert (bits == {i+1});"
              for i, (lo, hi) in enumerate(zip(sample, sample[1:]))]
    return f"""always @(posedge clk) if (started) begin
    assert (!loop && phase == shifting && shift_period == 0);
    assert (shifting == (pc >= 4 && pc <= 117));
    assert (prepared == ({" || ".join(pending)}));
    if (shifting) assert (msb && tx == 3 && rx == 1);
    if (pc <= 13 || pc > 117) assert (bits == 0);
    {" ".join(ranges)}
    if (state == 1) begin
        assert (instruction[31:30] == 3 && input_wait);
        assert (wait_left > 0 && wait_left <= instruction[15:0]);
        assert (pin == instruction[29:27] && level == instruction[26]);
        assert (jump == instruction[24] && skip == instruction[25]);
        if (jump) assert (failure == instruction[23:16]);
    end
    if (state == 2) assert (pc == 124 || pc == 127);
    if (oe[3]) assert (pc == 0 || (pc >= 4 && pc <= 121) || pc == 125 || pc == 126);
    assert (!value[3] || oe[3]);
    if (pc == 124 || pc == 127) assert (oe == 48 && value == (pc == 124 ? 16 : 32));
    if (stationary >= 22 && state != 2) begin
        assert (pc == 122 || pc == 126 || pc == 127);
        if (pc == 122) assert (state == 1 && stationary + wait_left <= 34);
        if (pc == 126) assert (stationary <= 34);
        if (pc == 127) assert (stationary <= 35);
    end
end
"""


def recovery(out, image, *, cover=False, control=False):
    bound = 21 if control else 22
    original = (HERE.parent / "resident_io/properties.sv").read_text(encoding="ascii")
    check(original.count("stationary >= 20") == 1, "changed safety contract")
    path = out / f"safe{bound}.sv"
    check(original.count("stationary >= 93") == 1, "changed stationary stop")
    path.write_text(original.replace("stationary >= 93", "stationary >= 36")
                    .replace("stationary >= 20", f"stationary >= {bound}")
                    .replace("stationary == 20", f"stationary == {bound}"), encoding="ascii")
    strengthen = out / "strengthen.svh"
    strengthen.write_text(relations(image), encoding="ascii")
    return task(out, "deadline" if control else "safety-cover" if cover else "safety",
                top="resident_properties", flag="-DSPI" + ("" if cover or control else " -DINDUCTION"),
                mode="bmc" if control else "cover" if cover else "prove", depth=48 if cover or control else 28,
                image=image, files=[path, strengthen], covers=2,
                failure=("safe21", 30) if control else None)


def lemmas(out):
    source = HERE / "rules.sv"
    return {name: task(out, "rules-"+name, top="rules", mode=mode, flag=flag, depth=7,
                       files=[source], covers=4, failure=("rules", 3) if mode == "bmc" else None)
            for name, mode, flag in (("local", "prove", ""), ("examples", "cover", ""),
                                     ("increment", "bmc", "-DWRONG_SKIP"),
                                     ("payload", "bmc", "-DWRONG_SOURCE"))}
