# SPDX-License-Identifier: Apache-2.0
"""Compile a serial truth table to equal-time WAIT / WAIT_PIN paths.

Bits arrive least significant first. Every suffix truth table is the state
still needed after a prefix. The residual's length identifies its depth.
"""
from __future__ import annotations

from tools.assembler import CAPACITY, TARGET, assemble

State = tuple[int, ...]
ENTRY_WORDS, TEST_WORDS, LEAF_WORDS, ERROR_WORDS = 3, 2, 6, 5


def layers(table: State) -> list[list[State]]:
    """Unique residual functions at each sampling depth, including constants."""
    if (not 2 <= len(table) <= 512 or len(table) & (len(table) - 1)
            or any(type(bit) is not int or bit not in (0, 1) for bit in table)):
        raise ValueError("expected a power-of-two table of 2..512 binary integers")
    levels = [[tuple(table)]]
    while len(levels[-1][0]) > 1:
        levels.append(sorted({node[b::2] for node in levels[-1] for b in (0, 1)}))
    return levels


def layout(table: State) -> tuple[list[list[State]], dict]:
    """Cover the residuals by minimum-cost straight-line fall-through paths.

    Match later states to distinct ancestors in order of increasing depth.
    An augmenting path can move an old match but cannot displace its target.
    After each layer, incomparable states certify a lower bound on the
    number of paths already started. Every started path must reach a leaf.
    """
    levels = layers(table)
    nodes = [v for level in levels for v in level]
    ids = {v: i for i, v in enumerate(nodes)}
    below: dict[State, set[State]] = {}
    for v in reversed(nodes):
        below[v] = set()
        if len(v) > 1:
            for child in (v[::2], v[1::2]):
                below[v].add(child)
                below[v].update(below[child])
    ancestors = {v: [u for u in nodes if v in below[u]] for v in nodes}
    following: dict[State, State] = {}

    def augment(v, visited):
        for u in ancestors[v]:
            if u in visited:
                continue
            visited.add(u)
            if u not in following or augment(following[u], visited):
                following[u] = v
                return True
        return False

    prefix: set[State] = set()
    witnesses = []
    for level in levels:
        for v in level:
            augment(v, set())
        prefix.update(level)
        previous = {v: u for u, v in following.items()}
        # Alternating reachability from the unmatched left vertices.
        left = prefix - following.keys()
        right = set()
        todo = list(left)
        while todo:
            u = todo.pop()
            for v in (below[u] & prefix) - right:
                right.add(v)
                if v not in previous:
                    raise RuntimeError("incomplete path matching")
                if previous[v] not in left:
                    left.add(previous[v])
                    todo.append(previous[v])
        witnesses.append(sorted(ids[v] for v in left - right))

    paths = []
    starts = set(nodes) - set(following.values())
    for start in sorted(starts, key=ids.get):
        v = start
        path = [v]
        while len(v) > 1:
            goal = following.get(v)
            while len(v) > 1:
                a, b = v[::2], v[1::2]
                v = a if goal is None or goal == a or goal in below[a] else b
                path.append(v)
                if v == goal:
                    break
        paths.append(path)

    copies = [sum(len(p) > len(levels) - 1 - i for p in paths) for i in range(len(levels))]
    if copies != [len(w) for w in witnesses]:
        raise RuntimeError("path cost differs from lower bound")
    words = ENTRY_WORDS + sum(copies[:-1]) * TEST_WORDS + copies[-1] * LEAF_WORDS + ERROR_WORDS
    return paths, dict(bits=len(levels)-1, residuals=list(map(len, levels)), copies=copies,
                       incomparable_ids=witnesses, words=words, fits=words <= CAPACITY)


