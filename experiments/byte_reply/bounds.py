# SPDX-License-Identifier: Apache-2.0
"""Independent costs and raw command paths for the two G48 layout grammars."""
from __future__ import annotations

from itertools import combinations

from . import firmware

PERIODS = (8, 16, 434, 18724)
ARMS = 2 * 40
FIXED = 4 + ARMS + 2 + 5  # entry, retry arms, stop probes, framing error


def require(condition, message):
    if not condition:
        raise ValueError(message)


def residuals(table):
    """Pack the remaining truth table directly from byte indices, bit zero first."""
    require(len(table) == 256 and all(type(x) is int and x in (0, 1) for x in table),
            "invalid byte function")
    return [[sum(table[lo + (hi << d)] << hi for hi in range(256 >> d))
             for lo in range(1 << d)] for d in range(9)]


def cover_size(edges):
    """Minimum number of endpoints hitting every pair. At most four vertices here."""
    vertices = sorted(set().union(*edges))
    for n in range(len(vertices) + 1):
        for picked in combinations(vertices, n):
            if all(set(picked).intersection(edge) for edge in edges):
                return n
    raise ValueError("uncovered pair")


def costs(table):
    layers = residuals(table)
    forks = []
    for d in range(8):
        nxt = layers[d+1]
        forks.append({(nxt[i], nxt[i + (1 << d)]) for i in range(1 << d)})
    # Ordered child pairs identify the function uniquely at a fixed depth.
    active = [{key for i, key in enumerate(layers[d])
               if layers[d+1][i] != layers[d+1][i + (1 << d)]} for d in range(8)]
    active.append(set())  # Outcomes have no next test.
    edges, covers, delays = [], [], []
    for d, pairs in enumerate(forks):
        outgoing = [(a, b) for a, b in pairs if a != b]
        destinations = {v for pair in outgoing for v in pair if v in active[d+1]}
        delays.append(max(len(outgoing), len(destinations)))
        if d >= 5:
            forced = {frozenset(pair) for pair in outgoing if active[d+1].isdisjoint(pair)}
            edges.append(len(forced))
            covers.append(cover_size(forced))
    counts = [len(s) for s in active[:-1]]
    tests = sum(counts)
    # Price every residual independently, including equal-child special cases.
    compact = 1  # Only the true outcome needs a half-cell landing.
    explicit = 2
    for d, layer in enumerate(layers[:-1]):
        for key in set(layer):
            if d < 6 or key != 0:
                compact += 1 + int(key in active[d])
            explicit += 1 + int(key not in (0, (1 << (256 >> d)) - 1))
    return dict(states=[len(set(row)) for row in layers], sensitive=counts,
                forced_edges=edges, cover_sizes=covers,
                aligned_floor=FIXED + 2*tests + sum(covers),
                compact=FIXED + compact, explicit=FIXED + explicit,
                center_delay_slots=delays, center_decision_floor=tests + sum(delays),
                center_with_arms_floor=tests + sum(delays) + ARMS)


