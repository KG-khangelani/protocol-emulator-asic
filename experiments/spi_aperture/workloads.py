# SPDX-License-Identifier: Apache-2.0
"""Exercise the public requester, the impossibility witness and boundary faults."""
from __future__ import annotations

import hashlib

from experiments.resident_io.compare import TX, requests, score
from experiments.resident_io.spi import NORMAL, check_transfer, frame, registers
from experiments.resident_io.traces import Trace, check
from experiments.subset_frontier.workloads import start
from .search import REQUESTS, REPLY, slow

SAMPLE = {"step": ("low", 2), "split": ("high", 2), "guarded": ("high", 13),
          "last": ("high", 14), "unsafe": ("high", 14)}


def perturb(byte, widths, k):
    """Invert the first K raw ticks of each bit, keeping SCK and CS."""
    result = frame(byte, widths)
    t = 0
    for low, high in zip(widths[::2], widths[1::2]):
        for tick in range(t, t + min(k, low+high)):
            result[tick] ^= 2
        t += low + high
    return result


def aperture(t, kind):
    phase, sample = SAMPLE[kind]
    cases, windows = 0, {}
    for low, high in ((15, 15), (15, 16), (16, 15), (16, 16)):
        widths = (low, high)*8
        reads = []
        for n in range(31):
            reply = (n*73+5) % 256
            data = (n*29+0x85) % 256
            start(t, reply)
            check_transfer(t.run(perturb(data, widths, n)), reply, widths)
            read = t.edge(4, ui=0x62).status
            check(t.edge(4, ui=0x63).status == 1, "missing result")
            check(read in (data, data ^ 255), "partially corrupt input")
            reads.append(read == data)
            cases += 1
        tick = (low if phase == "high" else 0) + sample
        check(reads == [n <= tick for n in range(31)], (kind, low, high, reads))
        windows[f"{low}/{high}"] = tick
    return dict(cases=cases, last_correct_prefix=windows)


def matched(t, kind):
    """Same matched requester and scoring. The 100-tick bound is common."""
    windows, obs = {}, []
    for name, widths, stimulus in requests():
        start(t, TX)
        lo = len(obs)
        obs.extend(t.run(stimulus))
        windows[name] = (lo, len(obs), widths)
        obs.extend(t.edge(stimulus[-1], ui=selector) for selector in (0x62, 0x63))
    summary, verdicts = score(obs, windows)
    check(len(verdicts) == 331 and summary["aborts_passed"] == 252 and
          summary["stalls_passed"] == 16 and summary["fixed_ticks_delivered"] == [15, 16] and
          summary["worst_abort_ticks"] == 6 and summary["fixed_outcomes"] == {"delivered": 2, "stall": 60}
          and summary["uneven"] == "stall" and
          summary["worst_stall_ticks"] == {"guarded": 23, "last": 24, "unsafe": 22}[kind], summary)
    raw = bytes(v for row in obs for v in row)
    return dict(summary, cases=len(windows), sampled_sha256=hashlib.sha256(raw).hexdigest())


def controls(t, kind):
    """Abort one tick before SCK falls, without parking high. Stress stalls."""
    def boundaries(wire, cut):
        start(t, TX)
        rows = t.run(wire)[cut:]
        off = next((i+1 for i, r in enumerate(rows) if r.oe == 48), None)
        stop = next((i+1 for i, r in enumerate(rows) if r.halted), None)
        check(off and all(r.oe == 48 for r in rows[off-1:]), "late redrive")
        return [off, stop]

    observed = {
        "unparked": boundaries(frame(0xab, (15,)*16)[:29]+[7]+[4]*12, 29),
        "high1": boundaries([0]*15+[1]+[0]*110, 16),
        "high13": boundaries([0]*15+[1]*13+[0]*110, 28),
        "stuck_high": boundaries([0]*15+[1]*110, 15),
        "short_final_high": boundaries(frame(0x85)[:240]+[1]+[0]*125, 241),
    }
    check(observed["unparked"] == [{"guarded": 4, "last": 6, "unsafe": 8}[kind], None], observed)
    if kind == "last":
        check(observed["high1"] == [35, 36] and observed["short_final_high"] == [19, 93], observed)
    if kind == "guarded":
        check(observed["high13"] == [22, 25], observed)
    return observed


def counterexample(t, kind):
    answers = []
    for byte in REQUESTS:
        for tx in (REPLY, REPLY ^ 255):
            start(t, tx)
            check_transfer(t.run(slow(byte)), tx, NORMAL)
            expected = 0 if kind == "step" else byte
            registers(t, expected, tx)
            answers.append(expected)
    # A 30-tick guarantee leaves no valid sample on a shortest bit.
    # Requests 00 and FF with unconstrained MOSI can be indistinguishable.
    shortest = (15,)*16
    zero, ff = frame(0, shortest), perturb(255, shortest, 30)
    check(zero == ff, "requests became distinguishable")
    start(t, REPLY)
    check_transfer(t.run(zero), REPLY, shortest)
    registers(t, 0, REPLY)
    return dict(late_replies=answers, indistinguishable=[0, 255])


def model(out, programs):
    traces, tests = {}, {}
    for kind, program in programs.items():
        t = Trace()
        t.load("firmware", program.image)
        row = dict(aperture=aperture(t, kind), search=counterexample(t, kind))
        if kind in ("guarded", "last", "unsafe"):
            row.update(matched=matched(t, kind), controls=controls(t, kind))
        tests[kind] = row
        traces[kind] = t.summary()
        t.write(out / (kind+".hex"))
    return dict(traces=traces, tests=tests)
