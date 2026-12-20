# SPDX-License-Identifier: Apache-2.0
"""Compile both synchronized decision services on B1. All state travels in the row address."""
from __future__ import annotations

from experiments.resident_io.serial import layers
from experiments.resident_io.traces import check
from experiments.timed_choice.firmware import PROBES, Program, validate
from experiments.timed_rows import assembler, rtl


def decisions(table, contacts, end):
    levels = layers(table)
    check(len(contacts) == len(levels)-1, "missing sample")
    address = {node: f"q{i}" for i, node in enumerate(n for group in levels[:-1] for n in group)}

    def label(n):
        return address[n] if len(n) > 1 else f"{end}{n[0]}"

    for level, (pin, wait) in zip(levels[:-1], contacts, strict=True):
        for f in level:
            yield f"{label(f)}: AT pin={pin} clocks={wait} yes={label(f[1::2])} no={label(f[::2])}"


def arm(answer, period, tick):
    """By default share the first guard of both phases. The integer variant only tracks falling edges."""
    ready = f"ready{answer}"
    reason = f"reason{answer}"
    yield f"stop{answer}: AT pin=7 clocks={period} no=bad_stop"
    yield "AT pin=2 clocks=1 no=error"
    yield f"{ready}: MARK mask=16"
    yield f"UNTIL pin=2 level=0 clocks={1+max(80, period//2+16)} no=error"
    for bit in range(7, -1, -1):
        done = "" if bit else " yes=trailer"
        if tick is None:
            # Age one is low before SEND and high before TAKE. Reuse its address.
            # The peer supplies the discriminator even on bit zero. No feedback.
            root = f"phase{answer}_{bit}"
            yield f"{root}: AT pin=0 clocks=1 yes=read{answer}_{bit}"
            yield f"SEND out=3 bit={bit} slot={1-answer} od=0 pin=2 yes={ready}"
            yield f"WATCH pin=0 level=1 veto=2 block=1 mode=event clocks=14 yes={root} no={reason}"
            yield f"read{answer}_{bit}: TAKE rx=1 bit={bit} commit={int(bit == 0)} pin=2 yes={ready}"
            yield f"WATCH pin=0 level=0 veto=2 block=1 mode=event clocks=14 no={reason}{done}"
            continue
        # Ages 1 and 2 guard, then change MISO. Check CS on every intervening tick.
        yield f"AT pin=2 clocks=1 yes={ready}"
        yield f"SEND out=3 bit={bit} slot={1-answer} od=0 pin=2 yes={ready}"
        yield f"UNTIL pin=2 level=1 clocks={tick-3} yes={ready}"
        # Keep the clock test and the actual data acquisition on the same sample.
        yield f"TAKE rx=1 bit={bit} commit={int(bit == 0)} pin=0 no={reason}"
        yield f"WATCH pin=0 level=0 veto=2 block=1 mode=event clocks={32-tick} no={reason}{done}"
    yield f"{reason}: AT pin=2 clocks=1 yes={ready} no=error"


def assemble(table, *, period=16, yes=0xa5, no=0x3c, tick=None):
    table = validate(table)
    check(type(period) is int and 8 <= period <= 512 and not period % 2, "even period 8..512")
    check(all(type(v) is int and 0 <= v <= 255 for v in (yes, no)), "expected two bytes")
    check(tick is None or (type(tick) is int and 16 <= tick <= 29), "invalid capture offset")
    bits = len(table).bit_length()-1
    lines = [f".target {rtl.TARGET}", ".idle 0x84", f".data TX0 {yes}", f".data TX1 {no}",
             "listen: UNTIL pin=7 level=0 clocks=65536 no=listen",
             f"AT pin=7 clocks={period//2} yes=listen"]
    lines.extend(decisions(table, [(7, period)]*bits, "stop"))
    for value in range(2):
        lines.extend(arm(value, period, tick))
    lines.extend(["trailer: AT clocks=1", "MARK mask=16",
                  "UNTIL pin=2 level=1 clocks=14 no=error",
                  "MARK mask=32", "clear: MARK mask=0 to=listen",
                  "error: MARK mask=64", "recover: UNTIL pin=2 level=1 clocks=65536 yes=clear no=recover",
                  "bad_stop: MARK mask=64", "MARK mask=0",
                  "high: UNTIL pin=7 level=1 clocks=65536 yes=listen no=high"])
    text = "\n".join(lines)+"\n"
    return Program(text, assembler.assemble(text), table, period)


def observe(table, contacts=PROBES):
    table = validate(table)
    check(all(type(p) is int and p in range(4) and type(c) is int and c >= 1 for p, c in contacts),
          "ports 0..3 and positive waits")
    lines = [f".target {rtl.TARGET}", ".idle 0", *decisions(table, contacts, "report"),
             "report0: MARK mask=16 to=clear", "report1: MARK mask=32",
             "clear: MARK mask=0", "AT clocks=2 to=q0"]
    text = "\n".join(lines)+"\n"
    return Program(text, assembler.assemble(text), table, 0)
