# SPDX-License-Identifier: Apache-2.0
"""Follow every branch of the assembled bytes and check where each transmitted bit came from.

The analysis uses the B2 row semantics checked in E0131. It treats both branches as
possible on every visit, so it covers any number of requests, cuts and retries. It
says nothing about time. Exact clocks come from the replays."""
from __future__ import annotations

from typing import NamedTuple

from experiments.resident_io.traces import check
from experiments.staged_rows import assembler
from . import firmware

FULL = frozenset(range(8))
UART_RX, MOSI, MISO, UART_TX = 7, 1, 3, 6


def decode(word):
    """Successors plus the data action. Timing rows and marker writes carry no data."""
    yes, no, kind = word >> 24, word >> 16 & 255, word >> 11 & 3
    action, data = word >> 8 & 7, word & 255
    if kind != 3:
        return (yes, no), None
    if action == 7:
        return (yes,), None
    if action == 2:
        check(not data & 1, "open drain send")
        return (yes, no), ("send", data >> 5, data >> 2 & 7, data >> 1 & 1)
    if action == 3:
        return (yes, no), ("stage" if data & 1 else "take", data >> 5, data >> 2 & 7, data >> 1 & 1)
    check(action in (0, 1), "unexpected scratch write, comparison or halt")
    return (yes, no), None


class Facts(NamedTuple):
    """May facts are unions of possible sources. Must facts hold on every path since a marker row."""
    scratch: tuple      # may: the pins that can have written each lane
    tx: frozenset       # may: the whole bytes that can sit in TX0
    fresh: frozenset    # must: lanes captured since the last marker
    staged: frozenset   # must: markers after which TX0 has been rewritten

    def join(self, other):
        return Facts(tuple(a | b for a, b in zip(self.scratch, other.scratch)), self.tx | other.tx,
                     self.fresh & other.fresh, self.staged & other.staged)


def lifetimes(words, listen, ready):
    """Forward fixed point. LISTEN begins a UART byte and READY begins an SPI attempt."""
    rows = [decode(w) for w in words]
    states = {0: Facts(tuple(frozenset(["reset"]) for _ in FULL), frozenset(["host"]), frozenset(), frozenset())}
    todo = [0]
    while todo:
        pc = todo.pop()
        now = states[pc]
        succ, act = rows[pc]
        scratch, tx, fresh, staged = now
        if act and act[0] in ("take", "stage"):
            if act[0] == "stage":
                tx, staged = frozenset([scratch]), frozenset([listen, ready])
            scratch = tuple(frozenset([act[1]]) if i == act[2] else s for i, s in enumerate(scratch))
            fresh |= {act[2]}
        if pc in (listen, ready):
            fresh, staged = frozenset(), staged-{pc}
        after = Facts(scratch, tx, fresh, staged)
        for n in succ:
            check(n < len(words), "left the image")
            new = states[n].join(after) if n in states else after
            if new != states.get(n):
                states[n] = new
                todo.append(n)
    return rows, states


def certify(words, listen, ready):
    rows, states = lifetimes(words, listen, ready)
    check(set(states) == set(range(len(words))), "unreachable rows")
    whole = {pin: tuple(frozenset([pin]) for _ in FULL) for pin in (UART_RX, MOSI)}
    sends = {MISO: set(), UART_TX: set()}
    stages = []
    for pc, (_, act) in enumerate(rows):
        if act is None:
            continue
        scratch, tx, fresh, staged = states[pc]
        if act[0] == "send":
            _, out, bit, slot = act
            check(slot == 0 and out in sends, "unexpected data source or pin")
            source, marker = (UART_RX, listen) if out == MISO else (MOSI, ready)
            check(tx == frozenset([whole[source]]), ("foreign byte can reach a pin", pc))
            check(marker in staged, ("old byte can reach a pin", pc))
            sends[out].add(bit)
        if act[0] == "stage":
            stages.append(pc)
            check(scratch in whole.values() and fresh == FULL, ("partial byte staged", pc))
    check(len(stages) == 2 and all(s == FULL for s in sends.values()), "incomplete exchange")
    return dict(rows=len(words), stages=stages, miso_source=UART_RX, uart_source=MOSI)


def binary(image):
    raw = assembler.binary(image)
    return [int.from_bytes(raw[i:i+4], "little") for i in range(0, len(raw), 4)]


def image(program):
    labels = program.image["labels"]
    return certify(binary(program.image), labels["listen"], labels["ready"])


def programs():
    return {f"p{p}": image(firmware.assemble(p)) for p in (16, 434)}
