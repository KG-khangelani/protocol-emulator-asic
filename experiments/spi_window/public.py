# SPDX-License-Identifier: Apache-2.0
"""Matched public cases on v1 and the E0072 experimental core."""
from __future__ import annotations

from itertools import accumulate

from experiments.resident_io.compare import RX, TX, judge, requests, score
from experiments.resident_io.spi import frame
from experiments.resident_io.traces import Pins, Trace, check
from tools.assembler import json_bytes


class Public:
    """Append public edges, charging synchronization and keeping RX through an abort."""

    def __init__(self, image, graph):
        self.g = graph
        self.trace = Trace()
        self.trace.load("load", image)
        self.r = 0

    def case(self, name, wire, tx=TX):
        t, g = self.trace, self.g
        check(name not in t.offsets, "duplicate probe")
        t.offsets[name] = len(t.records)//6
        t.edge(tx, ui=0xe1)
        t.edge(4, enable=False)
        t.edge(4, enable=False)
        path = [4]*5 + wire + [wire[-1]]*2
        outputs = []
        q = valid = incoming = 0
        for i, pins in enumerate(path):
            raw = 4 if i < 2 else path[i-2]
            before = g.nodes[q]
            if g.actions.get(before.pc, (False, False))[1]:
                incoming = ((incoming << 1) | (raw >> 1 & 1)) & 255
                if before.taken == 7:
                    self.r, valid = incoming, 1
            q = g.advance(q, raw)
            n = g.nodes[q]
            state = 2 if n.halt else int(n.left != 0)
            status = state*64+32+(n.pc & 31)
            ui = 0
            if i == len(path)-2:
                ui, status = 0x62, self.r
            if i == len(path)-1:
                ui, status = 0x63, valid
            miso = (tx >> (8-n.display) & 1) if n.display else 0
            row = Pins(status, n.marker*16+miso*8, 56 if n.display else 48)
            if g.extended:
                t.records.extend((3, ui, pins, *row))
            else:
                check(t.edge(pins, ui=ui) == row, ("reference model disagreement", name, i, row))
            outputs.append(row)
        check(all(r.oe == 48 and not r.value and not r.halted for r in outputs[:5]), "idle")
        return outputs[5:-2], outputs[-2].status, outputs[-1].status


def suite(bench):
    observed, windows = [], {}
    for name, widths, stimulus in requests():
        rows, data, valid = bench.case(name, stimulus)
        windows[name] = (len(observed), len(observed)+len(rows), widths)
        observed.extend(rows)
        observed.extend([Pins(data, 0, 0), Pins(valid, 0, 0)])
    summary, outcomes = score(observed, windows)
    check(len(windows) == 331 and set(outcomes.values()) <= {"delivered", "stall"} and
          (summary["aborts_passed"], summary["stalls_passed"]) == (252, 16), summary)
    return summary


def successful(bench, lo, hi):
    """Vary the two bytes and all sixteen widths. Include the corner products."""
    cases = [(0, 255, (lo,)*16), (255, 0, (hi,)*16), (0x55, 0xaa, (hi, lo)*8),
             (0xaa, 0x55, (lo, hi)*8)]
    for j in range(16):
        widths = tuple(lo+(i*i+11*i+17*j) % (hi-lo+1) for i in range(16))
        cases.append(((j*41+93) % 256, (j*13+7) % 256, widths))
    for j, (tx, rx, widths) in enumerate(cases):
        rows, data, valid = bench.case(f"mixed-{j}", frame(rx, widths), tx)
        check((data, valid) == (rx, 1) and rows[-1].halted and rows[-1].value == 16, "bad duplex")
        for bit, rise in enumerate(list(accumulate(widths))[::2]):
            expected = (tx >> (7-bit) & 1)*8
            check(all(r.oe == 56 and r.value == expected for r in rows[rise-3:rise+3]),
                  ("missed requester window", bit, rise))
        check(all(r.oe == 48 for r in rows[sum(widths)+7:]), "late final release")
    return len(cases)


