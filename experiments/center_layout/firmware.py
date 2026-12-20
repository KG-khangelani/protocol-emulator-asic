# SPDX-License-Identifier: Apache-2.0
"""A2 byte predicates with one sample at each relevant data center."""
from __future__ import annotations

import argparse
from itertools import permutations
import json
from pathlib import Path

from experiments.byte_reply.firmware import FRAMING, Program, contract
from experiments.dense_store import assembler as dense
from experiments.resident_io.serial import layers
from experiments.resident_io.traces import check
from experiments.serial_spi.firmware import service
from tools.assembler import json_bytes


def truth(pairs):
    """Each low five-bit prefix selects two functions of the final two bits."""
    return tuple(pairs[x & 31][x >> 5 & 1] >> (x >> 6) & 1 for x in range(256))


def worst():
    """27 directed edges in one component and five isolated edges at depth 5."""
    pairs = list(permutations(range(6), 2))[:27] + [(i, i+1) for i in range(6, 16, 2)]
    return truth(pairs)


def fits():
    """Eight two-edge paths at depth 4, then a cyclic component and three trees."""
    edges = [(i, (i+s) % 10) for s in (2, 1) for i in range(10)]
    edges.extend([(0, 3), (10, 11), (12, 13), (14, 15)])
    return truth([edges[3*i+s] for s in (0, 1, 1, 2) for i in range(8)])


def orient(edges):
    """Assign as many different endpoints as possible to private fallthroughs.

    This is bipartite matching from forks to their two children. An unused
    fork can point either way once every possible endpoint has a landing.
    The certificate prices the graph independently by connected components.
    """
    owner = {}

    def augment(i, seen):
        for v in edges[i]:
            if v in seen:
                continue
            seen.add(v)
            if v not in owner or augment(owner[v], seen):
                owner[v] = i
                return True
        return False

    for i in range(len(edges)):
        augment(i, set())
    choices = [0]*len(edges)
    for v, i in owner.items():
        choices[i] = edges[i].index(v)
    return choices


def relevant(node):
    while len(node) > 1 and node[::2] == node[1::2]:
        node = node[::2]
    return node


def source(table, *, period=16, yes=0xa5, no=0x3c, markers=False):
    """Emit assembly even if a legal image cannot fit. The assembler enforces 255."""
    table = contract(table, period, yes, no)
    check(period <= 512 and type(markers) is bool, "use the A3 comparison range and a Boolean mode")
    groups = [[n for n in g if n[::2] != n[1::2]] for g in layers(table)[:-1]]
    names = {n: f"q{i}" for i, n in enumerate(node for g in groups for node in g)}
    names.update({(0,): "stop0", (1,): "stop1"})

    def delay(node, depth):
        dest = relevant(node)
        # Index the start midpoint as center -1 and the stop midpoint as 8.
        target = 9 - len(dest).bit_length()
        clocks = (target-depth)*period - 1
        check(1 <= clocks <= 65536, "delay out of range")
        return f"WAIT_PIN pin=2 level=0 timeout={clocks-1} on_timeout={names[dest]}"

    lines = [f".target {dense.TARGETS['seven']}", ".idle 0x84", f".data TX0 {yes}", f".data TX1 {no}",
             "listen: WAIT_PIN pin=7 level=0 timeout=65535 on_timeout=listen",
             f"WAIT cycles={period//2-2}", "WAIT_PIN pin=7 level=0 timeout=0 on_timeout=listen",
             delay(table, -1)]
    last = []
    for depth, group in enumerate(groups):
        edges = [(n[::2], n[1::2]) for n in group]
        choices = orient(edges)
        landing = {}
        for node, pair, bit in zip(group, edges, choices, strict=True):
            landing[pair[bit]] = names[node]+"_fall"
        for child in sorted(set(v for pair in edges for v in pair) - landing.keys()):
            entry = f"extra_{depth}_{len(landing)}"
            landing[child] = entry
            lines.append(f"{entry}: {delay(child, depth)}")
        for node, pair, bit in zip(group, edges, choices, strict=True):
            # Moving one reachable pair past the framing code exercises
            # PC 254 on fits() without adding any branch or filler.
            output = last if node == (0, 1) else lines
            output += [f"{names[node]}: WAIT_PIN pin=7 level={bit} timeout=0 on_timeout={landing[pair[1-bit]]}",
                       f"{names[node]}_fall: {delay(pair[bit], depth)}"]
    for value in (0, 1):
        lines.append(f"stop{value}: WAIT_PIN pin=7 level=1 timeout=0 on_timeout=bad_stop")
        if markers:
            flag = 16 << value
            lines += ["WAIT_PIN pin=2 level=1 timeout=0 on_timeout=bad_stop",
                      f"SET mask=112 value={flag} oe={flag}", "SET mask=112 value=0 oe=0",
                      "WAIT_PIN pin=7 level=0 timeout=0 on_timeout=listen", "HALT"]
        else:
            lines.extend(service(value, 1-value, max(80, period//2+16)))
    return "\n".join(lines + list(FRAMING) + last)+"\n"


def assemble(table, *, period=16, yes=0xa5, no=0x3c, markers=False):
    table = tuple(table)
    text = source(table, period=period, yes=yes, no=no, markers=markers)
    image = dense.assemble(text, "seven")
    return Program(text, image, table, period, "markers" if markers else "center")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--period", type=int, default=16)
    cli.add_argument("--markers", action="store_true", help="use test markers in place of SPI")
    cli.add_argument("--yes", type=lambda n: int(n, 0), default=0xa5)
    cli.add_argument("--no", type=lambda n: int(n, 0), default=0x3c)
    choice = cli.add_mutually_exclusive_group()
    choice.add_argument("--worst", action="store_true")
    choice.add_argument("--table", type=Path, help="256 binary integers in numeric command order")
    args = cli.parse_args()
    data = json.loads(args.table.read_bytes()) if args.table else worst() if args.worst else fits()
    text = source(data, period=args.period, yes=args.yes, no=args.no, markers=args.markers)
    print(dense.write(args.out, text, "seven"))
    (args.out/"table.json").write_bytes(json_bytes(list(data)))