def ceilings():
    # Up to 2^d distinct prefixes. Below the first six levels the complete
    # product of the two child alphabets gives a tighter price.
    prefix = [2 << d for d in range(6)]
    compact, explicit = [], []
    for children in (4, 2):
        different = children * (children-1)
        compact.append(2*different + children-1)
        explicit.append(2*children**2 - 2)
    return dict(fixed=FIXED, compact_levels=prefix + compact + [1],
                explicit_levels=prefix + explicit + [2],
                compact=FIXED + sum(prefix + compact) + 1,
                explicit=FIXED + sum(prefix + explicit) + 2,
                largest_even_period=2*(65536//7))


def arm(start, truth, period):
    """The fixed 40-word G32 service, independently encoded at its actual PC."""
    def jump(op, offset, timeout=0):
        return (op << 24) | ((start + offset) << 16) | timeout

    guard = jump(0xd1, 1)
    padding = [0x40000001, guard]*3
    back = [0x00780000, 0xf9000000, 0x80000000]
    return [jump(0xd5, 35), 0x00781010, jump(0xd1, 35, max(80, period//2 + 16)),
            0x78000008, 0xb6480000 | ((1-truth) << 1), guard, *padding,
            jump(0xc1, 34), guard, jump(0xc5, 34, 1), guard,
            0xb6500000, guard, *padding, jump(0xc5, 34), guard, jump(0xc1, 34, 1), guard,
            0x00080000, jump(0xd5, 35, 80), 0x00782020, *back,
            guard, 0x00784040, jump(0xd5, 35, 65535), *back]


def check_words(table, period, packing, words):
    """Use only the table and emitted integers. No source labels or compiler graph."""
    require(type(period) is int and period in range(8, 18725, 2), "period")
    require(packing in ("compact", "explicit"), "packing")
    code = list(words)
    require(len(code) == costs(table)[packing] <= ceilings()[packing] and
            all(type(w) is int and 0 <= w < 2**32 for w in code), "wrong cost or word")
    half = period//2
    step = 0x40000000 + half - 2
    require(code[:4] == [0xf900ffff, step, 0xf9000000, step], "start")
    stops = [pc for pc, w in enumerate(code) if w & 0xff00ffff == 0xfd000000]
    require(len(stops) == 2, "stop tests")
    bad = stops[1] + 41
    require(code[bad:bad+5] == [0x00704040, 0x00700000, 0xfd00ffff | ((bad+2) << 16),
                                 0xf9000000, 0x80000000], "bad stop")
    reserved = set(range(4)) | set(range(bad, bad+5))
    for truth, pc in enumerate(stops):
        require(code[pc] == 0xfd000000 | (bad << 16), "stop failure destination")
        require(code[pc+1:pc+41] == arm(pc+1, truth, period), "retry arm")
        reserved.update(range(pc, pc+41))
        if truth or packing == "explicit":
            require(code[pc-1] == 0x40000000 + half - 1, "half cell")
            reserved.add(pc-1)
    require(len(reserved) == FIXED + (1 if packing == "compact" else 2), "overlap")

    layers = residuals(table)
    owners, shortcuts = {}, set()
    max_timeout = 0

    def visit(pc, name):
        require(0 <= pc < len(code) and pc not in reserved, "entered non-decision code")
        require(owners.setdefault(pc, name) == name, "aliased decision words")
        return code[pc]

    for byte, truth in enumerate(table):
        pc = 4
        for d in range(8):
            prefix = byte % (1 << d)
            state = layers[d][prefix]
            word = visit(pc, (d, state, 0))
            bit = (byte >> d) & 1
            equal = layers[d+1][prefix] == layers[d+1][prefix + (1 << d)]
            constant = state in (0, (1 << (256 >> d)) - 1)
            static = constant or (packing == "compact" and equal)
            spent = 0
            if not static:
                require(word >> 24 in (0xf9, 0xfd), "serial predicate")
                require(word & 65535 == period-1, "serial timeout")
                if ((word >> 26) & 1) == bit:
                    word = visit(pc+1, (d, state, 1))
                    spent = 1
            if spent or static:
                require(word >> 24 == 0xd1, "static CS jump")
            child = layers[d+1][byte % (2 << d)]
            elapsed = spent + 1 + (word & 65535)
            pc = (word >> 16) & 255
            if packing == "compact" and d >= 5 and child == 0:
                # Time to stop midpoint measured from the first data boundary.
                require(word >> 24 == 0xd1 and d*period + elapsed == 8*period + half,
                        "shortened zero timing")
                require(truth == 0 and pc == stops[0], "shortened zero destination")
                shortcuts.add((d, spent))
                max_timeout = max(max_timeout, word & 65535)
                break
            require(elapsed == period, "one-cell transition")
        else:
            require(pc == stops[truth]-1 and pc in reserved and (truth or packing == "explicit"),
                    "wrong stop arm")
    require(set(owners) | reserved == set(range(len(code))), "unreached decision word")
    require(len(owners) == len(set(owners.values())), "duplicated residual code")
    return dict(shortcuts=sorted(shortcuts), max_short_timeout=max_timeout, last_decision_pc=max(owners))


def audit():
    """Finite raw-word checks complement the grammar bounds in BOUNDS.md."""
    bound = ceilings()
    pressure, previous = firmware.pressure(), firmware.previous()
    heavy, earlier = costs(pressure), costs(previous)
    require(heavy["compact"] == heavy["aligned_floor"] == bound["compact"] == 250 and
            heavy["explicit"] == bound["explicit"] == 255, "missing tight example")
    require(heavy["center_decision_floor"] == 185 and heavy["center_with_arms_floor"] == 265,
            "lost centered exclusion")
    shortcuts = set()
    max_timeout = images = 0
    for table in (pressure, previous, (0,)*256, (1,)*256):
        for period in PERIODS:
            for packing in ("compact", "explicit"):
                for kind in ("full", "seven"):
                    program = firmware.assemble(table, period=period, kind=kind, packing=packing)
                    raw = [int(w, 16) for w in program.image["words"]]
                    result = check_words(table, period, packing, raw)
                    if table == pressure and packing == "explicit":
                        require(result["last_decision_pc"] == 254, "last legal word not reached")
                    shortcuts.update(result["shortcuts"])
                    max_timeout = max(max_timeout, result["max_short_timeout"])
                    images += 1
    require(shortcuts == {(5, 0), (5, 1), (6, 1), (7, 1)} and max_timeout == 65533,
            "incomplete shortened-branch coverage")
    return dict(ceilings=bound, pressure=heavy, previous=earlier, periods=list(PERIODS),
                raw_images=images, command_paths=256*images, max_short_timeout=max_timeout,
                shortened_depth_and_prior_ticks=[list(v) for v in sorted(shortcuts)])
