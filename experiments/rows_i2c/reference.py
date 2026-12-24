# SPDX-License-Identifier: Apache-2.0
"""Reconstruct B1 public events from the row machine and scripted target."""
from __future__ import annotations

import heapq

from experiments.i2c.target import Target
from experiments.resident_io.traces import check
from experiments.timed_rows.model import State, transition
from tools.i2c_oracle import observation_edge
from .cases import key, payloads
from .firmware import image


def simulate(case):
    """Skip unobservable holds only inside AT and UNTIL countdowns.

    The engine consumes the input present before the edge two clocks
    earlier. Pin events are strictly post-edge, even on a clock tick.
    Advance only to the first possible new observation or expiry. Every
    scheduled change of target drive still gets resolved on its own grid.
    """
    words = [int(w, 16) for w in image(*key(case))["words"]]
    target = Target(case.intent, response=case.response, stretches=case.stretches,
                    glitch_release=1 if case.name == "negative-sda-high-glitch" else None)
    tx = tuple(payloads(case).values())
    s = State()
    sampled, pull = 3, 0
    rx, valid = (0x5a if case.warm else 0), 0
    pending, changes = [], []
    rows = [dict(t=0, out=0, oe=0, state="RUN", pc=0, rx=rx, rx_valid=0, target_out=0, target_oe=0, bus=3)]

    def resolve(tick, *, last=False):
        nonlocal pull
        previous = rows[-1]
        for event in target.controller(tick, previous, {"oe": s.oe}):
            heapq.heappush(pending, event)
        while pending and pending[0][0] == tick:
            _, mask, value = heapq.heappop(pending)
            pull = (pull & ~mask) | value
        bus = ((s.value & s.oe) | ~s.oe) & ~pull & 3
        if previous["bus"] != bus:
            changes.append((observation_edge(tick), bus))
            for event in target.bus(tick, previous["bus"], bus):
                heapq.heappush(pending, event)
        row = dict(t=tick, out=s.value, oe=s.oe, state=("RUN", "WAIT", "HALT", "FAULT")[s.mode],
                   pc=s.pc, rx=rx, rx_valid=valid, target_out=0, target_oe=pull, bus=bus)
        if last or row != dict(previous, t=tick):
            rows.append(row)

    tick = 4
    while tick <= 8_000_000:
        while pending and pending[0][0] < tick:
            resolve(pending[0][0])
        while changes and changes[0][0] <= tick:
            _, sampled = changes.pop(0)
        w = words[s.pc]
        s, write = transition(s, w, sampled, tx)
        if write is not None:
            rx, valid = write, 1
        resolve(tick)
        if s.mode >= 2:
            while pending and pending[0][0] < tick+800:
                resolve(pending[0][0])
            resolve(tick+800, last=True)
            return rows
        if s.mode == 1:
            rule = w >> 11 & 3
            check(rule in (0, 1), "unsupported wait in I2C model")
            end = tick+4*s.left
            if rule == 1:
                if changes:
                    end = min(end, changes[0][0])
                if pending:
                    end = min(end, observation_edge(pending[0][0]))
            s = s._replace(left=s.left-(end-tick)//4+1)
            tick = end
        else:
            tick += 4
    raise ValueError("unterminated B1 transaction")