def missing(bench):
    """Erase the entire low half of one interior bit. This is outside the contract."""
    done = []
    for width in range(15, 24):
        for bit in range(1, 8):
            wire = frame(RX, (width,)*16)
            for i in range(2*bit*width, (2*bit+1)*width):
                wire[i] |= 1
            rows, data, valid = bench.case(f"missing-{width}-{bit}", wire)
            if rows[-1].halted and rows[-1].value == 16:
                done.append([width, bit, data, valid])
    return dict(cases=63, done=done)


def cut(bench, width, when):
    s = frame(RX, (width,)*16)
    start = s[:when]+[s[when-1] | 4]*4+[4]*4
    rows, data, valid = bench.case(f"cut-{width}-{when}", start+frame(255-RX))
    gap = rows[when:when+8]
    release = next((j+1 for j, row in enumerate(gap) if row.oe == 48), None)
    check(release and all(r.oe == 48 for r in gap[release:]), "never released")
    retry = judge(rows[when+8:], (16,)*16, 255-RX, data, valid)
    return dict(width=width, cut=when, release=release, retry=retry, rx=data, valid=valid,
                early_done=any(r.value == 16 for r in gap), early_halt=gap[-1].halted)


def stress(bench, name):
    result = {}
    for label, start, rest in (("simultaneous", [0]*16, 5), ("exhausted", [0]*67, 4),
                               ("first_timeout", [0]*66, 4), ("park", [0]*2+[4], 1),
                               ("short_high", frame(RX)[:241], 0),
                               ("no_deselect", frame(RX)[:256], 0)):
        rows, _, _ = bench.case(label, start+[rest]*150)
        tail = rows[len(start):]
        result[label] = dict(off=1+max((i+1 for i, r in enumerate(tail) if r.oe == 56), default=0),
                             halt=next((i+1 for i, r in enumerate(tail) if r.halted), None))
    if name in ("legacy", "wide"):
        for width in (6, 81, 82):
            widths = (6, 7)*8 if width == 6 else (width,)*16
            rows, data, valid = bench.case("boundary-"+str(width), frame(RX, widths))
            result[str(width)] = judge(rows, widths, RX, data, valid)
    return result


def probes(name, image, graph, bounds):
    bench = Public(image, graph)
    results = {}
    if name in ("four", "compact", "adaptive", "omitted", "legacy", "wide", "triple", "exact"):
        results["historical"] = suite(bench)
    if bounds:
        lo, hi = bounds
        results["mixed"] = successful(bench, lo, hi)
        results["max_cut"] = cut(bench, hi, hi*16)
        last = results["max_cut"]
        check(last["retry"] == "delivered" and last["release"] <= 6 and not last["early_done"]
              and not last["early_halt"], ("max-width cut", last))
    if name in ("four", "compact", "adaptive", "omitted"):
        results["erased_low"] = missing(bench)
    if name in ("legacy", "wide", "one_guard", "overrun"):
        results["boundary"] = stress(bench, name)
        results["after_rise"] = cut(bench, 15, 16)
        results["last_fall"] = cut(bench, 66, 1056)
    if name in ("exact", "triple", "unchecked", "adaptive", "four", "wide"):
        # Instead of the last falling edge, keep SCK high even through deselection.
        wire = frame(RX)[:256]+[1]*16+[5]*12
        rows, data, valid = bench.case("no-final-fall", wire)
        end = rows[-1]
        results["no_final_fall"] = dict(done=end.value == 16, stall=end.value == 32,
                                        halted=end.halted, data=data, valid=valid)
    if name == "initial":
        rows, data, valid = bench.case("release", frame(RX, (15,)*16))
        results["rejected"] = judge(rows, (15,)*16, RX, data, valid)
        results["final_off"] = next(i for i, r in enumerate(rows[240:]) if r.oe == 48)
    return bench.trace, results


def store(out, name, trace):
    trace.write(out / (name+".hex"))
    (out / (name+"-offsets.json")).write_bytes(json_bytes(trace.offsets))
    return trace.summary()
