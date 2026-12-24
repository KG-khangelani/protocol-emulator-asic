# SPDX-License-Identifier: Apache-2.0
"""Independent raw-row check for the compact image under the B1 specification.

Normalize each successful release to an immediate raw rise. The wait pair
absorbs any extra low clocks. The only exits are the common high destination
and a checked unconditional timeout cleanup. On a hit the normalized clock
can be shifted forward by the excess observation delay. All later SCL tests
see the same levels because the target must leave a risen clock alone.

Represent each SEND by the exact live slot and bit. No transition can inspect
those transmitted bits. SDA branches are permitted only at target ACK samples.
The receive byte does affect the path through scratch, so enumerate all 256
bytes, including restoration of the high bit after a successful comparison.
Correct instruction fetch, continuous execution and G2 ownership, setup,
edge order and two-register transport are premises of this schedule check.
"""
from collections import Counter
from dataclasses import dataclass, field

from experiments.resident_io.traces import check
from experiments.timed_rows import assembler
from tools import i2c_oracle as bus
from . import cases


def expected(reject):
    """Independent nominal event schedule. A bit is identified by its clock."""
    events = [(0, "port", 0), (235, "sda", 1), (435, "scl", 0)]
    t = 435

    def pulse(action=None, at=0, *, ack=0):
        nonlocal t
        if action and at < 250:
            events.append((t+at, *action))
        events.append((t+250, "scl", 1))
        if action and at >= 250:
            events.append((t+at, *action))
        t += 501
        events.append((t, "ack", ack) if ack else (t, "scl", 0))

    for phase, offsets in enumerate(((1, 2, 5, 6, 7, 8, 9, 10),
                                     (1, 12, 13, 14, 15, 16, 17, 18),
                                     (1, 20, 21, 22, 23, 24, 25, 26)), 1):
        if phase == 3:
            events.extend([(t+252, "scl", 1), (t+499, "sda", 1), (t+699, "scl", 0)])
            t += 699
        for index, at in enumerate(offsets):
            action = ("sda", 0) if (phase, index) == (3, 7) else ("send", int(phase == 2), 7-index)
            pulse(action, at)
        pulse(("sda", 0) if phase < 3 else None, (11, 19, 0)[phase-1], ack=phase)
        if phase == reject:
            break
    if not reject:
        for lane in range(7, -1, -1):
            pulse(("take", lane, int(lane == 0)), 500)
        pulse()  # released final NACK
    stop = t+(503 if reject else 463)
    return events+[(t+(1 if reject else 3), "sda", 1), (t+254, "scl", 1), (stop, "sda", 0),
                   (stop+235, "port", 8 if reject else 4), (stop+236, "halt")]


