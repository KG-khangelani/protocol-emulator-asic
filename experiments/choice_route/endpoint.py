# SPDX-License-Identifier: Apache-2.0
"""Test the SRAM read-to-fetch-valid dependency on an instrumented A3 gate pair."""
from __future__ import annotations

import re

from experiments.dense_route import proof
from experiments.four_op import lockstep as sat
from experiments.protocol_pack.run import digest
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import sha
from . import route

STEPS = ("reset", "load0", "load1", "publish", "first", "issue", "observe")
# The slow setup launch changes after physical repair. For each bit keep the
# same two-word loader and alter just that returned bit at PC 1.
CASES = {24: ("c2", "c3", 1), 27: ("c1", "c9", 0)}
JOBS = {
    "predicate": "-seq 2 -set-at 1 shared 1 -prove-skip 1 -prove exact 1 -verify",
    "witness": ("-seq 7 " + " ".join(f"-set-at {i} {s} 1" for i, s in enumerate(STEPS, 1))
                + " -prove-skip 6 -prove agree 1 -falsify -show effects,shared,agree"),
}


def stem(index):
    check(index in CASES, "unknown endpoint probe")
    return "endpoint" if index == 24 else "endpoint27"


def miter(index=24):
    paired = route.inventory(route.KEY)["paired"]
    first, second, target = CASES[index]
    check((int(first, 16) ^ int(second, 16)) << 24 == 1 << index, "wrong differing launch bit")

    def q(side, name, width=1):
        names = [name] if width == 1 else [f"{name}[{i}]" for i in reversed(range(width))]
        return "{" + ",".join(f"q_{side}[{paired.index(n)}]" for n in names) + "}"

    lines = ["""module endpoint(input clk, rst_n, ena, input [7:0] ui_in, io_a, io_b,
    input [31:0] a, b, output shared, exact, agree, output [5:0] effects,
    output reset, load0, load1, publish, first, issue, observe);"""]
    for side in ("a", "b"):
        lines.append(f"""    wire [{len(paired)-1}:0] q_{side};
    wire [7:0] addr_{side};
    wire [31:0] din_{side}, mask_{side};
    wire write_{side}, men_{side};
    gate g_{side}(.clk(clk), .ena(ena), .rst_n(rst_n), .ui_in(ui_in), .uio_in(io_{side}),
        .watch_q(q_{side}), .\\{sat.PREFIX}A_DOUT ({side}), .\\{sat.PREFIX}A_MEN (men_{side}),
        .\\{sat.PREFIX}A_WEN (write_{side}), .\\{sat.PREFIX}A_ADDR (addr_{side}),
        .\\{sat.PREFIX}A_DIN (din_{side}), .\\{sat.PREFIX}A_BM (mask_{side}));
    wire [7:0] count_{side} = {q(side, "initialized_count", 8)};
    wire [7:0] pc_{side} = {q(side, "engine.pc", 8)};
    wire [1:0] state_{side} = {q(side, "engine.state", 2)};
    wire rd_{side} = {q(side, "store.read_present")};
    wire ready_{side} = {q(side, "program_ready")};
    wire inside_{side} = addr_{side} < count_{side};
    reg predicted_{side};
    always @(posedge clk) predicted_{side} <= rst_n && !write_{side} && inside_{side};
""")
    lines.append(f"""    assign shared = q_a == q_b && io_a == io_b;
    assign agree = rd_a == rd_b;
    reg crosses;
    always @(posedge clk) crosses <= rst_n && (inside_a != inside_b);
    assign exact = rd_a == predicted_a && rd_b == predicted_b && (crosses == !agree);

    wire live = rst_n && ena;
    wire quiet = io_a == 0 && io_b == 0;
    wire empty = a == 0 && b == 0;
    assign reset = !rst_n && ena && ui_in == 0 && quiet && empty;
    assign load0 = live && ui_in == 8'hc0 && quiet && empty;
    assign load1 = live && ui_in == 8'hc7 && io_a == 8'h{first} && io_b == 8'h{second} && empty;
    assign publish = live && ui_in == 8'he0 && io_a == 2 && io_b == 2 && empty;
    assign first = live && ui_in == 0 && quiet && empty;
    assign issue = live && ui_in == 0 && quiet && a == 32'h{first}000000 && b == 32'h{second}000000;
    assign observe = live && ui_in == 0 && quiet;

    wire fill = write_a && write_b && men_a && men_b && (&mask_a) && (&mask_b);
    wire loaded = !write_a && !write_b && men_a && men_b && count_a == 2 && count_b == 2;
    wire active = loaded && ready_a && ready_b;
    assign effects[0] = fill && addr_a == 0 && addr_b == 0 && din_a == 0 && din_b == 0;
    assign effects[1] = fill && addr_a == 1 && addr_b == 1 && din_a == 32'h{first}000000 && din_b == 32'h{second}000000;
    assign effects[2] = loaded && !ready_a && !ready_b;
    assign effects[3] = active && pc_a == 0 && pc_b == 0 && addr_a == 1 && addr_b == 1;
    assign effects[4] = active && shared && rd_a && rd_b && pc_a == 1 && state_a == 0 &&
                        addr_a == 2 && addr_b == {target};
    assign effects[5] = active && pc_a == 2 && pc_b == {target} && state_a == 0 && state_b == {int(index == 24)} && !rd_a && rd_b;
endmodule""")
    return "\n".join(lines)+"\n"


