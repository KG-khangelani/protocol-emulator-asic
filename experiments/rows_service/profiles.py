# SPDX-License-Identifier: Apache-2.0
"""Independent observations of the G24, G31 and G45 peers against B1 images."""
from __future__ import annotations

from hashlib import sha256
from itertools import groupby

from experiments.resident_io.compare import TX, requests, score
from experiments.resident_io.spi import NORMAL, check_transfer, frame, registers
from experiments.resident_io.traces import Pins, check
from experiments.spi_aperture.workloads import aperture, counterexample, perturb
from experiments.spi_deadline.workloads import PAIRS, fixtures, retries, stationary
from experiments.subset_frontier.workloads import start
from experiments.timed_rows import model
from experiments.uart_training.workloads import levels, first_disagreement
from . import standalone


class Wire(model.Trace):
    def run(self, inputs):
        return [Pins(*row[:3]) for row in super().run(inputs)]


def suite():
    return dict(spi=standalone.spi(), earlier=standalone.spi(sample=13), unguarded=standalone.spi(check_low=False),
                short=standalone.spi(final=13), long=standalone.spi(final=15),
                uart=standalone.uart(), fast=standalone.uart(period=3))


def comparison(tr):
    windows, obs = {}, []
    for name, widths, stimulus in requests():
        start(tr, TX)
        lo = len(obs)
        obs.extend(tr.run(stimulus))
        windows[name] = (lo, len(obs), widths)
        obs.extend(tr.edge(stimulus[-1], ui=key) for key in (0x62, 0x63))
    result, verdicts = score(obs, windows)
    expected = dict(fixed_ticks_delivered=[15, 16], fixed_outcomes=dict(delivered=2, stall=60),
                    uneven="stall", aborts_passed=252, worst_abort_ticks=6, stalls_passed=16, worst_stall_ticks=21)
    check(len(verdicts) == 331 and result == expected, result)
    return dict(cases=len(verdicts), **result)


def boundaries(tr):
    cases, worst, earliest = 0, 0, {}
    for j in PAIRS:
        zero, wires = fixtures(j)
        for name, pins in wires.items():
            start(tr, 0xaa)
            rows = tr.run(pins)
            if name in ("high", "low"):
                pos = zero+(14 if name == "high" else -2)
                seen = stationary(rows[pos:])
                check(seen == [4, 6], ("early stall", j, name, seen))
                earliest[name] = seen
            elif "_cs" in name:
                pos = next(i for i, p in enumerate(pins) if p & 4)
                off = max([i+2 for i, row in enumerate(rows[pos:]) if row.oe & 8] or [1])
                check(off <= 6, ("late after CS", name, off))
                worst = max(worst, off)
            else:
                halves = [len(list(g)) for _, g in groupby(p & 1 for p in pins if not p & 4)]
                check(len(halves) == 17 and halves.pop() == 16 and set(halves) <= {15, 16}, "wrong peer")
                check_transfer(rows, 0xaa, tuple(halves))
                value = 1 << (8-j) if name == "P_data" else 1 << (7-j) if name.endswith("_data") else 0
                registers(tr, value, 0xaa)
            cases += 1
    check(cases == 75, "incomplete boundary coverage")
    return dict(cases=cases, release_halt=earliest, worst_cs=worst)


def minimum(tr):
    # First differ on the 17th selected sample of the half. Compare the whole trace
    # through the edge that first uses the differing synchronized SCK.
    pairs = {}
    tx = 0xa5
    for name, start_of_half in (("low", 0), ("high", 16)):
        ref = frame(0, NORMAL)
        stalled = ref[:start_of_half] + [ref[start_of_half]]*110
        onset = next(i for i, (a, b) in enumerate(zip(ref, stalled)) if a != b)
        check(onset == start_of_half+16 and ref[onset] ^ stalled[onset] == 1, "not a clock-only difference")
        start(tr, tx)
        legal = tr.run(ref)
        check_transfer(legal, tx, NORMAL)
        start(tr, tx)
        bad = tr.run(stalled)
        end = onset+2
        check(all((a.value, a.oe) == (b.value, b.oe) for a, b in zip(legal[:end+1], bad[:end+1])) and
              legal[end].oe == bad[end].oe == legal[end+1].oe == 56 and bad[end+1].oe == 48,
              "earlier visible divergence")
        check(stationary(bad[start_of_half:]) == [20, 21], "different stationary limits")
        pairs[name] = dict(raw_onset=onset, still_driving=end, first_off=end+1, halted=end+2)
    return dict(raw_clocks=dict(release=20, halt=21), synchronized=dict(release=18, halt=19), examples=pairs)


def casualties(tr, programs):
    checks = {}
    base = frame(0x69)
    for name in ("spi", "short", "long", "earlier", "unguarded"):
        tr.load("control-"+name, programs[name].image)
        start(tr, TX)
        legal = tr.run(perturb(0x69, (15,)*16, 29))
        rx = tr.edge(4, ui=0x62).status
        check(legal[-1].halted and legal[-1].value == (32 if name == "short" else 16)
              and rx == (0x96 if name == "earlier" else 0x69), "unexpected boundary result")
        if name != "short":
            check_transfer(legal, TX, (15,)*16)
        start(tr, TX)
        early = stationary(tr.run(base[:34]+[1]*100)[34:])
        start(tr, TX)
        late = stationary(tr.run(base[:256]+[0]*100)[256:])
        check(early == ([33, 34] if name == "unguarded" else [5, 7]) and
              late == [5, 21+(name == "long")-(name == "short")], ("wrong control", name))
        checks[name] = dict(shortest_marker=legal[-1].value, shortest_rx=rx,
                            early_high_release_halt=early, missing_deselect_release_halt=late)
    return checks


def training(tr, p):
    period, n = p.params["period"], p.params["training"]
    tr.load("uart"+str(period), p.image)
    values = ((0xa5, 0x3c), (0, 255), (0xff, 0), (0x96, 0x69))
    streams = []
    for a, b in values:
        tr.edge(a, ui=0xe1)
        tr.edge(b, ui=0xe4)
        for _ in range(2):
            tr.edge(enable=False)
        bits = levels(n, a, b)
        stop = period*len(bits)
        rows = tr.run([(i*137+a) % 256 for i in range(stop+4)])
        if period == 434:
            check(first_disagreement(rows, bits) is None, "G45 waveform mismatch")
        observed = bytes(r.value for r in rows)
        expected = bytes(x for x in bits for _ in range(period))+bytes([1]*4)
        check(observed == expected and all(r.oe == 1 and r.halted == (i >= stop) for i, r in enumerate(rows)),
              ("wrong output", period, a, b))
        received = [sum((observed[period*(2+10*i+j)+period//2] << j) for j in range(8)) for i in range(n+2)]
        check(received == [0x55]*n+[a, b], "training or live byte mismatch")
        streams.append(dict(tx=[a, b], halt_edge=stop+1, wire_sha256=sha256(observed).hexdigest()))
    return dict(cell_clocks=period, cells=len(bits), training=n, wire=streams)


def vectors(out=None, programs=None):
    programs = programs or suite()
    tr = Wire()
    tr.load("last-tick", programs["spi"].image)
    result = dict(comparison=comparison(tr), last=aperture(tr, "last"), obstruction=boundaries(tr),
                  indistinguishable=counterexample(tr, "last"), retries=retries(tr), limit=minimum(tr),
                  mutants=casualties(tr, programs), uart=training(tr, programs["uart"]),
                  fast=training(tr, programs["fast"]))
    result["trace"] = tr.save(out / "standalone.hex") if out else tr.summary()
    return result
