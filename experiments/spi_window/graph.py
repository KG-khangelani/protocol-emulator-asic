# SPDX-License-Identifier: Apache-2.0
"""Finite controller for these ROMs. The RTL must prove every transition and data action."""
from __future__ import annotations

from hashlib import sha256
from typing import NamedTuple

from experiments.resident_io.traces import check
from tools.assembler import json_bytes


class Node(NamedTuple):
    pc: int = 0
    left: int = 0       # Latched input timeout
    remaining: int = 0  # Active LOOP, with bounds recovered from its unique body
    halt: bool = False
    sent: int = 0       # TX shifts in the current transfer
    taken: int = 0      # RX samples in the current transfer
    display: int = 0    # 0 off, 1..8 one-based bit sent, independent of shift abort
    marker: int = -1    # -1 after reset, then neutral 0, DONE 1 or STALL 2


class Graph:
    """Quotient out data values. No instruction in the supported images tests MOSI."""

    def __init__(self, image, *, extended=False):
        self.words = [int(w, 16) for w in image["words"]]
        self.extended = extended
        self.split = any(w >> 29 == 5 and (w >> 19 & 3) for w in self.words)
        self.body = {}
        self.actions = {}
        for p, w in enumerate(self.words):
            if w >> 29 == 3:
                stop = p+1+(w >> 24 & 31)
                check((w & 255) and stop > p+1, "unexpected loop")
                for i in range(p+1, stop):
                    check(i not in self.body, "overlapping loops")
                    self.body[i] = p+1, stop
            elif w >> 29 == 5:
                action = w >> 19 & 3
                check(w == 0xb6400000 | action << 19 and action in ((1, 2) if self.split else (0,)),
                      ("unexpected shift", hex(w)))
                self.actions[p] = action != 2, action != 1
        self.nodes = [Node()]
        self.edges = []
        ids = {Node(): 0}
        for node in self.nodes:
            row = []
            for pins in (0, 1, 4, 5):
                target = self.step(node, pins)
                if target not in ids:
                    ids[target] = len(self.nodes)
                    self.nodes.append(target)
                row.append(ids[target])
            self.edges.append(tuple(row))
        self.edges = tuple(self.edges)
        self.nodes = tuple(self.nodes)

    def step(self, node, pins):
        pc, left, remaining, halt, sent, taken, display, marker = node
        check(0 <= pc < len(self.words) and 0 <= taken <= sent <= 8 and sent-taken <= 1,
              ("bad graph state", node))
        if halt:
            return node
        dest = pc+1
        w = self.words[pc]
        if w >> 30 == 3:
            pin = w >> 27 & 7
            check(pin in (0, 2), "data-dependent control")
            if (pins >> pin & 1) != (w >> 26 & 1):
                timeout = left-1 if left else w & 65535
                if timeout:
                    return node._replace(left=timeout)
                action = w >> 24 & 3
                if action == 2:
                    check(not remaining, "in-loop skip")
                    dest = pc+2
                else:
                    check(action == 1 or (self.extended and action == 3), "unavailable branch")
                    if action == 1:
                        sent = taken = 0
                    return Node(w >> 16 & 255, 0, 0, False, sent, taken, display, marker)
        elif w >> 29 == 3:
            check(not remaining, "nested loop")
            remaining = w & 255
        elif pc in self.actions:
            send, take = self.actions[pc]
            if send:
                sent += 1
                display = sent
            taken += int(take)
        elif w == 0x80000000:
            return node._replace(halt=True)
        elif w == 0x00080000:
            display = 0
        elif w in (0x00383000, 0x00383020, 0x00303010):
            marker = w >> 4 & 3
            display = 0
        else:
            raise ValueError(("unsupported word", pc, hex(w)))
        if node.remaining:
            first, stop = self.body[pc]
            if dest == stop:
                remaining -= 1
                if remaining:
                    dest = first
        return Node(dest, 0, remaining, False, sent, taken, display, marker)

    def advance(self, i, pins):
        return self.edges[i][(pins & 1) | ((pins & 4) >> 1)]

    def run(self, path, start=0):
        for pins in path:
            start = self.advance(start, pins)
        return start

    def record(self):
        return dict(states=len(self.nodes), transitions=4*len(self.nodes),
                    graph_sha256=sha256(json_bytes([self.nodes, self.edges])).hexdigest())
