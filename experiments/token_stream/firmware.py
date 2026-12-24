# SPDX-License-Identifier: Apache-2.0
"""Three independently loadable 0x22 programs for a digital token monitor."""
from __future__ import annotations

from pathlib import Path

from tools.assembler import TARGET, assemble
from experiments.resident_io.build import Program

HERE = Path(__file__).resolve().parent
SEED, GOOD = 0x1f, 0x06  # Reflected register. MSB-first printed residue is 01100.


def transition(q: int, bit: int) -> int:
    """One reflected USB token CRC step, used only at compile time."""
    return (q >> 1) ^ (0x14 if (q ^ bit) & 1 else 0)


def order():
    """Splice the zero self-loop into the 31-state zero-input cycle."""
    steps = []
    q = SEED
    for i in range(32):
        preferred = int(q in (0, 1))
        steps.append((q, preferred))
        q = transition(q, preferred)
    if q != SEED or len({n for n, _ in steps}) != 32:
        raise RuntimeError("invalid CRC cycle")
    return steps[1:] + steps[:1]


def program(lines, kind):
    source = "\n".join([f".target {TARGET}", *lines, ""])
    return Program(source, assemble(source), dict(kind=kind))


def crc5() -> Program:
    """One-tick strobe on 0, data on 1 one tick later. No lookup by message."""
    steps = order()
    lines = [
        ".idle 0", "SET mask=48 value=0 oe=48",
        "idle:", "WAIT_PIN pin=0 level=1 timeout=65535 on_timeout=idle",
        f"WAIT_PIN pin=1 level=0 timeout=0 on_timeout=r{transition(SEED, 1)}",
    ]
    for q, bit in steps:
        terminal = "ok" if q == GOOD else "wrong"
        lines.extend([
            f"r{q}:",
            f"WAIT_PIN pin=0 level=1 timeout=73 on_timeout={terminal}",
            f"WAIT_PIN pin=1 level={bit} timeout=0 on_timeout=r{transition(q, bit^1)}",
        ])
    # The last fall-through wraps. Strobes must be at least three ticks apart.
    lines.extend([f"WAIT_PIN pin=0 level=1 timeout=0 on_timeout=r{steps[0][0]}", "HALT"])
    for label, marker in (("ok", 16), ("wrong", 32)):
        lines.extend([label + ":", f"SET mask=48 value={marker} oe=48",
                      "SET mask=48 value=0 oe=48",
                      "WAIT_PIN pin=0 level=1 timeout=0 on_timeout=idle", "HALT"])
    return program(lines, "usb-token-crc5")


def expect(pin, level, *, fail="bad", ticks=0):
    return f"WAIT_PIN pin={pin} level={level} timeout={ticks} on_timeout={fail}"


def receiver(*, relock=True) -> Program:
    """Dedicated OUT monitor. Input 0 K, 1 J. Outputs valid, data, framed, error."""
    def header_cell(symbol, interval):
        high = int(symbol == "J")
        return [expect(high, 1), expect(1-high, 0), f"WAIT cycles={interval-3}"]

    # K J K J K J K K (SYNC) and K J K J K K K K (OUT). At the
    # boundary the last three decoded bits are ones, with K still high.
    lines = [
        ".idle 2", "SET mask=240 value=0 oe=240",
        "idle:", expect(0, 1, fail="idle", ticks=65535),
        "WAIT cycles=13", "LOOP count=3 end=header_tail",
        *header_cell("K", 33), *header_cell("J", 34),
        "header_tail:",
    ]
    for i, symbol in enumerate("KKKJKJKKKK"):
        # The last interval includes the one-tick zero-trip LOOP.
        lines.extend(header_cell(symbol, 33 + (i in (2, 5)) - (i == 9)))
        if relock and i == 5:
            # Acquire the last known J to K transition (cell 12), then
            # sample 23 ticks later. Cost is exactly one additional word.
            lines[-1:] = [expect(0, 1, ticks=28), "WAIT cycles=21"]
    lines.append("LOOP count=0 end=s0_3")

    for pin in range(2):
        other = 1-pin
        # All ordinary transitions to this polarity share the zero handler.
        lines.extend([
            f"zero{pin}:", expect(pin, 1, fail="eop"),
            "SET mask=48 value=16 oe=48", "SET mask=16 value=0 oe=16",
            f"wait{pin}:", "WAIT cycles=28",
        ])
        for ones in range(6):
            lines.extend([
                f"s{pin}_{ones}:",
                expect(pin, 1, fail=f"zero{other}"), expect(other, 0),
                "SET mask=48 value=48 oe=48", "SET mask=16 value=0 oe=16",
                f"WAIT cycles={28+int(not relock and ones in (2, 5))}",
            ])
        # Exactly six consecutive ones. Demand a reversal, suppress the
        # strobe, and rejoin the opposite polarity with a zero run count.
        lines.extend([expect(pin, 0), "WAIT cycles=1", expect(other, 0, fail=f"wait{other}")])
        if pin == 0:
            lines.append("bad:")
        lines.extend(["SET mask=240 value=128 oe=240", "HALT"])
    # Both lines were low on entry. Check another SE0 cell, then J.
    lines.extend([
        "eop:", "WAIT cycles=30", expect(0, 0), expect(1, 0),
        "WAIT cycles=30", expect(0, 0), expect(1, 1),
        "SET mask=240 value=64 oe=240", "HALT",
    ])
    return program(lines, "out-line-receiver")


def joiner() -> Program:
    """Count exactly 16 forwarded bits, then require both checks in order."""
    return program([
        ".idle 0", "SET mask=48 value=0 oe=48",
        expect(0, 1, ticks=620), expect(0, 0),
        "LOOP count=15 end=limit", expect(0, 1, ticks=70), expect(0, 0),
        "limit:", expect(0, 1, fail="verify", ticks=70),
        "bad:", "SET mask=48 value=32 oe=48", "HALT",
        "verify:", expect(1, 1, ticks=10), expect(2, 1, ticks=65),
        "SET mask=48 value=16 oe=48", "HALT",
    ], "length-and-verdict")


def examples():
    return {"line": receiver(), "crc": crc5(), "join": joiner()}