def tail_groups(paths: list[list[State]]) -> list[list[list[State]]]:
    """Share stop handlers by grouping paths ending with the same decision.

    Start with the longest path, then fill a 31-word forward jump with
    the shortest compatible paths. Keep the entry path at address three.
    This is a packing heuristic. Only the unshared grammar has a lower bound.
    """
    groups = []
    for end in (paths[0][-1], (1 - paths[0][-1][0],)):
        pending = sorted((p for p in paths if p[-1] == end), key=len, reverse=True)
        while pending:
            group = [pending.pop(0)]
            space = 31
            while pending and 2*len(pending[-1])-1 <= space:
                group.append(pending.pop())
                space -= 2*len(group[-1])-1
            groups.append(group)
    return groups


def serial_program(table: State, period: int, *, share=True) -> tuple[str, dict, dict]:
    """Produce one marker on pin 4/5 for true/false, pin 6 on a bad stop."""
    if type(period) is not int or period % 2 or not 8 <= period <= 65536:
        raise ValueError("period must be even and in 8..65536")
    paths, cost = layout(table)
    groups = tail_groups(paths) if share else [[p] for p in paths]
    tails = [len(group) for group in groups]
    words = cost["words"] - sum(5*n - 6 for n in tails if n > 1)
    if words > CAPACITY:
        raise ValueError(f"serial layout needs {words} words, capacity is {CAPACITY}")
    lines = [
        f".target {TARGET}", ".idle 2",
        "listen:", "WAIT_PIN pin=1 level=0 timeout=65535 on_timeout=listen",
        f"WAIT cycles={period//2-2}",
        "WAIT_PIN pin=1 level=0 timeout=0 on_timeout=listen",
    ]
    labels = {v: f"q{i}" for i, v in enumerate(v for level in layers(table) for v in level)}
    seen = set()

    def label(node):
        if node not in seen:
            lines.append(labels[node] + ":")
            seen.add(node)

    for index, group in enumerate(groups):
        stop = f"stop_{index}"
        for j, path in enumerate(group):
            for i, node in enumerate(path[:-1]):
                label(node)
                lines.append(f"WAIT cycles={period-2}")
                match = int(path[i+1] != node[::2])
                other = node[1-match::2]
                lines.append(f"WAIT_PIN pin=1 level={match} timeout=0 on_timeout={labels[other]}")
            if j < len(group)-1:
                lines.append(f"LOOP count=0 end={stop}")
        leaf = group[0][-1]
        label(leaf)
        if len(group) > 1:
            # An arriving branch or final fall-through takes one tick here.
            # The other paths have already spent it on the zero-trip LOOP.
            lines.extend(["WAIT cycles=0", stop + ":", f"WAIT cycles={period-3}"])
        else:
            lines.append(f"WAIT cycles={period-2}")
        marker = 16 if leaf[0] else 32
        lines.extend([
            "WAIT_PIN pin=1 level=1 timeout=0 on_timeout=bad_stop",
            f"SET mask=112 value={marker} oe={marker}",
            "SET mask=112 value=0 oe=0",
            "WAIT_PIN pin=1 level=0 timeout=0 on_timeout=listen",
            "HALT",  # Shortened stop guard. Outputs are already released.
        ])
    lines.extend([
        "bad_stop:", "SET mask=112 value=64 oe=64", "SET mask=112 value=0 oe=0",
        "break_wait:", "WAIT_PIN pin=1 level=1 timeout=65535 on_timeout=break_wait",
        "WAIT_PIN pin=1 level=0 timeout=0 on_timeout=listen", "HALT",
    ])
    source = "\n".join(lines) + "\n"
    image = assemble(source)
    if len(image["words"]) != words:
        raise RuntimeError("emitted program does not match the cost certificate")
    return source, image, dict(direct=cost, tail_groups=tails, words=words)


def serial_source(table: State, period: int, *, share=True) -> str:
    return serial_program(table, period, share=share)[0]


def parity_table() -> State:
    return tuple(int(bin(n).count("1") % 2 == 0) for n in range(512))


def majority_table() -> State:
    return tuple(int(bin(n).count("1") >= 5) for n in range(256))
