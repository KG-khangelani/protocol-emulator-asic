# SPDX-License-Identifier: Apache-2.0
"""A small raw-word timing calculation for the four approved UART schedules."""
from __future__ import annotations

from experiments.protocol_pack.run import ROOT, require
from tools.uart_rx_oracle import expected_schedule
from .firmware import catalog
from .judge import historical_function


def expand(name):
    """Expand only finite forward LOOPs. Every other input choice is forbidden here."""
    words = [int(x, 16) for x in catalog()[name]["words"]]
    events = []
    pc = 0
    while pc < len(words):
        word = words[pc]
        events.append((pc, word))
        pc += 1
        if word >> 29 == 3:
            count, size = word & 255, word >> 24 & 31
            body = list(enumerate(words[pc:pc+size], pc))
            require(word == 0x60000000 | size << 24 | count and len(body) == size > 0
                    and all(w >> 29 != 3 for _, w in body), "unsupported LOOP")
            events.extend(count*body)
            pc += size
    return events


def schedule(name, matches=()):
    """Labels are byte coordinates. Keep the outputs independent of any payload choice."""
    matches = iter(matches)
    tick = 1
    awaiting = False
    index = 0
    tx = None
    writes, samples, polls = [], [], []
    for pc, word in expand(name):
        if word >> 29 == 3:
            pass
        elif word >> 30 == 3:
            when, level, limit = next(matches)
            require(word == 0xc8000000 | level << 26 | limit and tick <= when <= tick+limit,
                    "UART wait window")
            polls.append((tick, when, level))
            tick = when
        elif word >> 16 == 0x4000:
            tick += word & 65535
        elif word in (0x00010100, 0x00010101):
            writes.append((tick, "high" if word & 1 else "low"))
        elif word in (0xa0480000, 0xa0480002):
            require(not awaiting, "unexpected DRIVE")
            if index == 0:
                tx = word >> 1 & 1
            writes.append((tick, (tx, index)))
            awaiting = True
        elif word & 0xfff80007 == 0xa0500000:
            require(awaiting, "unprepared SAMPLE")
            tick += word >> 3 & 65535
            samples.append(tick)
            index = (index+1) % 8
            awaiting = False
        else:
            require(word == 0x80000000 and pc == 39 and index == 0 and not awaiting
                    and next(matches, None) is None, "terminal UART word")
            return writes, samples, polls, tick
        tick += 1
    raise ValueError("UART fallthrough")


def check_tx(period):
    writes, samples, polls, halt = schedule("tx"+str(period))
    required = [(1, "high")]
    for frame in (0, 1):
        start = 3+10*period*frame
        required += [(start, "low")]
        required += [(start+(i+1)*period, (frame, i)) for i in range(8)]
        required += [(start+9*period, "high")]
    commits = samples[7::8]
    require(writes == required and halt == 3+20*period and not polls
            and commits == [4+8*period, 4+18*period], "wrong TX coordinates")
    level = historical_function(ROOT / "test/test.py", "uart_tx_level")
    # The reference changes only at cell boundaries. Check both ends of
    # every static span with the old byte/complement matrix at each P.
    for first in range(256):
        second = 255-first
        for (edge, data), (finish, _) in zip(writes, writes[1:]+[(halt+1, None)], strict=True):
            if isinstance(data, tuple):
                slot, shift = data
                value = ((first, second)[slot] >> shift) & 1
            else:
                value = int(data == "high")
            require(level(edge, period, first, second) == value ==
                    level(finish-1, period, first, second), "TX cell endpoint")
    return dict(halt=halt, commits=commits, complement_pairs=256, coordinate_writes=16)


def check_rx(period, center):
    points = []
    for phase in range(16, 20):
        schedule_ref = expected_schedule(period=period, start_quarter=phase)
        starts = schedule_ref["detected_start"]
        checks = schedule_ref["checked_start"]
        stops = schedule_ref["checked_stop"]
        matches = [event for i in range(2) for event in (
            (starts[i], 0, 2*period), (checks[i], 0, 0), (stops[i], 1, 0))]
        writes, samples, polls, halt = schedule(("center" if center else "pin")+str(period), matches)
        # The first observed start must be the earliest low from idle on
        # each WAIT_PIN. Stop and start-center checks have no timeout slack.
        require(polls[0][0] == 2 and polls[3][0] == stops[0]+1
                and (starts[0]-2)*4 >= phase > (starts[0]-3)*4, "start phase")
        ideal = [n+i*period for n in schedule_ref["first_data"] for i in range(8)]
        offsets = [a-b for a, b in zip(samples, ideal, strict=True)]
        require([v for _, v in writes] == [(0, i) for i in range(8)]*2 and
                writes[0][0] == ideal[0]-int(center) and offsets == [int(not center)]+[0]*15 and
                samples[7::8] == schedule_ref["raw_capture"] and halt == schedule_ref["halt"],
                "wrong RX offsets")
        # Transport is two rising edges. The index selects the raw UART cell,
        # proving each commit for arbitrary held payloads at these phases.
        cells = [(4*(s-2) - phase)//(4*period) for s in samples]
        require(cells == [10*f+i+1 for f in (0, 1) for i in range(8)], "wrong UART input cell")
        points.append(dict(quarter=phase, commits=samples[7::8], halt=halt, dummy=writes[0][0]))
    return dict(data_offsets=offsets, phases=points)


def check():
    return dict(tx={str(p): check_tx(p) for p in (2, 434)},
                rx={tag+str(p): check_rx(p, tag == "center")
                    for p in (4, 434) for tag in ("center", "pin")})
