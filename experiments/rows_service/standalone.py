# SPDX-License-Identifier: Apache-2.0
"""Timing-critical programs for B1 as a standalone target and transmitter."""
from __future__ import annotations

from experiments.resident_io.build import Program
from experiments.resident_io.traces import check
from experiments.timed_rows import assembler, rtl


def spi(*, final=14, sample=14, check_low=True):
    """Watch stationary SCK for two ticks. A change *or* CS high advances to a guarded phase."""
    check(sample in (13, 14) and final in (13, 14, 15) and type(check_low) is bool, "unsupported mutant")
    lines = [f".target {rtl.TARGET}", ".idle 4", ".data TX0 0xa5",
             "PORT oe=48 value=0", "AT pin=2 clocks=1 no=stall",
             "select_idle: UNTIL pin=2 level=0 clocks=80 no=stall"]

    def dwell(sck, ticks):
        return f"WATCH pin=0 level={sck} veto=2 block=1 mode=dwell clocks={ticks}"

    for bit in range(7, -1, -1):
        lines.extend([
            dwell(0, 1)+" no=park",
            f"SEND out=3 bit={bit} slot=0 od=0 pin=2 yes=park",
            dwell(0, 12)+" no=park" if check_low or bit != 6 else "AT clocks=12",
            dwell(0, 2)+" yes=stall",
            dwell(1, sample-1)+" no=park",
            f"TAKE rx=1 bit={bit} commit={int(bit == 0)} pin=0 no=park",
            dwell(1, 16-sample)+" yes=stall",
        ])
    lines.extend([dwell(0, 1)+" no=park",
                  "PIN out=3 mode=release pin=2 yes=select_idle",
                  f"UNTIL pin=2 level=1 clocks={final} no=stall",
                  "PORT oe=48 value=16", "HALT",
                  "park: PIN out=3 mode=release pin=2 yes=select_idle no=stall",
                  "stall: PORT oe=48 value=32", "HALT"])
    text = "\n".join(lines)+"\n"
    return Program(text, assembler.assemble(text), dict(sample=sample, final=final, check_low=check_low))


def uart(count=16, *, tx0=0xa5, tx1=0x3c, period=434):
    check(type(count) is int and 0 <= count <= 51, "training count")
    check(type(period) is int and 3 <= period <= 513, "cell period")
    check(all(type(x) is int and x in range(256) for x in (tx0, tx1)), "byte required")
    wait = f"AT clocks={period-1}"
    high, low = "MARK mask=1", "PORT value=0 oe=1"
    lines = [f".target {rtl.TARGET}", ".idle 0", f".data TX0 {tx0}", f".data TX1 {tx1}", high, wait]
    if count:
        lines.extend(["train: "+low, wait, high, f"AT clocks={period-2}", f"REPEAT count={5*count} no=train"])
    for slot in range(2):
        lines.extend([low, wait])
        for bit in range(8):
            lines.extend([f"SEND out=0 bit={bit} slot={slot} od=0", wait])
        lines.extend([high, wait])
    text = "\n".join([*lines, "HALT"])+"\n"
    return Program(text, assembler.assemble(text), dict(training=count, period=period, tx0=tx0, tx1=tx1))