def script(index=24):
    base = stem(index)
    return (f"read_json gate.json\nread_verilog {base}.v\nhierarchy -check -top endpoint\n"
            "proc\nflatten\nopt_clean\ncheck -assert\n"
            + "".join(f"tee -o {base}-{name}.txt {sat.SAT} {opts}\n" for name, opts in JOBS.items()))


def run(out, index=24):
    (out / (stem(index)+".v")).write_bytes(miter(index).encode())
    with proof.offline(out):
        sat.yosys(out, stem(index), script(index))
    print(assess(collect(out, index), index), flush=True)


def collect(out, index=24):
    base = stem(index)
    model, solver, log = (out / (base+ext) for ext in (".v", ".ys", ".log"))
    check(model.read_bytes() == miter(index).encode() and
          solver.read_bytes() == script(index).encode(), "changed endpoint inputs")
    text = log.read_text(encoding="utf-8")
    registers = sorted(re.findall(r"Creating register for signal .\\endpoint\.\\(\w+)'", text))
    check("Warning:" not in text and "ERROR:" not in text and "End of script." in text,
          "endpoint monitor diagnostic")
    jobs = {}
    for name in JOBS:
        path = out / (base+"-"+name+".txt")
        lines = path.read_text(encoding="utf-8").splitlines()
        transcript = [" ".join(line.split()) for line in lines if line.startswith(
            ("Using SAT solver", "Setting up time step", "Import ", "Imported ",
             "No constraints for initial state", "SAT proof finished")) or re.match(r"^\s+[1-7]\s+\\", line)]
        jobs[name] = dict(log_sha256=digest(path), transcript=transcript)
    return dict(miter_sha256=digest(model), script_sha256=digest(solver),
                registers=registers, log_sha256=digest(log), jobs=jobs)


def assess(record, index=24):
    check(record["miter_sha256"] == sha(miter(index).encode())
          and record["script_sha256"] == sha(script(index).encode())
          and record["registers"] == ["crosses", "predicted_a", "predicted_b"]
          and re.fullmatch("[a-f0-9]{64}", record["log_sha256"])
          and set(record["jobs"]) == set(JOBS), "different endpoint proof")
    count = None
    for name, opts in JOBS.items():
        job = record["jobs"][name]
        lines = job["transcript"]
        imports = [s for s in lines if s.startswith("Imported ")]
        check(re.fullmatch("[a-f0-9]{64}", job["log_sha256"]) and imports
              and re.fullmatch(r"Imported [1-9]\d* cells to SAT database\.", imports[0]), "empty solver input")
        count = count or imports[0]
        header = ["Using SAT solver `minisat`."]
        for i in range(1, int(opts.split()[1])+1):
            header.append(f"Setting up time step {i}:")
            for signal in re.findall(rf"-set-at {i} (\w+) 1", opts):
                header.append(fr"Import set-constraint for this timestep: \{signal} = 1'1")
            header += [fr"Import def constraint for this timestep: \{s}" for s in
                       ("clk", "ena", "rst_n", "ui_in", "io_a", "io_b", "a", "b")]
            header.append(count)
            if i == 1:
                header.append("No constraints for initial state found.")
        if name == "predicate":
            header += [r"Import proof-constraint: \exact = 1'1", "SAT proof finished - no model found: SUCCESS!"]
            check(lines == header, "missing endpoint proof")
        else:
            header += [r"Import proof-constraint: \agree = 1'1", r"Import show expression: { \effects \shared \agree }",
                       "SAT proof finished - model found: FAIL!"]
            check(lines[:len(header)] == header, "missing endpoint example")
            frames = lines[len(header):]
            check(len(frames) == 21, "missing endpoint rows")
            # The two high bytes differ at frame 3, and leave the two-stage
            # synchronizers before the common PC 1 issue at frame 6.
            for step in range(2, 8):
                value = 1 << (step-2)
                agree, shared = int(step != 7), int(step in (2, 6))
                expected = [fr"{step} \agree {agree} {agree} {agree}",
                            fr"{step} \effects {value} {value:x} {value:06b}",
                            fr"{step} \shared {shared} {shared} {shared}"]
                check(frames[3*(step-1):3*step] == expected, "changed endpoint trajectory")
    first, second, target = CASES[index]
    return dict(range_crossing_proved=True, launch_bit=index, words=[first+"000000", second+"000000"],
                prefetch=[2, target], next_read_present=[0, 1])
