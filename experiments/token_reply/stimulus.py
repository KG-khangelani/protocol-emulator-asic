# SPDX-License-Identifier: Apache-2.0
"""Pack public loader transactions and a sequence of independently generated IN tokens."""
from __future__ import annotations

import hashlib

from experiments.resident_io.traces import Trace, check
from experiments.token_stream.peer import encode, field
from .certificate import IN
from .firmware import compile_endpoint

TARGET = 1343  # address 63, endpoint 10, two stuffed bits


def token(payload):
    return encode(field(payload), pid=IN)[0]


def image(payload, *, original=False):
    return compile_endpoint(payload & 127, payload >> 7, original=original).image


def selected():
    # Witness. The first attempt halts after the unaddressed zero token,
    # so the immediately following correctly addressed token gets no reply.
    yield image(TARGET, original=True), token(0), 200, 0, 2
    yield None, token(TARGET), 200, 0, 2
    yield image(TARGET), token(0), 200, 0, 0
    yield None, token(TARGET), 200, 0, 1
    symbols = token(TARGET)
    for i, v in enumerate(symbols):
        for other in range(4):
            if other != v:
                fault = symbols[:]
                fault[i] = other
                yield None, fault, 200, 0, 0
    for pid in ("10000111", "10110100", "10100110"):
        yield None, encode(field(TARGET), pid=pid)[0], 200, 0, 0
    for i in range(16):
        corrupt = list(field(TARGET))
        corrupt[i] = str(int(corrupt[i]) ^ 1)
        yield None, encode("".join(corrupt), pid=IN)[0], 200, 0, 0
    for i in encode(field(TARGET), pid=IN)[1]:
        yield None, symbols[:i] + symbols[i+1:], 200, 0, 0
    for payload in (0, 42 + 2*128, 2047, TARGET):
        yield image(payload), token(payload ^ 1), 200, 0, 0
        for period, phase in ((196, 0), (197, 5), (200, 2), (203, 5), (204, 0)):
            yield None, token(payload), period, phase, 1
    yield None, symbols, 192, 0, 0
    yield None, symbols, 210, 0, 0
    yield None, symbols, 200, 0, 1


def exhaustive(images):
    for payload, program in enumerate(images):
        yield program, token(payload ^ 1), 200, 0, 0
        for period, phases in ((196, (0, 2, 4)), (197, range(6)), (200, (0, 2, 4)),
                               (203, range(6)), (204, (0,))):
            for phase in phases:
                yield None, token(payload), period, phase, 1
    # Same installed program for all fields, including bad CRCs. No service.
    target = int(field(TARGET), 2)
    for value in range(65536):
        symbols = encode(f"{value:016b}", pid=IN)[0]
        for phase in (0, 2, 4):
            program = image(TARGET) if (value, phase) == (0, 0) else None
            yield program, symbols, 200, phase, int(target == value)


def pack(path, sequence):
    loads = packets = matches = halts = edges = run = longest = 0
    lo, hi = 1000, 0
    h = hashlib.sha256()
    with path.open("wb") as f:
        for program, symbols, num, offset, verdict in sequence:
            boot = b""
            if program:
                t = Trace()
                t.load("entry", program)
                boot = t.records.hex().encode("ascii")
                loads += 1
                run = 0
                edges += len(boot)//12 + 6
            payload = sum(s << (2*i) for i, s in enumerate(symbols))
            row = f"{len(boot)//12} {len(symbols)} {payload:020x} {num} {offset} {verdict}\n".encode("ascii")
            if boot:
                row += b"\n".join(boot[i:i+12] for i in range(0, len(boot), 12)) + b"\n"
            h.update(row)
            f.write(row)
            n = len(symbols)
            if verdict == 1:
                start = (15*num+offset)//6 + 133 + ((n-16)*100+1)//3
                response = start - ((n-1)*num+offset)//6
                lo, hi = min(lo, response), max(hi, response)
                edges += start + 633
                matches += 1
            else:
                edges += (n*num+offset)//6
                halts += int(verdict == 2)
            edges += 260
            run += 1
            packets += 1
            longest = max(longest, run)
    check(loads and packets and matches, "empty or unchecked sequence")
    return dict(loads=loads, packets=packets, replies=matches, halted_controls=halts, edges=edges,
                min_ticks=lo, max_ticks=hi, longest_stream=longest, stimulus_sha256=h.hexdigest())


def marker(r):
    names = ("loads", "packets", "replies", "halted_controls", "edges", "min_ticks", "max_ticks")
    return "CHECKED " + " ".join(str(r[k]) for k in names)
