# SPDX-License-Identifier: Apache-2.0
"""Resident event handlers and externally clocked SPI on the frozen 0x22."""
from __future__ import annotations

import json
from pathlib import Path

from tools.assembler import TARGET, assemble
from tools.event_program import compile_program, unique

HERE = Path(__file__).resolve().parent
EVENTS = HERE.parent / "event_program"


def event_source(profile: dict) -> str:
    """Make a quiet root wait recurrent. Reuse the existing response compiler."""
    compile_program(profile)  # Validate all pins, timeouts, both subtrees and names.
    body = profile["body"]
    if set(body) != {"await"} or body["await"]["miss"] != {}:
        raise ValueError("resident entry requires one await with an empty miss")
    root = body["await"]
    pin, active = profile["inputs"][root["input"]], root["level"]
    source, image, _ = compile_program(dict(profile, body=root["match"]))
    lines = source.splitlines()
    if lines[0] != f".target {TARGET}":
        raise ValueError("unexpected response preamble")
    # Replace each response leaf in place so that a miss label still skips
    # the complete preceding match arm. A one-sample return to idle fails shut.
    for inst in reversed(image["instructions"]):
        if inst["opcode"] == "HALT":
            pos = inst["line"] - 1
            label = f"drain_{inst['pc']}"
            lines[pos:pos + 1] = [
                f"{label}:",
                f"WAIT_PIN pin={pin} level={1-active} timeout=65535 on_timeout={label}",
                f"WAIT_PIN pin={pin} level={active} timeout=0 on_timeout=armed",
                "HALT",
            ]
    lines[1:1] = [
        f".idle {(1-active) << pin}",
        "armed:",
        f"WAIT_PIN pin={pin} level={active} timeout={root['timeout']} on_timeout=armed",
    ]
    result = "\n".join(lines) + "\n"
    assemble(result)  # Includes newly added tails in the 128-word check.
    return result


def event_profile(name: str) -> dict:
    if name not in ("detector", "feed_fixture"):
        raise ValueError("unknown event fixture")
    profile = json.loads((EVENTS / f"{name}.json").read_bytes(), object_pairs_hook=unique)
    if name == "feed_fixture":
        # A missed primary is meaningful only in a requested decision window.
        # Charge the additional external strobe. Never infer it from the data.
        profile["inputs"]["window"] = 0
        profile["body"] = {"await": dict(input="window", level=1, timeout=4,
                                         match=profile["body"], miss={})}
    return profile


def spi_source(min_half: int = 15, slack: int = 1) -> str:
    """Re-synchronize on every SCK edge. Only exceptional paths abort a shift.

    A CS poll is issued immediately after each edge and before each SCK
    wait. Space polls at most max(3, slack+2) ticks apart. Add one
    cleanup edge and two synchronization edges for pin-to-release.
    """
    if type(slack) is not int or not 0 <= slack <= 3:
        raise ValueError("slack must be 0..3 clock ticks")
    if type(min_half) is not int or min_half < 7 or min_half + slack + 6 >= 100:
        raise ValueError("allow three setup ticks and a selected timeout under 100 ticks")
    cs = "WAIT_PIN pin=2 level=0 timeout=0 on_timeout=select_idle"
    # After a matched edge, t+1 checks CS (initially LOOP), t+2 transfers a bit.
    # Reserve the last two ticks for a check of the old SCK level and CS.
    # This catches early edges before accumulated lag corrupts a later bit.
    polls = []
    remaining = min_half - 5
    while remaining:
        span = min(remaining, slack + 2 if polls else 1)
        if span > 1:
            polls.append(f"WAIT cycles={span-2}")
        polls.append(cs)
        remaining -= span

    def half(level: int, index=None) -> list[str]:
        transfer = ("DRIVE tx=3 rx=1 order=msb mask=0 value=0" if level else
                    "SAMPLE tx=3 rx=1 order=msb delay=0")
        delay = polls
        if index is not None:
            end = f"guard_{index}"
            delay = [f"LOOP count={min_half-6} end={end}", cs, end + ":"]
        return [transfer, *delay,
                f"WAIT_PIN pin=0 level={1-level} timeout=0 on_timeout=late", cs,
                f"WAIT_PIN pin=0 level={level} timeout={slack} on_timeout=late", cs]

    # LOOP cannot nest. If two half periods exceed its 31-word body,
    # unroll the bits and use the counter to poll CS within each half.
    body = half(1) + half(0)
    if len(body) <= 31:
        clocking = ["LOOP count=8 end=finish", *body]
    else:
        clocking = [cs]
        for i in range(16):
            clocking.extend(half(1-i%2, i))

    lines = [
        f".target {TARGET}", ".idle 0x04", ".data TX0 0xa5",
        "select_idle:", "SET mask=0x38 value=0 oe=0x30",
        "WAIT_PIN pin=2 level=0 timeout=80 on_timeout=stall",
        *clocking,
        "finish:", "SET mask=8 value=0 oe=0",
        "WAIT_PIN pin=2 level=1 timeout=80 on_timeout=stall",
        "SET mask=0x30 value=0x10 oe=0x30", "HALT",
        "late:", cs,
        "stall:", "SET mask=0x38 value=0x20 oe=0x30", "HALT",
    ]
    result = "\n".join(lines) + "\n"
    assemble(result)
    return result
