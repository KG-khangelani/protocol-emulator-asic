# SPDX-License-Identifier: Apache-2.0
"""Separate a stable Boolean dependency check from the unchanged physical STA."""
from __future__ import annotations

import re

from experiments.four_op import lockstep as sat
from experiments.protocol_pack.run import digest
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import sha

JOBS = {
    "write": "-seq 1 -set-at 1 linked 1 -prove same_write 1 -verify",
    "read": ("-seq 4 -set-at 1 rst_n 0 -set-at 2 append 1 -set-at 3 request 1 -set-at 4 inject 1 "
             "-prove-skip 3 -prove same_read 1 -falsify "
             "-show linked,same_write,write_a,write_b,data_a,data_b,oe_a,oe_b"),
}


def probe(path):
    """Exercise the slow setup launch bit when the SRAM is the startpoint."""
    found = re.findall(r"store\.program_memory/A_DOUT\[(\d+)\]", "\n".join(path))
    check(len(found) <= 1, "ambiguous slow setup launch")
    return int(found[0]) if found else 26


def miter(bits, index=26):
    """Vary only SRAM return data across two copies of the instrumented gate system."""
    check(0 <= index < 32, "invalid memory return bit")
    lane, bit = divmod(index, 8)
    lines = [f"""module influence(input clk, rst_n, ena, input [7:0] ui_in, uio_in,
    input [31:0] a, b, output linked, same_write, same_read, append, request, inject,
    output write_a, write_b, output [7:0] data_a, data_b, oe_a, oe_b);
    assign append = rst_n && ena && ui_in == 8'hc{lane} && uio_in == {1 << bit} && !a && !b;
    assign request = rst_n && ena && ui_in == 8'h8{lane} && !a && !b;
    assign inject = rst_n && ena && ui_in == 8'h8{lane} && a == 32'h{1 << index:08x} && !b;"""]
    for side in ("a", "b"):
        lines.append(f"""    wire [{bits-1}:0] q_{side};
    wire [7:0] addr_{side};
    wire [31:0] din_{side}, mask_{side};
    wire men_{side};
    gate g_{side}(.clk(clk), .ena(ena), .rst_n(rst_n), .ui_in(ui_in), .uio_in(uio_in),
        .watch_q(q_{side}), .uio_out(data_{side}), .uio_oe(oe_{side}),
        .\\{sat.PREFIX}A_DOUT ({side}), .\\{sat.PREFIX}A_MEN (men_{side}),
        .\\{sat.PREFIX}A_WEN (write_{side}), .\\{sat.PREFIX}A_ADDR (addr_{side}),
        .\\{sat.PREFIX}A_DIN (din_{side}), .\\{sat.PREFIX}A_BM (mask_{side}));""")
    lines.append("""    assign linked = q_a == q_b;
    assign same_write = (write_a == write_b) && (men_a == men_b) &&
        (!write_a || ({addr_a, din_a, mask_a} == {addr_b, din_b, mask_b}));
    assign same_read = (data_a == data_b);
endmodule""")
    return "\n".join(lines)+"\n"


def script():
    return ("read_json gate.json\nread_verilog influence.v\nhierarchy -check -top influence\n"
            "flatten\nopt_clean\ncheck -assert\n" +
            "".join(f"tee -o influence-{k}.txt {sat.SAT} {opts}\n" for k, opts in JOBS.items()))


def run(out, bits, index=26):
    (out / "influence.v").write_bytes(miter(bits, index).encode())
    sat.yosys(out, "influence", script())


def collect(out, bits, index=26):
    check((out / "influence.v").read_bytes() == miter(bits, index).encode() and
          (out / "influence.ys").read_bytes() == script().encode(), "wrong dependence proof")
    jobs = {}
    for name in JOBS:
        path = out / ("influence-"+name+".txt")
        lines = path.read_text(encoding="utf-8").splitlines()
        transcript = [" ".join(line.split()) for line in lines if line.startswith(
            ("Using SAT solver", "Setting up time step", "Import ", "Imported ",
             "No constraints for initial state", "SAT proof finished")) or re.match(r"^\s+[1-4]\s+\\", line)]
        jobs[name] = dict(log_sha256=digest(path), transcript=transcript)
    return dict(miter_sha256=digest(out / "influence.v"), script_sha256=digest(out / "influence.ys"), jobs=jobs)


def assess(record, bits, index=26):
    check(record["miter_sha256"] == sha(miter(bits, index).encode()) and record["script_sha256"] == sha(script().encode())
          and set(record["jobs"]) == set(JOBS), "changed dependence proof")
    size = None
    for name, opts in JOBS.items():
        job = record["jobs"][name]
        lines = job["transcript"]
        check(re.fullmatch("[a-f0-9]{64}", job["log_sha256"]), "invalid dependence log hash")
        imported = [s for s in lines if s.startswith("Imported ")]
        check(imported and re.fullmatch(r"Imported [1-9]\d* cells to SAT database\.", imported[0]),
              "empty dependence check")
        size = size or imported[0]
        header = ["Using SAT solver `minisat`."]
        for step, signal, bit in re.findall(r"-set-at (\d+) (\w+) ([01])", opts):
            header += [f"Setting up time step {step}:", fr"Import set-constraint for this timestep: \{signal} = 1'{bit}"]
            header += [fr"Import def constraint for this timestep: \{s}" for s in
                       ("clk", "ena", "rst_n", "ui_in", "uio_in", "a", "b")]
            header.append(size)
            if step == "1":
                header.append("No constraints for initial state found.")
        header.append(fr"Import proof-constraint: \same_{name} = 1'1")
        if name == "write":
            check(lines == header+["SAT proof finished - no model found: SUCCESS!"], "write control not proven")
            continue
        header += [r"Import show expression: { \linked \same_write \write_a \write_b \data_a \data_b \oe_a \oe_b }",
                   "SAT proof finished - model found: FAIL!"]
        check(lines[:len(header)] == header, "missing readback witness")
        # Ignore the arbitrary pre-reset values, but require all three subsequent
        # frames to show matched states and the expected loader transactions.
        frames = lines[len(header):]
        check(len(frames) == 32, "incomplete readback frames")
        for step in (2, 3, 4):
            output = (1 << (index % 8)) if step == 4 else 0
            we = int(step == 2)
            oe = 0 if we else 255
            values = dict(linked=1, same_write=1, write_a=we, write_b=we, data_a=output,
                          data_b=0, oe_a=oe, oe_b=oe)
            expected = []
            for signal, v in sorted(values.items()):
                width = 8 if signal.startswith(("data", "oe")) else 1
                expected.append(fr"{step} \{signal} {v} {v:x} {v:0{width}b}")
            check(frames[8*(step-1):8*step] == expected, "changed SRAM readback witness")
    return dict(write_independent=True, read_xor={"A_DOUT": 1 << index, "uio_out": 1 << (index % 8)},
                held_state_bits=bits)
