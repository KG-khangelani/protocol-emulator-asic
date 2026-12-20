# SPDX-License-Identifier: Apache-2.0
"""A time-based UART peer drives arbitrary noise away from every data center."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256

from experiments.byte_reply import proof as aligned
from experiments.byte_reply.paths import words
from experiments.isa_pareto.run_pareto import replace_once
from experiments.resident_io.traces import check
from . import hdl, paths
from .assembler import bind


def intervals(program, info):
    """Invariants tie each decision PC to the possible symbol prefixes and its expiry."""
    rom = words(program)
    visits = defaultdict(set)
    bits = program.bits
    for value, truth in enumerate(program.table):
        path = paths.walk(rom, value, bits, 16, info["ready"], truth)
        for depth, (pc, _, _) in enumerate(path):
            visits[pc, depth].add(value % (1 << depth))
    check(len({pc for pc, _ in visits}) == len(visits), "overlapping layers")
    lut, cases = [], []
    for (pc, depth), values in sorted(visits.items()):
        n = 1 << depth
        mask = sum(1 << v for v in values)
        begin = 9+16*depth
        pred = "1'b1"
        if mask+1 != 1 << n:
            check(depth > 0, "missing root")
            lut.append(f"    wire [{n-1}:0] residual_{pc} = {n}'h{mask:x};")
            pred = f"residual_{pc}[symbol[{depth-1}:0]]"
        cases.append(f"""                        8'd{pc}: assert ({pred} &&
                            ((at_tick == {begin} && state == 0) ||
                             (at_tick > {begin} && at_tick < {begin+16} &&
                              state == 1 && left+at_tick == {begin+16})));""")
    return "\n".join(lut), "\n".join(cases)


def monitor(program):
    info = paths.evaluate(program)
    bits = program.bits
    a, b = info["ready"]
    check(program.period == 16 and all(info["halves"]), "two live P16 decisions required")
    code = aligned.TEMPLATE.read_text(encoding="ascii")
    delta = 16*(9-bits)
    last = bits+1
    n = 1 << bits
    truth = sum(v << i for i, v in enumerate(program.table))
    replacements = (
        ("pc >= 82 ? 82 : 24", f"pc >= {b} ? {b} : {a}"),
        ("if (pc >= 123)", f"if (pc >= {info['bad']+2})"),
        ("assert (instruction[31:30] == 3 && !skip && jump);",
         """assert (instruction[31:30] == 3 && jump && skip == instruction[25]);
                if (skip) begin
                    assert (first == instruction[15:8] && left < 16);
                    assert (instruction[24] && instruction[7:0] == 7);
                end"""),
        ("tick >= 166", f"tick >= {166-delta}"), ("tick < 188", f"tick < {188-delta}"),
        ("tick >= 195", f"tick >= {195-delta}"), ("tick >= 202", f"tick >= {202-delta}"),
        ("wire [10:0] packet = {1'b1, symbol, 1'b0};",
         f"wire [{last}:0] packet = {{1'b1, symbol[{bits-1}:0], 1'b0}};"),
        ("wire serial_in = mode == Serial ? packet[pos] : 1'b1;",
         f"""wire data_cell = pos >= 1 && pos <= {bits};
    wire serial_in = mode != Serial ? 1'b1 : data_cell && age != 8 ? free_bit : packet[pos];"""),
        ("wire even = ~^symbol;",
         f"wire [{n-1}:0] truth = {n}'h{truth:x};\n    wire even = truth[symbol[{bits-1}:0]];"),
        ("serviced ? 9'd1 : 9'd0", f"serviced ? 9'd{program.table.index(0)} : 9'd{program.table.index(1)}"),
        ("if (pos == 10) mode", f"if (pos == {last}) mode"),
        ("mode == Serial && pos == 10", f"mode == Serial && pos == {last}"),
        ("assert (pos <= 10);", f"assert (pos <= {last});"),
        ("else if (pos == 10 && age > 8)", f"else if (pos == {last} && age > 8)"),
    )
    for old, new in replacements:
        code = replace_once(code, old, new, "time-based peer")
    declarations, cases = intervals(program, info)
    start = code.index("    // PC, shift and wait invariants")
    end = code.index("    wire listening =", start)
    code = code[:start]+declarations+f"""
    wire [7:0] at_tick = {{pos, age}};
    wire [7:0] arm = even ? {b} : {a};
"""+code[end:]
    start = code.index("                end else if (age == 8) assert (pc == node")
    end = code.index("            Gap: assert", start)
    code = code[:start]+"""
                end else begin
                    case (pc)
"""+cases+"""
                        default: assert (0);
                    endcase
                end
            end
"""+code[end:]
    return code.replace("even", "choose_first").encode("ascii")


def rom(program, step=None):
    image = program.image
    if step is None:
        return image
    # Observe the first data bit two clocks early, then restore the deadline
    # on BOTH branches. No READY timing change gives away the mistake.
    raw = list(words(program))
    first = raw[3]
    for pc in {first >> 16 & 255, first >> 8 & 255}:
        check(pc in (4, 5) and raw[pc] >> 24 == 0xff, "wrong second-layer child")
        raw[pc] += 1
    raw[3] -= 1
    return dict(image, words=[f"{w:08x}" for w in raw],
                binary_sha256=sha256(b"".join(w.to_bytes(4, "little") for w in raw)).hexdigest())


job = bind(aligned.job, sources=hdl.files, monitor=monitor, rom=rom)
