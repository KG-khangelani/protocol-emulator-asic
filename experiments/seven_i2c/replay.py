# SPDX-License-Identifier: Apache-2.0
"""Audit the scripted peer, the original G2 oracle and public receive timing."""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from hashlib import sha256
import heapq
import json

from experiments.i2c.target import Target
from experiments.resident_io.traces import check
from tools.i2c_oracle import DEADLINE, assess, observation_edge
from .cases import FIELDS, cases, historical, images, pack


def resolve(case, rows):
    """Rebuild a public trace from controller changes and a known idle start.

    Run the target strictly from the controller pins. An earlier SCL fall
    can move a target change between two retained observations. Process
    queued events there too and drop observations that no longer change.
    """
    target = Target(case.intent, response=case.response, stretches=case.stretches,
                    glitch_release=1 if case.name == "negative-sda-high-glitch" else None)
    queue = []
    pull = 0
    previous = rows[0]
    yield previous
    for row in rows[1:]:
        while True:
            t = min(row["t"], queue[0][0]) if queue else row["t"]
            current = row if t == row["t"] else previous
            for event in target.controller(t, previous, current):
                heapq.heappush(queue, event)
            while queue and queue[0][0] == t:
                _, mask, value = heapq.heappop(queue)
                pull = (pull & ~mask) | value
            # Preserve the deliberately illegal active-high control here.
            # The G2 oracle checks legal open-drain resolution separately.
            bus = ((current["out"] & current["oe"]) | ~current["oe"]) & ~pull & 3
            for event in target.bus(t, previous["bus"], bus):
                heapq.heappush(queue, event)
            after = dict(current, t=t, target_out=0, target_oe=pull, bus=bus)
            if after != dict(previous, t=t) or t == rows[-1]["t"]:
                yield after
            previous = after
            if t == row["t"]:
                break


def reference_trace(case, trace):
    """Undo only the measured controller changes, then re-time the target.

    At the new DRIVE address v1 is still waiting. At the new SAMPLE
    address v1 is ready to execute STEP and SCL is still released. Every
    later address moves back one. Keep RX, markers and timestamps intact.
    The historical G4 trace digest checks the whole reconstructed stream.
    """
    if case.intent.kind == "write":
        return trace
    drive, = (i["pc"] for i in images()[case.intent.kind]["instructions"]
              if i["opcode"] == "DRIVE" and i["operands"]["tx"] == 0)
    restored = []
    for row in trace:
        pc = row["pc"]
        if pc == drive:
            check(row["state"] == "RUN", "unexpected DRIVE state")
            row = dict(row, pc=pc-1, state="WAIT")
        elif pc > drive:
            oe = row["oe"] & ~1 if pc == drive+1 else row["oe"]
            row = dict(row, pc=pc-1, oe=oe)
        restored.append(row)
    return list(resolve(case, restored))


def capture(case, trace, report, tx0):
    """Reconstruct every bit from the bus before its synchronizer input edge."""
    sample_pc, = (i["pc"] for i in images()[case.intent.kind]["instructions"]
                  if i["opcode"] == "SAMPLE" and i["operands"]["tx"] == 0)
    samples = [r for p, r in zip(trace, trace[1:]) if p["pc"] == sample_pc and r["pc"] == sample_pc+1]
    # G2 identifies each wire bit by its rising edge. Recover the
    # following falling edge independently from the resolved clock.
    edges = [r["t"] for p, r in zip(trace, trace[1:]) if p["bus"] & 1 and not r["bus"] & 1]
    falls = [edges[bisect_left(edges, e["t"]+1)] for e in report["events"] if e.get("label") == "read_data"]
    check(len(samples) == len(falls) == 8, "incomplete receive")
    times = [r["t"] for r in trace]
    byte, lags = 0, []
    for i, (sample, fall) in enumerate(zip(samples, falls)):
        t = sample["t"]
        # A public transition on the grid edge is strictly AFTER it.
        raw = trace[bisect_left(times, t-8)-1]
        byte = byte*2 + ((raw["bus"] >> 1) & 1)
        expected = -1 if tx0 & (128 >> i) else 1+case.sample_delay
        check(t-fall == 4*expected, ("wrong sample offset", case.name, i))
        lags.append(expected)
    for r in (samples[-1], trace[-1]):
        check((r["rx"], r["rx_valid"]) == (byte, 1), ("raw RX disagreement", case.name))
    return byte, lags


def errors(report):
    return sorted({e["kind"] for e in report["errors"]})


