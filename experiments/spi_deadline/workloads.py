# SPDX-License-Identifier: Apache-2.0
"""Challenge the final sample and release bound at the public pins."""
from __future__ import annotations

from itertools import groupby

from experiments.resident_io.compare import TX, requests, score
from experiments.resident_io.spi import check_transfer, frame, registers
from experiments.resident_io.traces import Trace, check
from experiments.spi_aperture.workloads import aperture, counterexample, perturb
from experiments.subset_frontier.workloads import start
from .exclude import PAIRS, fixtures


def run_comparison(t):
    windows, obs = {}, []
    for name, widths, stimulus in requests():
        start(t, TX)
        lo = len(obs)
        obs.extend(t.run(stimulus))
        windows[name] = (lo, len(obs), widths)
        obs.extend(t.edge(stimulus[-1], ui=selector) for selector in (0x62, 0x63))
    result, verdicts = score(obs, windows)
    check(len(verdicts) == 331 and result == dict(fixed_ticks_delivered=[15, 16],
          fixed_outcomes=dict(delivered=2, stall=60), uneven="stall", aborts_passed=252,
          worst_abort_ticks=6, stalls_passed=16, worst_stall_ticks=37), result)
    return dict(cases=len(verdicts), **result)


def stationary(rows):
    """Last driven tick plus one, counting from one, includes both input stages."""
    off = max((i+2 for i, r in enumerate(rows) if r.oe & 8), default=1)
    halt = next(i+1 for i, r in enumerate(rows) if r.halted)
    check(off <= halt and all((r.oe, r.value, r.halted) == (48, 32, True)
                              for r in rows[halt-1:]), "bad stall")
    return [off, halt]


def boundaries(t):
    # Reconstruct timing from just the raw public pins, including all 15
    # prefixes used in the impossibility deduction at every possible j.
    total, results, longest = 0, {}, 0
    for j in PAIRS:
        zero, wires = fixtures(j)
        for name, pins in wires.items():
            start(t, 0xaa)
            rows = t.run(pins)
            if name in ("high", "low"):
                pos = zero + (14 if name == "high" else -2)
                observed = stationary(rows[pos:])
                check(observed == ([24, 25] if name == "high" else [23, 24]), (name, observed))
                results[name] = observed
            elif "_cs" in name:
                pos = pins.index(next(p for p in pins if p & 4))
                quiet = rows[pos:]
                release = max((i+2 for i, r in enumerate(quiet) if r.oe & 8), default=1)
                check(release <= 6, ("CS release", j, name, release))
                longest = max(longest, release)
            else:
                spans = [len(list(g)) for _, g in groupby(p & 1 for p in pins if not p & 4)]
                check(len(spans) == 17 and spans.pop() == 16 and set(spans) <= {15, 16}, "bad waveform")
                check_transfer(rows, 0xaa, tuple(spans))
                value = 1 << (8-j) if name == "P_data" else 1 << (7-j) if name.endswith("_data") else 0
                registers(t, value, 0xaa)
            total += 1
    check(total == 75, "missing obstruction control")
    return dict(trials=total, positions=list(PAIRS), public_release_halt=results, worst_cs=longest)


def faults(t, programs):
    # SCK goes high too early in bit 1. Delete its second low test.
    outcomes = {}
    wire = frame(0x69, (15,)*16)
    for label in ("tight", "omitted"):
        t.load(label, programs[label].image)
        start(t, TX)
        rows = t.run(wire[:34] + [1]*105)
        outcomes[label] = stationary(rows[34:])
    check(outcomes == dict(tight=[14, 15], omitted=[34, 35]), outcomes)
    tail = {}
    for label in ("short", "initial", "tight"):
        t.load("tail-"+label, programs[label].image)
        start(t, TX)
        rows = t.run(frame(0x69))
        tail[label] = dict(result=rows[-1].value)
        if label == "short":
            check(rows[-1].halted and rows[-1].value == 32, "short timeout escaped")
        else:
            check_transfer(rows, TX, (16,)*16)
            registers(t, 0x69, TX)
        start(t, TX)
        base = frame(0x69)
        tail[label]["last_stall"] = stationary(t.run(base[:240] + [1]*110)[240:])
    check([tail[k]["last_stall"][1] for k in ("short", "initial", "tight")] == [36, 94, 37], tail)
    return dict(early_high=outcomes, deselect=tail)


def retries(t):
    """Rearm after repeated late or early interruptions without a host edge."""
    widths = (15, 16, 16, 15)*4
    start(t, 0x59)
    worst = 0
    for cut in range(5, sum(widths)+1):
        wire = perturb(cut, widths, 29)
        check_transfer(t.run(wire[:cut]), 0x59, widths, prefix=True)
        rows = t.run([wire[cut-1] | 4]*4 + [4]*4)
        off = max((i+2 for i, r in enumerate(rows) if r.oe & 8), default=1)
        check(off <= 6 and not any(r.halted or r.value & 48 for r in rows), "missed retry")
        worst = max(off, worst)
    check_transfer(t.run(perturb(0xef, widths, 29)), 0x59, widths)
    registers(t, 0xef, 0x59)
    return dict(interruptions=sum(widths)-4, worst_release=worst, final_rx=0xef)


def model(out, programs):
    t = Trace()
    t.load("entry", programs["tight"].image)
    matched = run_comparison(t)
    requests = boundaries(t)
    continuous = retries(t)
    timing = aperture(t, "last")
    conflict = counterexample(t, "last")
    t.write(out / "tight.hex")
    controls = Trace()
    sensitivity = faults(controls, programs)
    controls.write(out / "controls.hex")
    return dict(traces=dict(tight=t.summary(), controls=controls.summary()), matched=matched,
                requests=requests, continuous=continuous, aperture=timing,
                counterexample=conflict, controls=sensitivity)
