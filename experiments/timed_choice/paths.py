# SPDX-License-Identifier: Apache-2.0
"""G49. Verify the projections, clock positions, destinations and exact relocated service words."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256

from experiments.byte_reply import paths as aligned
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from . import firmware


def widths(bits):
    """Number of distinct prefix residuals is bounded by prefixes and remaining Boolean functions."""
    check(type(bits) is int and bits in (8, 9, 10), "width domain")
    return [min(1 << d, 1 << (1 << (bits-d))) for d in range(bits)]


def residuals(table):
    """Project on every possible prefix using direct integer indexing, including ignored inputs."""
    return [[sum(table[prefix+(suffix << d)] << suffix for suffix in range(len(table) >> d))
             for prefix in range(1 << d)] for d in range(len(table).bit_length()-1)]


def bounds():
    records = {}
    for bits in (8, 9, 10):
        table = firmware.pressure(bits)
        hits = [len(set(nodes)) for nodes in residuals(table)]
        check(hits == widths(bits), "missing width witness")
        records[str(bits)] = dict(maximum=hits, decisions=sum(hits), words=sum(hits)+90,
                                  table_sha256=sha256(bytes(table)).hexdigest())
    check([v["words"] for v in records.values()] == [173, 237, 365], "changed grammar cost")
    return records


def handlers(rom, period):
    ready = [pc for pc, w in enumerate(rom) if w == 0x00781010]
    check(len(ready) == 2 and ready[1]-ready[0] == 41 and ready[1]+44 == len(rom), "handler layout")
    bad = len(rom)-5
    adapted = list(rom)
    for pc in ready:
        w = rom[pc-2]
        check(w >> 24 == 0xff and (w >> 16 & 255, w >> 8 & 255, 2*((w & 255)+1))
              == (bad, pc-1, period), "invalid timed stop probe")
        # G48 validates both service blocks and all framing words. Give it
        # the equivalent instantaneous stop checks after inspecting A3 above.
        adapted[pc-2] = 0xfd000000 | (bad << 16)
    return aligned.handlers(tuple(adapted), period)


def walk(rom, value, bits, period, ready, truth):
    """Start one edge after the confirmed start center. Include the stop serial branch."""
    t, pc = period//2+1, 3
    route = []
    for d in range(bits+1):
        check(3 <= pc < len(rom), "data PC out of bounds")
        word = rom[pc]
        check(word >> 24 == 0xff, "wrong pin, polarity or decision opcode")
        after = t+2*((word & 255)+1)
        check(after-1 == (d+1)*period+period//2, "off-center observation")
        route.append((pc, t, after))
        bit = (value >> d) & 1
        if d == bits:
            check(pc == ready[truth]-2 and word >> 8 & 255 == ready[truth]-1 and
                  word >> 16 & 255 == len(rom)-5, "wrong reply or bad stop path")
        pc, t = (word >> (8 if bit else 16)) & 255, after
    return route


def evaluate(program):
    rom, p = aligned.words(program), program.period
    check(len(rom) <= 255 and rom[:3] == (0xf900ffff, 0x40000000 | (p//2-2), 0xf9000000),
          "changed entry words")
    info = handlers(rom, p)
    paths = [walk(rom, v, program.bits, p, info["ready"], t) for v, t in enumerate(program.table)]
    states = residuals(program.table)
    owners = {}
    for v, visits in enumerate(paths):
        for d, (pc, _, _) in enumerate(visits[:-1]):
            state = (d, states[d][v % (1 << d)])
            check(owners.setdefault(pc, state) == state, "inequivalent residuals shared")
    check(set(owners) == set(range(3, info["ready"][0]-2)) and len(set(owners.values())) == len(owners),
          "redundant or missing decision")
    check(len(owners)+90 == len(rom) and len(owners) <= sum(widths(program.bits)), "capacity calculation")
    center = p*(program.bits+1)+p//2
    return dict(**info, bits=program.bits, period=p, words=len(rom), stop_center=center, ready_step=center+2,
                valid=len(paths), rejected=len(paths), halves=[Counter(program.table)[v] for v in (0, 1)],
                widths=[len(set(row)) for row in states], paths_sha256=sha256(json_bytes(paths)).hexdigest(),
                rom_sha256=sha256(b"".join(w.to_bytes(4, "little") for w in rom)).hexdigest())


def predict(program):
    """G48 raw disturbance experiment. Only the eight center samples contribute."""
    check(program.bits == 8 and program.period == 16, "timing sweep requires the P16 byte fixture")
    tx = program.image["payloads"]
    raw = bytearray()
    for v in range(256):
        for j in range(128):
            actual = v ^ (1 << (j//16)) if j%16 == 8 else v
            raw.extend((v, j, 0, 156, tx["TX0" if program.table[actual] else "TX1"]))
    return bytes(raw)