def deadline(case, trace):
    """A WAIT_PIN must advance on the first observed high, even at D."""
    (nth, delay), = case.stretches.items()
    rises = [r["t"] for p, r in zip(trace, trace[1:]) if p["oe"] & 1 and not r["oe"] & 1]
    release = rises[nth-1]
    observed = observation_edge(delay) if delay is not None else None
    elapsed = min(DEADLINE, observed or DEADLINE)
    # First transition out of the input wait after this release.
    p, r = next((p, r) for p, r in zip(trace, trace[1:])
                if p["t"] > release and p["state"] == "WAIT" and r["state"] == "RUN")
    check(r["t"]-release == elapsed, ("WAIT_PIN decision time", case.name))
    if case.intent.timeout_release:
        marked = next(s["t"] for s in trace if s["out"] & 28)
        halted = next(s["t"] for s in trace if s["state"] == "HALT")
        check((marked-r["t"], halted-r["t"]) == (4, 8), "late timeout cleanup")
    else:
        check(p["pc"]+1 == r["pc"], "winning high did not advance")
    return elapsed//4


def inspect(case, record):
    name, _, tx0, _, values = record
    rows = [dict(zip(FIELDS, entry, strict=True)) for entry in values]
    check(pack(case, rows) == record, "wrong case, program or payload")
    old = 0x5a if case.warm else 0
    check(values[0] == [0, 0, 0, "RUN", 0, old, 0, 0, 0, 3] and
          values[1] == [4, 0, 28, "RUN", 1, old, 0, 0, 0, 3], "bad idle or stale valid")
    check(list(resolve(case, rows)) == rows, ("target or change times disagree", name))
    trace = [dict(r, t=r["t"]-4) for r in rows[1:]]
    report = assess(trace, case.intent)
    check(errors(report) == list(case.errors), ("wrong oracle verdict", name, errors(report)))
    check(trace[-1]["state"] == "HALT" and trace[-1]["t"] == report["halt"]+800,
          "missing terminal hold")
    check(all(type(r["pc"]) is int and 0 <= r["pc"] < len(images()[case.intent.kind]["words"])
              for r in trace), "invalid public PC")
    return trace, report


def analyze(raw):
    base = historical()
    counts, accepted, terminal, negatives = Counter(), Counter(), Counter(), {}
    durations = {k: [] for k in images()}
    widths = {k: ([], []) for k in images()}
    lags = Counter()
    timing = {}
    deadlines = {}
    event_count = 0
    matched = Counter()
    for i, (case, line) in enumerate(zip(cases(), raw.splitlines(), strict=True)):
        record = json.loads(line)
        trace, report = inspect(case, record)
        name, kind = case.name, case.intent.kind
        event_count += len(trace)+1
        group = "matrix" if i < len(base) else "extra"
        counts[group] += 1
        if case.errors:
            negatives[name] = errors(report)
        else:
            accepted[group] += 1
            if group == "matrix":
                terminal[report["outcome"]] += 1
        if group == "matrix":
            original = reference_trace(case, trace)
            wire = (json.dumps(original, sort_keys=True, separators=(",", ":"))+"\n").encode()
            check(sha256(wire).hexdigest() == base[i]["trace_sha256"], ("G4 trace differs", name))
            matched[kind] += 1
        if group == "matrix" and not case.errors and case.stretches:
            delay, = case.stretches.values()
            observed = deadline(case, trace)
            row = deadlines.setdefault(str(delay), dict(cases=0, decision_clocks=observed))
            check(row["decision_clocks"] == observed, "inconsistent delay")
            row["cases"] += 1
        if i < 768:
            durations[kind].extend(report["periods"])
            edges = [(r["t"], r["bus"] & 1) for p, r in zip(trace, trace[1:])
                     if (p["bus"] ^ r["bus"]) & 1]
            for (start, level), (end, _) in zip(edges, edges[1:]):
                widths[kind][level].append(end-start)
        if kind != "write" and report["outcome"] == "OK" and (not case.errors or case.sample_delay):
            result, sample_lags = capture(case, trace, report, record[2])
            if group == "matrix":
                lags.update(sample_lags)
            else:
                timing[name] = dict(rx=result, offsets=sorted(set(sample_lags)))
        if case.warm:
            check(timing["old"]["rx"] == trace[0]["rx"] != trace[-1]["rx"], "failed warm start")
            stale = [dict(r, rx=trace[0]["rx"]) if r["state"] == "HALT" else r for r in trace]
            check(errors(assess(stale, case.intent)) == ["received_byte"], "oracle accepted stale RX")
    check(set(lags) == {-1, 1} and matched == {"write": 353, "read": 352, "write_read": 455},
          "missing receive path or G4 case")
    check(len(deadlines) == 5 and all(r["cases"] == 76 for r in deadlines.values()),
          "incomplete stretch coverage")
    return dict(cases=dict(counts), accepted=dict(accepted), accepted_matrix_outcomes=dict(terminal),
                stretch_ticks=deadlines,
                historical_matches=dict(matched), sample_offsets={str(k): v for k, v in lags.items()},
                extra_reads=timing, rejections=negatives, stale_trace_control="received_byte",
                public_events=event_count,
                nominal={k: dict(shortest_ticks=min(v), fastest_hz=200000000/min(v),
                                 min_low_ticks=min(widths[k][0]), min_high_ticks=min(widths[k][1]))
                         for k, v in durations.items()})
