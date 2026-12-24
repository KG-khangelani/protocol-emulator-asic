# SPDX-License-Identifier: Apache-2.0
"""Independent counts and timed paths from numeric command values and raw words."""
from __future__ import annotations

from functools import cache
from hashlib import sha256

from experiments.byte_reply import bounds, paths
from experiments.resident_io.traces import check
from tools.assembler import json_bytes

FIXED = 4 + 2*(1+40) + 5
HARNESS = 4 + 2*6 + 5


def components(pairs):
    """Return (vertices, edges) for each component, counting antiparallel pairs twice."""
    incident = {}
    for edge in pairs:
        for endpoint in edge:
            incident.setdefault(endpoint, set()).add(edge)
    result = []
    while incident:
        pending = {min(incident)}
        seen, edges = set(), set()
        while pending:
            v = pending.pop()
            seen.add(v)
            for edge in incident.pop(v):
                edges.add(edge)
                pending.update(set(edge) - seen)
        result.append((len(seen), len(edges)))
    return sorted(result)


def price(table):
    """Select representatives directly by indexing the complete 256-bit vector."""
    groups = bounds.residuals(table)
    tests, delays, trees = [], [], []
    for d in range(8):
        child = groups[d+1]
        pairs = {(child[i], child[i+(1 << d)]) for i in range(1 << d)}
        graph = components({p for p in pairs if p[0] != p[1]})
        tests.append(sum(e for v, e in graph))
        delays.append(sum(max(e, v) for v, e in graph))
        trees.append(sum(e == v-1 for v, e in graph))
    decisions = sum(tests) + sum(delays)
    return dict(tests=tests, delays=delays, trees=trees, decisions=decisions,
                complete=decisions+FIXED, timed=90+sum(len(set(g)) for g in groups[:-1]))


@cache
def maximum(vertices, edges):
    """Relax inter-layer consistency and allow any list of connected components.

    A connected component has v>=2 and v-1<=e<=v(v-1). It costs e
    test words and max(e,v) delay words. Leave unused capacity free.
    """
    best = 0
    for v in range(2, min(vertices, edges+1)+1):
        for e in range(v-1, min(edges, v*(v-1))+1):
            best = max(best, e+max(v, e)+maximum(vertices-v, edges-e))
    return best


def ceiling():
    layers = []
    for d in range(8):
        # At most two endpoints per prefix and one vertex per function
        # of the remaining 7-d bits. Each unequal ordered pair occurs once.
        vertices = min(2 << d, 1 << (128 >> d))
        edges = min(1 << d, vertices*(vertices-1))
        layers.append(maximum(vertices, edges))
    return dict(by_depth=layers, decisions=sum(layers), fixed=FIXED,
                total=sum(layers)+FIXED, limit=255, excess=sum(layers)+FIXED-255)


def terminals(rom, period, markers):
    """Recognize the two probe pairs and the exact armless or resident continuation."""
    if not markers:
        return paths.handlers(rom, period)
    a, b = (rom.index(0x00701010), rom.index(0x00702020))
    bad = b+4
    for truth, pc in enumerate((a, b)):
        flag = 16 << truth
        check(tuple(rom[pc-2:pc+4]) == (0xfd000000 | bad << 16, 0xd5000000 | bad << 16,
              0x00700000 | flag << 8 | flag, 0x00700000, 0xf9000000, 0x80000000), "bad marker")
    check(b-a == 6 and tuple(rom[bad:bad+5]) == (
        0x00704040, 0x00700000, 0xfd00ffff | (bad+2) << 16, 0xf9000000, 0x80000000),
        "bad framing path")
    return dict(ready=[a, b], bad=bad)


def decode(rom, table, period, *, markers=False):
    """Execute all decision routes with CS high and any serial signal off-center.

    A pin-2 wait is a static timeout taking field+1 clocks. Every pin-7
    operation must take just one clock and occur at a data center. The
    raw stop and CS instructions are checked by terminals(). No symbol
    names, assembler fields, branch graph or polarity choices are used.
    """
    check(0 < len(rom) <= 255 and tuple(rom[:3]) == (
        0xf900ffff, 0x40000000 | (period//2-2), 0xf9000000), "wrong entry or size")
    end = terminals(rom, period, markers)
    a, b = end["ready"]
    fixed = set(range(4)) | set(range(a-2, end["bad"]+5))
    check(len(fixed) == (HARNESS if markers else FIXED) and b-a == (6 if markers else 41),
          "misplaced terminals")
    rates = price(table)
    groups = bounds.residuals(table)
    tests, delays = [[set() for _ in range(8)] for _ in range(2)]
    routes = []
    for x, answer in enumerate(table):
        pc, tick, depth = 3, period//2+1, -1
        route, sampled = [], []
        for _ in range(9):
            check(0 <= pc < len(rom) and rom[pc] >> 24 == 0xd1, "missing timed CS jump")
            if depth >= 0:
                delays[depth].add(pc)
            w = rom[pc]
            route.append((pc, tick))
            pc, tick = w >> 16 & 255, tick+1+(w & 65535)
            check(0 <= pc < len(rom), "illegal jump")
            cell, age = divmod(tick, period)
            check(age == period//2 and depth < cell-1 <= 8, "off-center decision")
            depth = cell-1
            route.append((pc, tick))
            if depth == 8:
                break
            w = rom[pc]
            check(w >> 24 in (0xf9, 0xfd) and not w & 65535, "serial probe reads extra ticks")
            tests[depth].add(pc)
            sampled.append(depth)
            pc = pc+1 if x >> depth & 1 == w >> 26 & 1 else w >> 16 & 255
            tick += 1
        prefix = [x % (1 << d) for d in range(8)]
        sensitive = [d for d, p in enumerate(prefix) if groups[d+1][p] != groups[d+1][p+(1 << d)]]
        check(sampled == sensitive and depth == 8 and pc == end["ready"][answer]-2,
              ("wrong decision", x))
        routes.append(route)
    roles = tests+delays
    check(list(map(len, tests)) == rates["tests"] and list(map(len, delays)) == rates["delays"]
          and sum(map(len, roles))+len(fixed) == len(rom)
          and fixed.union(*roles) == set(range(len(rom))), "unpriced, missing or reused word")
    return dict(words=len(rom), period=period, terminal_pcs=end["ready"], commands=len(routes),
                stop_center=9*period+period//2, public_marker=9*period+period//2+4,
                highest_pc_through_stop=max(q for route in routes for q, _ in route),
                first_254=next((x for x, row in enumerate(routes) if any(q == 254 for q, _ in row)), None),
                paths_sha256=sha256(json_bytes(routes)).hexdigest())
