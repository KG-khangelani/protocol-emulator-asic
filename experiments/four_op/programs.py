# SPDX-License-Identifier: Apache-2.0
"""Four existing operation classes. No changes to their encodings or behavior."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.resident_io.build import Program, write_examples
from experiments.resident_io.firmware import event_profile, event_source
from tools.assembler import TARGET, assemble
from tools.production_sram import verify

ALLOWED = frozenset(("SET", "WAIT_PIN", "SHIFT_STEP", "HALT"))


def wrap(source, **params):
    image = assemble(source)
    if any(i["opcode"] not in ALLOWED for i in image["instructions"]):
        raise ValueError("unsupported operation in four-class experiment")
    return Program(source, image, params)


def spi(*, half=15, slack=1):
    """Timed low/high dwell which observes deassertion on *every* dwell tick."""
    if type(half) is not int or type(slack) is not int or not 7 <= half <= 91 or slack not in (0, 1):
        raise ValueError("expected a half period of 7..91 and tolerance of 0 or 1")
    idle = "WAIT_PIN pin=2 level=0 timeout=0 on_timeout=select_idle"
    lines = [f".target {TARGET}", ".idle 4", ".data TX0 0xa5",
             "select_idle:", "SET mask=56 value=0 oe=48",
             "WAIT_PIN pin=2 level=0 timeout=80 on_timeout=stall"]
    for _ in range(8):
        for old in (0, 1):
            # At +1 check CS. At +2 of a low phase drive and sample.
            # Through half-3 continuously watch CS and skip the cleanup
            # branch if it stays low. The skip cannot execute inside a LOOP.
            lines.append(idle)
            if not old:
                lines.append("SHIFT_STEP tx=3 rx=1 order=msb payload=TX0")
            lines.extend([
                f"WAIT_PIN pin=2 level=1 timeout={half-6+old} on_timeout=skip",
                idle,
                f"WAIT_PIN pin=0 level={old} timeout=0 on_timeout=late",
                idle,
                f"WAIT_PIN pin=0 level={1-old} timeout={slack} on_timeout=late",
            ])
    lines.extend([idle, "SET mask=8 value=0 oe=0", "WAIT_PIN pin=2 level=1 timeout=80 on_timeout=stall",
                  "SET mask=48 value=16 oe=48", "HALT", "late:", idle,
                  "stall:", "SET mask=56 value=32 oe=48", "HALT"])
    return wrap("\n".join(lines)+"\n", kind="spi", ticks=[half, half+slack])


def event(name):
    lines = []
    for line in event_source(event_profile(name)).splitlines():
        if line.startswith("WAIT cycles="):
            lines.extend(["SET mask=0 value=0 oe=0"] * (int(line.split("=")[1])+1))
        else:
            lines.append(line)
    return wrap("\n".join(lines)+"\n", kind="event", name=name)


def uart(period=434, *, original=False):
    """The unused UART receive input is externally held high throughout the run."""
    if type(period) is not int or not 4 <= period <= 65537:
        raise ValueError("expected an integer period of 4..65537")
    lines = [f".target {TARGET}", ".idle 2", ".data TX0 0x96", ".data TX1 0x3c"]

    def emit(action):
        fault = ("WAIT_PIN pin=1 level=1 timeout=0 on_timeout=error" if original
                 else "SET mask=16 value=16 oe=16")
        lines.extend([action, f"WAIT_PIN pin=1 level=0 timeout={period-2} on_timeout=skip",
                      fault])

    emit("SET mask=1 value=1 oe=1")
    for slot in (0, 1):
        emit("SET mask=1 value=0 oe=1")
        for _ in range(8):
            emit(f"SHIFT_STEP tx=0 rx=1 order=lsb payload=TX{slot}")
        emit("SET mask=1 value=1 oe=1")
    lines.extend(["SET mask=1 value=0 oe=0", "HALT"])
    if original:
        lines.extend(["error:", "SET mask=17 value=16 oe=16", "HALT"])
    return wrap("\n".join(lines)+"\n", kind="uart", period=period, idle_rx=1, original=original)


def examples():
    return {"spi": spi(), "detector": event("detector"), "feed": event("feed_fixture"), "uart": uart()}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    verify()
    write_examples(args.out, examples())
