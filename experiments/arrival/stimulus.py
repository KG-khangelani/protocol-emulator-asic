# SPDX-License-Identifier: Apache-2.0
"""Write compact pin stimulus and validate actual terminal readbacks."""
from __future__ import annotations

from typing import NamedTuple

from experiments.protocol_pack.run import digest
from experiments.resident_io.traces import Trace, check
from . import exact, firmware
from .decode import layout


class Lane(NamedTuple):
    program: str
    onset: int
    width: int
    feedback: bool
    mask: int
    halt: int
    pc: int
    count: int


class Trial(NamedTuple):
    name: str
    lanes: tuple[Lane, ...]
    idle: int = 6

    @property
    def last(self):
        # Keep the full PC selector inactive until every expected HALT
        # and the end of every pulse, plus a further 17 idle clocks.
        return max(max(d.onset+d.width, d.halt) for d in self.lanes)+17


def programs(mode):
    if mode == "exact":
        return exact.programs()
    check(mode == "window", "unknown capture mode")
    return dict(baseline=firmware.baseline(), straight=firmware.straight(),
                short=firmware.ladder(3, 5, 6), second=firmware.second())


def predict(tables, name, onset, width):
    table = tables[name]
    sample = table.sample(onset)
    # An absent pulse or a pulse wholly within a gap behaves like silence.
    seen = onset if sample is not None and sample < onset+width else None
    code, halt = table.lookup(seen), table.halt(seen)
    if code is None:
        return Lane(name, onset, width, True, table.mask, -1, -1, -1)
    return Lane(name, onset, width, True, table.mask, halt, *code)


def window_cases(tables):
    def case(label, name, onset, width=1, idle=6):
        return Trial(label, (predict(tables, name, onset, width),), idle)

    short = [
        case("first", "baseline", 0, idle=65545),
        case("deadline", "baseline", 65535),
        case("no-pulse", "baseline", 0, 0),
        case("late", "baseline", 65536),
        case("straddle", "straight", 65535, 2),
        case("adjacent", "straight", 65536),
        case("early-stop", "second", 0),
        case("last-first", "second", 14732),
        case("first-next", "second", 14733),
        case("all-carries", "short", 1205),
        case("all-ones", "short", 0, 0),
        case("blind", "short", 599, 8),
        case("held", "short", 599, 9),
        case("readback", "short", 36, 9),
        # Forcing the undriven sense bus low repeats the first increment.
        # At 36 the resulting wrong count happens to be a legal terminal code.
        Trial("disconnected", (Lane("short", 36, 9, False, 252, 39, 23, 1),)),
    ]
    gap = next(b.lo for b in tables["second"].bins if b.first-b.lo == 8)
    check(gap == 12_499_994 and tables["second"].period == exact.HORIZON, "long schedule drift")
    long = [case("final", "second", exact.HORIZON-1, 9),
            case("absent", "second", 0, 0),
            case("actual-carry", "second", gap, 9),
            case("actual-miss", "second", gap, 8),
            case("straight-final", "straight", 4_128_767)]
    return dict(short=short, long=long)


def exact_cases(tables):
    def case(label, onset, *, skew=0, hold=8):
        banks = []
        for names, length in ((exact.THREE, hold), (exact.FIVE, 1)):
            for n in names:
                banks.append(predict(tables, n, onset+skew*(n == "phase63"), length))
        return Trial(label, tuple(banks))

    return dict(short=[case("zero", 0), case("skew", 17, skew=1), case("alias", 63),
                       case("before-wrap", 56438), case("wrap", 56439), case("miss", 56439, hold=7)],
                long=[case("final", exact.HORIZON-1)])


