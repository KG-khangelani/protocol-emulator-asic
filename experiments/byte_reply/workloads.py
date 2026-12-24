# SPDX-License-Identifier: Apache-2.0
"""Public tests on full and seven-class chips. Interpret only external status and pins."""
from __future__ import annotations

from collections import Counter

from experiments.dense_store import model
from experiments.resident_io.spi import frame
from experiments.resident_io.traces import Pins, check
from experiments.serial_spi.workloads import IDLE, P, exchange, expect, offer, serial
from . import firmware


class Wire(model.Trace):
    """Re-use the G32 external observer while retaining all eight observations in the vectors."""
    def run(self, inputs):
        return [Pins(*r[:3]) for r in super().run(inputs)]


def suite(kind):
    table = firmware.pressure()
    return dict(compact=firmware.assemble(table, kind=kind),
                explicit=firmware.assemble(table, packing="explicit", kind=kind),
                previous=firmware.assemble(firmware.previous(), kind=kind, yes=0x96, no=0x69),
                slow=firmware.assemble(table, kind=kind, period=434))


def batch(tr, name, program, passes):
    length = tr.load(name, program.image)
    first = len(tr.records)
    table = program.table
    payloads = program.image["payloads"]
    classes, commands, combinations = Counter(), set(), set()
    for i in range(256*passes):
        v = (i*197+31) % 256
        commands.add(v)
        decision = table[v]
        request = (classes[decision]*53+3) % 256
        classes[decision] += 1
        combinations.add((decision, request))
        offer(tr, v, 8)
        widths = tuple(15+((i >> (j % 10)) & 1) for j in range(16))
        exchange(tr, payloads["TX0" if decision else "TX1"], request, widths)
    check(len(commands) == 256 and (passes < 4 or len(combinations) == 512), "byte coverage")
    check(set(tr.records[first::11]) == {3} and set(tr.records[first+1::11]) == {0, 0x62, 0x63},
          "intervening loader or disable")
    pcs = set(tr.records[first+6::11])
    check(128 in pcs and max(pcs) < len(program.image["words"]), "upper program unreachable")
    if name == "explicit":
        check(254 in pcs, "last word not seen")
    return dict(services=sum(classes.values()), commands=len(commands), class_request_pairs=len(combinations),
                launch_counts=[classes[0], classes[1]], loader_edges=length,
                highest_pc=max(pcs), active_edges=(len(tr.records)-first)//11)


def cuts(tr, program):
    tr.load("retained", program.image)
    n, worst = 0, 0
    for bit in (1, 0):
        v = program.table.index(bit)
        answer = 0xa5 if bit else 0x3c
        offer(tr, v, 8)
        for cut in range(5, 257):
            wire = [128 | x for x in frame(cut & 255)]
            expect(tr.run(wire[:cut]), answer, P, partial=True)
            rows = tr.run([wire[cut-1] | 4]*4+[IDLE]*4)
            off = 1+max((i+1 for i, r in enumerate(rows) if r.oe & 8), default=0)
            check(off <= 6 and all(r.oe == r.value == 16 and not r.halted for r in rows[off-1:]),
                  ("changed class on a cut", v, cut))
            worst = max(worst, off)
            n += 1
        exchange(tr, answer, 0x69)
    check(n == 504 and worst == 6, "incomplete retry test")
    return dict(cuts=n, drained=2, release_clocks=worst)


def faults(tr, program):
    tr.load("stall", program.image)
    stalls = []
    for half in range(16):
        offer(tr, half, 8)
        wire = [128 | x for x in frame(0x69)]
        pos = 16*half
        tr.run(wire[:pos])
        rows = tr.run([wire[pos]]*105)
        error = next(i for i, r in enumerate(rows) if r.value == 64)
        check(error < 99 and all(r.oe == r.value == 64 and not r.halted for r in rows[error:]), "lost stall")
        stalls.append(error+1)
        tr.run([IDLE]*10)
    offer(tr, 32, 8)
    exchange(tr, 0x3c, 0x69)
    rows = tr.run(serial(32, 8, stop=0)+[IDLE]*12)
    check(all(r.oe == r.value == (64 if i == 155 else 0) for i, r in enumerate(rows)), "bad stop")
    stale = [tr.edge(IDLE, ui=key).status for key in (0x63, 0x62)]
    check(stale == [1, 0x69], "RX lifetime")
    tr.load("break", program.image)
    rows = tr.run([4]*65750)
    check([i for i, r in enumerate(rows) if r.oe] == [155] and rows[155].value == 64, "break retriggered")
    check(not any(r.oe for r in tr.run([IDLE]*15)), "break recovery")
    offer(tr, 33, 8)
    exchange(tr, 0xa5, 0xbc)
    rows = tr.run([4]+[IDLE]*175)
    check(all(not r.oe for r in rows), "false start accepted")
    rows = tr.run(serial(32, 8)+[IDLE]*100)
    check([i for i, r in enumerate(rows) if r.value == 64] == [238, 239], "timeout")
    w = serial(32, 8)+[IDLE]*60
    w[153:175] = [128]*22
    rows = tr.run(w)
    check(next((i for i, r in enumerate(rows) if r.oe), None) == 156 and rows[156].value == 64
          and not any(r.oe & 8 for r in rows), "post-stop selection guard")
    return dict(stall_steps=stalls, held_break=65750, false_start=1, rejected_preselection=156,
                bad_stop=155, stale_after_bad_stop=stale, missing_selection=[238, 239])


def glitches(tr, program):
    tr.load("center-counterexample", program.image)
    result = []
    for tick, expected, delta in ((None, 0x3c, 0), (16, 0xa5, 0), (17, 0xa5, 16)):
        raw = serial(32, 8)+[IDLE]*(6+delta)
        if tick is not None:
            raw[tick] ^= 128
        centers = sum((raw[(j+1)*16+8] >> 7) << j for j in range(8))
        rows = tr.run(raw)
        ready = next(i for i, r in enumerate(rows) if r.oe)
        check(centers == 32 and ready == 156+delta and rows[ready].value == 16, "probe timing")
        exchange(tr, expected, 0x69)
        result.append(dict(flipped=tick, centers=centers, ready=ready, reply=expected))
    return result


def run(kind, out, programs):
    tr = Wire(kind)
    batches = {n: batch(tr, n, programs[n], p) for n, p in (("compact", 4), ("explicit", 1), ("previous", 1))}
    tr.load("slow", programs["slow"].image)
    selected = (0, 1, 31, 32, 33, 127, 128, 255)
    for v in selected:
        offer(tr, v, 8, period=434)
        exchange(tr, 0xa5 if programs["slow"].table[v] else 0x3c, v^0xff)
    record = dict(batches=batches, slow=list(selected), retries=cuts(tr, programs["compact"]),
                  faults=faults(tr, programs["compact"]), disturbances=glitches(tr, programs["compact"]))
    record["trace"] = tr.save(out / "byte.hex") if out else tr.summary()
    return record
