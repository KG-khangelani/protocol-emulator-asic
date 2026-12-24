# SPDX-License-Identifier: Apache-2.0
"""Frame, length and fault controls for the three-configured-chip test."""
from collections import Counter
from fractions import Fraction as Q
import hashlib
from pathlib import Path

from tools.assembler import json_bytes
from experiments.resident_io.traces import Trace, check
from .peer import VECTORS, checksum, encode, field, grid

SLOW = Q(203, 6)
FAST = Q(197, 6)


def cases(before):
    if before:
        yield "slow-before", encode(field(0))[0], SLOW, 0, None, False
        return
    for payload in (0, 1, 7, 0x53a, 1036, 2047):
        data = field(payload)
        cells, _ = encode(data)
        for period in (FAST, Q(100, 3), SLOW):
            for phase in (0, Q(5, 6)):
                yield f"valid-{payload}-{period}-{phase}", cells, period, phase, data, True
    data = field(2047)
    for i in range(16):
        bad = data[:i] + str(1-int(data[i])) + data[i+1:]
        yield f"flip-{i}", encode(bad)[0], Q(100, 3), 0, bad, False
    for count in (9, 10, 12, 13):
        short = "0"*count
        framed = short + checksum(short)
        yield f"wrong-length-{len(framed)}", encode(framed)[0], Q(100, 3), 0, framed, False
    raw, stuffed = encode(data)
    for i, position in enumerate(stuffed):
        signal = raw[:]
        signal[position] = signal[position-1]
        yield f"bad-stuff-{i}", signal, Q(100, 3), 0, None, False
    eof, inserted = encode(field(1036))
    check(inserted[-1] == len(eof)-4, "no final stuffed bit in control")
    yield "omit-last-stuff", eof[:-4] + eof[-3:], Q(100, 3), 0, None, False
    for name, location, replacement in (("sync", 2, 2), ("pid", 10, 2),
                                         ("se1", 17, 3), ("se0", 18, 0),
                                         ("one-se0", -2, 2), ("bad-j", -1, 1)):
        signal = raw[:]
        signal[location] = replacement
        yield name, signal, Q(100, 3), 0, None, False
    yield "idle", [2]*36, Q(100, 3), 0, None, False
    yield "too-fast", eof, Q(196, 6), 0, None, False
    yield "too-slow", encode(field(0))[0], Q(210, 6), 0, None, False


def pipeline(folder: Path, programs: dict, *, before=False):
    folder.mkdir()
    traces = {k: Trace() for k in programs}
    for name, t in traces.items():
        t.load(name, programs[name].image)
        t.write(folder / f"{name}.hex")

    raw, records = bytearray(), {}
    for name, cells, period, phase, expected, accept in cases(before):
        line, crc, join = traces["line"], traces["crc"], traces["join"]
        start = len(raw)//11
        for control in (0, 2, 2):
            raw.extend((control, 0))
            for label, t in traces.items():
                row = t.edge(2 if control == 2 and label == "line" else 0,
                             ui=0xe1 if control == 0 else 0, enable=control == 0)
                check(row.oe == 0, "cold handoff contention")
                raw.extend(row)
        seen, marks, pulses = "", [], []
        left = middle = 0
        for tick, symbol in enumerate(grid(cells, period=period, phase=phase)):
            # Each consumer gets the producer's previous registered outputs.
            l = line.edge(symbol)
            m = crc.edge((left >> 4) & 3)
            j = join.edge(((left >> 4) & 5) | ((middle >> 3) & 2))
            left, middle = l.value & l.oe, m.value & m.oe
            check((l.oe, m.oe, j.oe) == (240, 48, 48) and
                  all((r.status & 32) and (r.status >> 6) != 3 for r in (l, m, j)), name)
            if l.value & 16:
                seen += str((l.value >> 5) & 1)
                pulses.append(tick)
            if m.value:
                marks.append((tick, m.value))
            if j.value:
                check(j.value == (16 if accept else 32), (name, tick, "wrong or early marker", j))
                if accept:
                    check(l.value == 64 and len(marks) == 1 and marks[0][1] == 16, "ungated success")
            raw.extend((1, symbol, *l, *m, *j))
        check(j.halted and j.value == (16 if accept else 32) and not m.halted, (name, j, m))
        if expected is not None:
            check(l.halted and l.value == 64 and seen == expected, (name, seen, expected, l))
            check(all(b-a in (33, 66) for a, b in zip(pulses, pulses[1:])), "wrong bit spacing")
            marker = 16 if checksum(expected[:-5]) == expected[-5:] else 32
            check(len(marks) == 1 and marks[0][1] == marker, ("residue", name, marks))
        records[name] = dict(start=start, bits=seen, line=l.value, crc=marks, result=j.value)
    (folder / "cases.json").write_bytes(json_bytes(records))
    with (folder / "wire.hex").open("wb") as f:
        for i in range(0, len(raw), 11):
            f.write(raw[i:i+11].hex().encode("ascii") + b"\n")
    return dict(cases=len(records), accepts=sum(v["result"] == 16 for v in records.values()),
                wire_edges=len(raw)//11, digest=hashlib.sha256(raw).hexdigest(),
                controls={k: v for k, v in records.items() if k in (
                    "slow-before", "valid-0-203/6-0", "wrong-length-15", "bad-stuff-1",
                    "too-fast", "too-slow", "omit-last-stuff", "flip-7")})


def sweep(path):
    """Emit each 16-bit field once, preserving the invalid fields for falsification."""
    for message, reference in VECTORS:
        check(checksum(message) == reference, ("USB-IF example", message))
    counts = Counter()
    final, valid = 0, 0
    h = hashlib.sha256()
    with path.open("wb") as f:
        for i in range(65536):
            bits = f"{i:016b}"
            good = int(checksum(bits[:11]) == bits[11:])
            cells, positions = encode(bits)
            if good:
                counts[len(positions)] += 1
                final += int(len(cells)-4 in positions)
                valid += 1
            raw = sum(symbol << (2*n) for n, symbol in enumerate(cells))
            row = f"{len(cells)} {raw:020x} {i:04x} {good}\n".encode("ascii")
            h.update(row)
            f.write(row)
    check(valid == 2048 and final > 0, "invalid token population")
    return dict(fields=65536, valid=valid, final_stuffed=final, examples=len(VECTORS),
                valid_stuffed={str(k): v for k, v in counts.items()}, inputs_sha256=h.hexdigest())