def timing():
    """Extremes over successful raw delays and arbitrary independent releases.

    Stretching the current low by d ticks delays every later controller edge
    by observation_edge(d) minus observation_edge(0). Thus the change in high
    width is that shift minus d. For successive rises the next stretch adds
    to this quantity, so zero next stretch gives the minimum separation.
    """
    core = bus.CORE
    added = bus.DEADLINE - bus.observation_edge(0)
    last = added+core-1
    check(bus.observation_edge(last) == bus.DEADLINE < bus.observation_edge(last+1), "deadline")
    slip = min(bus.observation_edge(d)-bus.observation_edge(0)-d for d in range(last+1))
    complete, expiry, widths, restarts, stops = {}, {}, set(), set(), set()
    for reject, label in enumerate(("ok", "address", "data", "read_address")):
        events = expected(reject)
        falls = [e[0] for e in events if e[1] == "ack" or e[1:] == ("scl", 0)]
        rises = [e[0] for e in events if e[1:] == ("scl", 1)]
        for i, (fall, rise) in enumerate(zip(falls, rises, strict=True)):
            if i == len(rises)-1:
                stops.add(core*(events[-3][0]-rise)+slip)
            elif i == 18:
                start = next(t for t, op, *_ in events if t > rise and op == "sda")
                restarts.add(core*(start-rise)+slip)
            else:
                widths.add((rise-fall, falls[i+1]-rise))
        complete[label] = events[-1][0]+len(rises)*(added//core)
        expiry[label] = max(r+i*(added//core)+bus.DEADLINE//core+2 for i, r in enumerate(rises))
        bound = 100000+len(rises)*bus.DEADLINE+bus.CLEANUP
        check(max(complete[label], expiry[label])*core+800 <= bound, "whole trace bound")
    check(widths == {(250, 251)} and restarts == {985} and stops == {833, 993}, "edge widths")
    low, high = next(iter(widths))
    check(low*core >= bus.LOW and high*core+slip >= bus.HIGH and (low+high)*core+slip >= bus.PERIOD
          and min(restarts) >= bus.START_SETUP and min(stops) >= bus.STOP_SETUP, "short timing")
    return dict(min_low_ticks=low*core, min_high_ticks=high*core+slip,
                min_sampling_interval_ticks=(low+high)*core+slip, min_restart_setup_ticks=min(restarts),
                min_stop_setup_ticks=min(stops), latest_completion_clocks=complete,
                latest_expiry_halt_clocks=expiry)


@dataclass
class Audit:
    words: list
    seen: set = field(default_factory=set)
    pairs: set = field(default_factory=set)
    hits: dict = field(default_factory=dict)
    prefixes: Counter = field(default_factory=Counter)

    def wait(self, pc):
        """One interval [1, 49920] then [49921, 50000], with a hit winning ties."""
        first, second = self.words[pc:pc+2]
        high, timeout = first >> 24, second >> 16 & 255
        check(first & 65535 == 0x0e00+389 and second & 65535 == 0x0c00+79 and
              first >> 16 & 255 == pc+1 and second >> 24 == high, "wrong timer or hit destination")
        halt = self.words[timeout] >> 24
        check(self.words[timeout] & 0xffffff == 0x1c1f0c and self.words[halt] & 65535 == 0x1e00,
              "timeout must immediately release and halt")
        self.seen.update((pc+1, timeout, halt))
        self.pairs.add(pc)
        return high

    def path(self, reject, response):
        target = expected(reject)
        ack = {e[0]: e[2] for e in target if e[1] == "ack"}
        take = {e[0]: e[2] for e in target if e[1] == "take"}
        events, hits = [], []
        t, pc, scratch = -1, 0, 0
        scl, changed = 1, -10
        writing = 0
        pending = False

        for _ in range(2500):
            self.seen.add(pc)
            w = self.words[pc]
            code, yes, no = w & 65535, w >> 24, w >> 16 & 255
            if events and events[-1] == (t, "scl", 1):
                check(code & 0x1800 == 0x0800, "unguarded SCL release")
            if code & 0x1800 == 0x0800:
                check(events[-1] == (t, "scl", 1) and not pending, "wait without fresh release")
                self.prefixes[writing] += 1
                pc = self.wait(pc)
                pending = self.words[pc] & 0xff00 == 0x1c00
                if pending:
                    start = scratch
                t += 3
                continue
            t += 1
            if code == 0x1e00:
                events.append((t, "halt"))
                check(events == target and not pending, ("wrong schedule", reject, response))
                return hits
            if code & 0xff00 == 0x1c00:
                if scratch == code & 255:
                    check(pending, "comparison hit in setup")
                    check(self.hits.setdefault(pc, start) == start, "ambiguous dispatch")
                    hits.append(start)
                    pending = False
                    pc, scratch = yes, 0
                else:
                    pc, scratch = no, (scratch+1) % 256
                continue
            if code & 0xff00 == 0x1f00:
                check(no == 28, "wrong PORT drive")
                events.append((t, "port", code & 255))
                pc = yes
                continue
            if code < 512:
                t += code
            # A raw fall at F becomes visible at F+3. This includes a PIN
            # pulling low again before the change has traversed both flops.
            sampled = scl if t-changed >= 3 else 1-scl
            if code == 0x3901:
                check(t in ack and scl and sampled, "SDA tested outside an ACK fall")
                events.append((t, "ack", ack[t]))
                scl, changed = 0, t
                pc = yes if reject == ack[t] else no
                continue
            if code in (0x1900, 0x1901):
                value = 1-(code & 1)
                if value != scl:
                    scl, changed = value, t
                    events.append((t, "scl", value))
            elif code in (0x1920, 0x1921):
                events.append((t, "sda", code & 1))
            elif code & 0xffe1 == 0x1a21:
                events.append((t, "send", code >> 1 & 1, code >> 2 & 7))
            elif code & 0xffe1 == 0x1b20:
                check(t in take and scl and sampled, "TAKE outside stable high")
                lane, commit = code >> 2 & 7, code >> 1 & 1
                bit = response >> take[t] & 1
                scratch = (scratch & ~(1 << lane)) | (bit << lane)
                events.append((t, "take", lane, commit))
                if commit:
                    check(not writing and scratch == response, "wrong receive commit")
                    writing = 1
            elif code & 0xff00 == 0x1d00:
                scratch = code & 255
            elif code >= 512:
                raise ValueError(f"unexpected raw row {pc} = {w:08x}")
            # All surviving encodings use selector zero (SCL).
            pc = yes if sampled else no
        raise ValueError("unterminated path")


def certify(image=None):
    binary = assembler.binary(cases.image() if image is None else image)
    words = [int.from_bytes(binary[i:i+4], "little") for i in range(0, len(binary), 4)]
    check(len(words) == 128, "wrong capacity")
    audit = Audit(words)
    paths = Counter()
    for rx in range(256):
        paths[tuple(audit.path(0, rx))] += 1
    for reject in (1, 2, 3):
        audit.path(reject, 0)
    check(audit.seen == set(range(128)) and len(audit.pairs) == 7 and
          len(audit.hits) == len(set(audit.hits.values())) == 34 and
          sorted(paths.values()) == [128, 128], "missing comparison, row or receive path")
    check(audit.prefixes == {0: 256*36+10+19+29, 1: 256*2}, "missing timeout path")
    return dict(verified_rows=len(audit.seen), wait_pairs=sorted(audit.pairs),
                entry_scratch={str(k): v for k, v in sorted(audit.hits.items())},
                positive_paths=[dict(rx_bytes=n, dispatch=list(seq)) for seq, n in sorted(paths.items())],
                nack_paths=3, precommit_timeouts=audit.prefixes[0], postcommit_timeouts=audit.prefixes[1],
                timing=timing(),
                symbolic_live_combinations=112*256*256, nominal_halt=expected(0)[-1][0],
                nack_halts=[expected(k)[-1][0] for k in (1, 2, 3)])
