# SPDX-License-Identifier: Apache-2.0
"""Check the actual relocated B1 graph against the supplied truth values and absolute sample times."""
from __future__ import annotations

from hashlib import sha256

from experiments.resident_io.traces import check
from experiments.timed_choice import paths
from experiments.timed_rows import assembler
from tools.assembler import json_bytes


def price():
    # The command decisions are identical in number to G49. Recount every other row.
    rows = paths.bounds()
    for values in rows.values():
        n = values["decisions"]
        values.update(words=n+2+2*(4+8*5+1)+10, separate_phase_words=n+2+2*(4+8*6+1)+10)
    check([p["words"] for p in rows.values()] == [185, 249, 377], "capacity count")
    return rows


def split(program):
    """Keep the same timing. Duplicate the first row of each high half and discard the SCK test."""
    lines = []
    for line in program.text.splitlines():
        if line.startswith("phase"):
            label = line.split(":")[0]
            lines.append(f"{label}: AT pin=0 clocks=1")
        elif line.startswith("WATCH pin=0 level=1"):
            label = line.split("yes=")[1].split()[0]
            lines.extend([line.replace("yes="+label+" ", ""), "AT pin=0 clocks=1"])
        else:
            lines.append(line)
    return "\n".join(lines)+"\n"


def check_tail(words, period):
    """ISA literals derived from the operations and targets, independent of the compiler labels."""
    tail = len(words)-10
    error, bad = tail+5, tail+7
    ready = (tail-88, tail-43)

    def pair(yes, no, literal):
        return (yes << 24) | (no << 16) | literal

    def fixed(dest, literal):
        return pair(dest, dest, literal)

    handlers = []
    for truth, start in enumerate(ready):
        reason = start+42
        body = [pair(start-1, bad, 0xe000+period-1), pair(start, error, 0x4000),
                fixed(start+1, 0x1810), pair(start+2, error, 0x4800+max(80, period//2+16))]
        for bit in range(7, -1, -1):
            pc = start+2+5*(7-bit)
            send = 0x5a60+4*bit+2*(1-truth)
            capture = 0x5b20+4*bit+2*(bit == 0)
            # Root chooses high/low by SCK. The rising watch returns here with the same bit.
            body += [pair(pc+3, pc+1, 0), pair(start, pc+2, send),
                     pair(pc, reason, 0x116d), pair(start, pc+4, capture),
                     pair(pc+5 if bit else tail, reason, 0x112d)]
        body.append(pair(start, error, 0x4000))
        check(words[start-2:reason+1] == body, ("unexpected handler", truth))
        handlers.append(sha256(b"".join(w.to_bytes(4, "little") for w in body)).hexdigest())
    check(words[tail:] == [fixed(tail+1, 0), fixed(tail+2, 0x1810), pair(tail+3, error, 0x4c0d),
                            fixed(tail+4, 0x1820), fixed(0, 0x1800), fixed(error+1, 0x1840),
                            pair(tail+4, error+1, 0x4fff), fixed(bad+1, 0x1840),
                            fixed(bad+2, 0x1800), pair(0, bad+2, 0xefff)], "changed common tail")
    return ready, handlers


def evaluate(program):
    data = assembler.binary(program.image)
    words = [int(w, 16) for w in program.image["words"]]
    n, p = program.bits, program.period
    check(n in (8, 9) and p in range(8, 513, 2), "period or depth")
    check(words[:2] == [0x0100ebff, 0x0002e000+p//2-1], "start check")
    ready, handlers = check_tail(words, p)
    nodes = {}
    states = paths.residuals(program.table)
    observed = []
    for value, answer in enumerate(program.table):
        pc = 2
        route = []
        for depth in range(n):
            row = words[pc]
            check(row & 65535 == 0xe000+p-1, "wrong data selector or sampling time")
            prefix = value % (1 << depth)
            tag = depth, states[depth][prefix]
            check(nodes.setdefault(pc, tag) == tag, "distinct residuals aliased")
            route.append(pc)
            pc = row >> (24 if value & (1 << depth) else 16) & 255
        check(pc == ready[answer]-2, ("wrong class", value))
        observed.append(route+[pc])
    check(set(nodes) == set(range(2, ready[0]-2)) and len(set(nodes.values())) == len(nodes),
          "missing or duplicate decision row")
    widths = [len(set(group)) for group in states]
    check(len(words) == 102+sum(widths) <= price()[str(n)]["words"], "layout count")
    return dict(bits=n, words=len(words), layers=widths, ready_addresses=list(ready),
                samples=[(i+1)*p+p//2 for i in range(n)], ready_raw=(n+1)*p+p//2+4,
                binary_sha256=sha256(data).hexdigest(), table_sha256=sha256(bytes(program.table)).hexdigest(),
                handlers_sha256=handlers, paths_sha256=sha256(json_bytes(observed)).hexdigest(),
                arms=[program.table.count(i) for i in (0, 1)])
