# SPDX-License-Identifier: Apache-2.0
"""Relate solver evidence to specific raw sample numbers and observed pin values."""
from __future__ import annotations

import json

from experiments.resident_io.traces import check


def frames(path, top, fields):
    scope, keys, current, rows = [], {}, {}, []
    stamp = -5
    with path.open(encoding="ascii") as lines:
        for line in lines:
            if line.startswith("$scope "):
                scope.append(line.split()[2])
            elif line.startswith("$upscope "):
                scope.pop()
            elif line.startswith("$var ") and scope == [top]:
                _, _, width, token, name, *_ = line.split()
                if name in fields:
                    check(token not in keys, "aliased witness field")
                    keys[token] = name, int(width)
            elif line.startswith("#"):
                if stamp % 10 == 0:
                    check(current.keys() == fields, "incomplete witness")
                    rows.append(current.copy())
                stamp += 5
                check(stamp == int(line[1:]), "wrong witness spacing")
            elif line.startswith("b"):
                bits, token = line[1:].split()
                if token in keys:
                    name, width = keys[token]
                    check(len(bits) == width, "wrong probe width")
                    current[name] = bits
    check(stamp > 0 and stamp % 10 == 0, "incomplete VCD")
    return rows


def read(out, name, top, fields, times, trace="trace"):
    path = out / name / "check/engine_0" / trace
    report = json.loads(path.with_suffix(".json").read_bytes())
    kind = "$cover" if name == "observe_hit" else "$assert"
    check(report["top"] == top and report["steps"] == times[-1] and
          [(e["type"], e["step"]) for e in report["assertions"]] == [(kind, t) for t in times],
          "different solver event")
    rows = frames(path.with_suffix(".vcd"), top, fields)
    check(len(rows) == times[-1]+1, "incomplete counterexample")
    return rows


def observer(rows, start, *, mutation=False):
    # The VCD includes the initial reset. Tick t consumes row start+t.
    raw_times = (1, 3, 13, 25, 73, 585, 617, 621, 623)
    pins = (0, 3, 1, 2, 0, 1, 2, 3, 0)
    value = sum(int(rows[start+t]["raw"][7-p]) << i for i, (t, p) in enumerate(zip(raw_times, pins)))
    observed = rows[start+627]
    check(int(observed["seen"], 2) == value and int(observed["tick"], 2) == 627, "wrong observation index")
    if mutation:
        value = value & ~1 | int(rows[start+1]["raw"][6])
    marker = 32 if not value & 386 and (value & 13).bit_count() >= 2 and (value & 112).bit_count() >= 2 else 16
    for t in range(629):
        row = rows[start+t]
        check(int(row["tick"], 2) == t and int(row["value"], 2) == int(row["oe"], 2) ==
              (marker if t == 627 else 0), ("wrong marker shape", t))
    return [int(observed["seen"], 2), value, marker]


def extract(out):
    fields = {"tick", "raw", "seen", "value", "oe"}
    seq = read(out, "observe_hit", "probes", fields, [629, 1259], "trace1")
    pair = [observer(seq, 1), observer(seq, 631)]
    bad = observer(read(out, "wrong_pin", "probes", fields, [629]), 1, mutation=True)
    peer = read(out, "early", "bridge", {"symbol", "pins", "value", "oe", "reply"}, [193])
    start = 7
    symbol = sum(int(peer[start+24+16*i]["pins"][0]) << i for i in range(9))
    check(symbol == int(peer[start]["symbol"], 2) == 1 and peer[start+22]["pins"][0] == "0" and
          peer[start+24]["pins"][0] == "1", "early first sample")
    ready = next(i for i, row in enumerate(peer) if i > start and int(row["oe"], 2))
    drive = next(i for i, row in enumerate(peer) if i > start and int(row["oe"], 2) & 8)
    check(int(peer[ready]["value"], 2) == 16 and int(peer[drive]["oe"], 2) == 24, "wrong drive")
    return dict(observer=pair, wrong_pin=bad, early=dict(symbol=symbol, ready_vcd=ready, drive_vcd=drive,
                wanted=int(peer[drive]["reply"], 2) >> 7, observed=int(peer[drive]["value"], 2) >> 3 & 1))


def audit(out=None):
    receipt = dict(observer=[[101, 101, 32], [0, 0, 16]], wrong_pin=[56, 57, 32],
                   early=dict(symbol=1, ready_vcd=178, drive_vcd=192, wanted=1, observed=0))
    if out:
        check(extract(out) == receipt, "changed solver witness")
    return receipt
