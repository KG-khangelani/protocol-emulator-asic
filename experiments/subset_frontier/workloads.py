# SPDX-License-Identifier: Apache-2.0
"""Matched pin tests for the two minimal sets, including the necessity fixture."""
from __future__ import annotations

from experiments.four_op.workloads import comparison, late_data
from experiments.resident_io.spi import NORMAL, check_transfer, frame, registers
from experiments.resident_io.traces import Trace, check
from .census import SELECT, REQUEST, ON, OFF, DONE, HALT, cuts


def start(trace, tx):
    row = trace.edge(tx, ui=0xe1)
    check(row.oe == 0, "TX write contention")
    for _ in range(2):
        trace.edge(4, enable=False)
    idle = trace.run([4]*SELECT)
    check(all((r.oe, r.value, r.halted) == (48, 0, False) for r in idle), "idle")


def witness(t, program):
    """Exercise the exact normal path and every interrupted alternative."""
    t.load("necessity", program, 0)
    wire = frame(REQUEST)
    start(t, 0)
    rows = t.run(wire)
    check_transfer(rows, 0, NORMAL)
    registers(t, REQUEST, 0)
    for tick, row in enumerate(rows, SELECT):
        check((bool(row.oe & 8), bool(row.value & 16), row.halted) ==
              (ON <= tick < OFF, tick >= DONE, tick >= HALT), "wrong necessity fixture")
    worst = 0
    count = 0
    for cut, pins in cuts():
        start(t, 0)
        branch = t.run(pins)
        check(branch[:cut] == rows[:cut], ("unequal prefix", cut))
        quiet = branch[cut:cut+8]
        off = next((i for i, r in enumerate(quiet) if r.oe == 48), 8)
        check(rows[cut-1].oe == 56 and off < 6 and all(r.oe == 48 for r in quiet[off:])
              and all(not r.halted and not r.value & 48 for r in quiet), ("bad abort", cut))
        check_transfer(branch[cut+8:], 0, NORMAL)
        registers(t, REQUEST ^ 255, 0)
        count += 1
        worst = max(worst, off+1)
    check(count == 252, "incomplete abort fixture")
    return dict(cuts=count, last_release=worst)


def sensitivity(t, program, *, split):
    """Invert MOSI for one public sampling tick at a time."""
    late = late_data(t, program, "changing")
    check(late == (REQUEST if split else REQUEST ^ 255), "wrong late data")
    t.load("probe", program, 0x5a)
    wire = frame(REQUEST)
    affected = []
    for pos in range(sum(NORMAL)):
        start(t, 0x5a)
        altered = wire.copy()
        altered[pos] ^= 2
        check_transfer(t.run(altered), 0x5a, NORMAL)
        data = t.edge(4, ui=0x62).status
        check(t.edge(4, ui=0x63).status == 1, "no result")
        if data != REQUEST:
            check(data == REQUEST ^ (128 >> (pos//32)), "unrelated bit changed")
            affected.append(pos)
    expect = list(range(18 if split else 2, 256, 32))
    check(affected == expect, ("sample aperture changed", affected))
    return dict(late_mosi=late, single_tick_probes=sum(NORMAL), sensitive_ticks=affected)


def model(out, step, split):
    traces, controls = {}, {}
    for name, program in (("step", step), ("split", split)):
        t = Trace()
        controls[name] = dict(necessity=witness(t, program),
                              aperture=sensitivity(t, program, split=name == "split"))
        if name == "split":
            controls[name]["matched"] = comparison(t, program)
        traces[name] = t.summary()
        t.write(out / (name+".hex"))
    boot = Trace()
    boot.load("spi", split)
    boot.write(out / "pairs.hex")
    traces["pairs"] = boot.summary()
    return dict(controls=controls, traces=traces)
