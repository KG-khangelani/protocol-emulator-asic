# SPDX-License-Identifier: Apache-2.0
"""One fixed B2 program. Receive A, offer A until accepted, then send the latest B."""
from __future__ import annotations

from typing import NamedTuple

from experiments.resident_io.traces import check
from experiments.staged_rows import assembler, rtl


class Program(NamedTuple):
    text: str
    image: dict
    period: int


def window(period):
    return 1+max(80, period//2+16)


def source(period):
    check(type(period) is int and period in (16, 434), "expected 16 or 434 clocks")
    # Choose distinct initial register values. Neither is a template for the reply.
    yield f".target {rtl.TARGET}"
    yield ".idle 132"
    yield ".data TX0 0x37"
    yield ".data TX1 0xc8"
    yield "idle: PORT oe=112 value=64"
    yield "listen: UNTIL pin=7 level=0 clocks=65536 no=listen"
    yield f"check_start: AT pin=7 clocks={period//2} yes=listen"
    for i in range(8):
        yield f"rx{i}: AT clocks={period-1}"
        yield f"TAKE rx=7 bit={i} commit=0"
    yield f"stop: AT pin=7 clocks={period} no=bad_stop"
    # Stage only the pre-edge A. The scratch lane overwritten here is dead.
    yield "store_a: STAGE rx=0 bit=0 commit=0 pin=2 no=error"
    yield "ready: PORT oe=112 value=80"
    yield f"select_wait: UNTIL pin=2 level=0 clocks={window(period)} no=error"
    for bit in range(7, -1, -1):
        phase = f"phase{bit}"
        yield f"{phase}: AT pin=0 clocks=1 yes=read{bit}"
        yield f"SEND out=3 bit={bit} slot=0 od=0 pin=2 yes=ready"
        yield f"WATCH pin=0 level=1 veto=2 block=1 mode=event clocks=14 yes={phase} no=reason"
        yield f"read{bit}: TAKE rx=1 bit={bit} commit={int(bit == 0)} pin=2 yes=ready"
        yield "WATCH pin=0 level=0 veto=2 block=1 mode=event clocks=14 no=reason"
    yield "turn: AT pin=2 clocks=1 yes=ready"
    yield "release: PORT oe=112 value=80"
    yield "WATCH pin=0 level=1 veto=2 block=1 mode=event clocks=14 no=reason"
    yield "ninth: AT pin=2 clocks=1 yes=ready"
    yield "decide: AT pin=1 clocks=1 yes=accept"
    for label, target in (("reject", "ready"), ("accept", "store_b")):
        yield f"{label}: WATCH pin=0 level=0 veto=2 block=1 mode=event clocks=14 no=reason"
        yield f"UNTIL pin=2 level=1 clocks=16 yes={target} no=error"
    # Waiting until acceptance lets all preceding retries read TX0 unchanged.
    yield "store_b: STAGE rx=0 bit=0 commit=0"
    yield "done: PORT oe=112 value=96"
    yield "quiet: PORT oe=112 value=64"
    yield f"AT clocks={period-1}"
    yield "tx_start: PIN out=6 mode=low"
    yield f"AT clocks={period-1}"
    for i in range(8):
        yield f"tx{i}: SEND out=6 bit={i} slot=0 od=0"
        yield f"AT clocks={period-1}"
    yield "tx_stop: PIN out=6 mode=high"
    yield f"AT clocks={period-1} to=listen"
    yield "reason: AT pin=2 clocks=1 yes=ready no=error"
    yield "error: PORT oe=112 value=112"
    yield "recover: UNTIL pin=2 level=1 clocks=65536 yes=idle no=recover"
    yield "bad_stop: PORT oe=112 value=112"
    yield "PORT oe=112 value=64"
    yield "high: UNTIL pin=7 level=1 clocks=65536 yes=listen no=high"


def assemble(period=16):
    text = "\n".join(source(period))+"\n"
    return Program(text, assembler.assemble(text), period)