def interpret(trial, readings, tables):
    """Decode only from the full PC and output samples returned by the simulator."""
    check(len(readings) == len(trial.lanes), "missing public read")
    captures = []
    for (pc, gpio, mask), lane in zip(readings, trial.lanes):
        check(mask == lane.mask and pc == lane.pc and not gpio & ~mask, "incorrect PC or direction")
        if pc == -1:
            check(lane.halt < 0, "unexpected timeout")
            captures.append(None)
            continue
        check(gpio == lane.count << 2, "incorrect count")
        table = tables[lane.program]
        interval = table.pins(pc, gpio, mask)
        if len(readings) == 1:
            if interval is None:
                return dict(overflow=True)
            valid = interval.lo <= lane.onset <= interval.hi
            check(valid == lane.feedback and lane.width, "wrong interval or undetected disconnected bus")
            return dict(inclusive=[interval.lo, interval.hi], contains_onset=valid)
        check(interval is not None, "out of range")
        captures.append(exact.code(pc, gpio))
    three = dict(zip(exact.THREE, captures[:3]))
    five = dict(zip(exact.FIVE, captures[3:]))
    measured = dict(three=None if None in three.values() else exact.decode_three(three),
                    five=exact.decode_five(five))
    if trial.name == "skew":
        check(measured == dict(three=18, five=12_272_607), "lost silent error")
    else:
        t = trial.lanes[1].onset
        check(measured == dict(three=None if trial.name == "miss" else t, five=t), "wrong tick")
    return measured


def boot_rows(images):
    loads = {}
    for key, p in images.items():
        t = Trace()
        t.load("start", p.image)
        rows = [t.records[i:i+6].hex() for i in range(0, len(t.records), 6)]
        check(rows[0] == "000000000000" and len(rows) == p.summary()["load_edges"], "bad reset")
        loads[key] = rows
    return loads


def pack(path, trials, tables, loads, decode=interpret):
    """Pad reset at the front, so all public loaders finish on a common edge."""
    texts, cases, edges = [], {}, 0
    n = len(trials[0].lanes)
    for trial in trials:
        check(len(trial.lanes) == n and trial.name not in cases, "wrong bank or duplicate")
        size = max(len(loads[d.program]) for d in trial.lanes)
        texts.append(f"{size} {trial.idle} {trial.last}")
        padded = []
        for d in trial.lanes:
            texts.append(" ".join(str(int(i)) for i in d[1:]))
            steps = loads[d.program]
            padded.append([steps[0]]*(size-len(steps)) + steps)
        for words in zip(*padded):
            texts.extend(words)
        edges += size + trial.idle + trial.last + 10
        expected = [(d.pc, d.count << 2 if d.pc >= 0 else 0, d.mask) for d in trial.lanes]
        cases[trial.name] = dict(lanes=[d._asdict() for d in trial.lanes], last=trial.last,
                                 idle=trial.idle, aligned_load_edges=size,
                                 expected=decode(trial, expected, tables))
    path.write_bytes(("\n".join(texts)+"\n").encode("ascii"))
    return dict(cases=cases, clocks=edges, lanes=n, input_sha256=digest(path))


def model_lane(image, lane, idle, last):
    t = Trace()
    t.load("program", image)
    gpio = 0
    for tick in range(-idle-1, last+9):
        pins = (tick == -1) | (2*(lane.onset <= tick < lane.onset+lane.width))
        if lane.feedback:
            pins |= gpio
        read = tick > last and lane.halt >= 0
        row = t.edge(pins, ui=0x66 if read else 0)
        gpio = row.value & row.oe
        check(gpio == row.value and not row.oe & 3 and (tick < -1 or row.oe == lane.mask), "drive")
        if read:
            check(row.status == lane.pc and gpio == lane.count << 2, "unstable capture")
        elif lane.halt >= 0 and tick >= lane.halt:
            check(row.status == (0xa0 | lane.pc & 31) and gpio == lane.count << 2, "bad terminal")
        else:
            check(row.status >> 5 in (1, 3), ("early halt or fault", lane, tick))
    return (row.status if lane.halt >= 0 else -1, gpio, row.oe)


def prepare(out, mode, images):
    tables = {k: layout(p) for k, p in images.items()}
    trials = (exact_cases if mode == "exact" else window_cases)(tables)
    loads = boot_rows(images)
    data = {name: pack(out / (name+".txt"), group, tables, loads) for name, group in trials.items()}
    # Execute every clock of each short case in the public Python model.
    # The unaccelerated long cases are reserved for the compiled RTL.
    for trial in trials["short"]:
        reads = [model_lane(images[l.program].image, l, trial.idle, trial.last) for l in trial.lanes]
        decoded = interpret(trial, reads, tables)
        check(decoded == data["short"]["cases"][trial.name]["expected"], "readback mismatch")
    return data, trials, tables
