# SPDX-License-Identifier: Apache-2.0
"""Variable half periods within a byte. Only v1 firmware can be exported."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from experiments.resident_io.build import Program
from experiments.resident_io.traces import check
from tools.assembler import SCHEMA, TARGET, assemble
from tools.production_sram import verify

GUARD = "WAIT_PIN pin=2 level=0 timeout=0 on_timeout=select_idle"
STEP = "SHIFT_STEP tx=3 rx=1 order=msb payload=TX0"
DRIVE = "DRIVE tx=3 rx=1 order=msb mask=0 value=0 payload=TX0"
SAMPLE = "SAMPLE tx=3 rx=1 order=msb delay=0"
OFF = "SET mask=8 value=0 oe=0"
HIGH = "WAIT_PIN pin=0 level=1 timeout=0 on_timeout=late"
LOW = "WAIT_PIN pin=0 level=0 timeout=0 on_timeout=late"
SKIP = "WAIT_PIN pin=0 level=1 timeout=0 on_timeout=skip"
LATE = ["late:", GUARD]
STALL = ["stall:", "SET mask=56 value=32 oe=48", "HALT"]


def begin(timeout=20, tx=0xa5):
    return [f".target {TARGET}", ".idle 4", f".data TX0 {tx:#04x}",
            "select_idle:", "SET mask=56 value=0 oe=48",
            f"WAIT_PIN pin=2 level=0 timeout={timeout} on_timeout=stall"]


def done(timeout=20):
    return [f"WAIT_PIN pin=2 level=1 timeout={timeout} on_timeout=stall",
            "SET mask=48 value=16 oe=48", "HALT"]


def repeat(label, count, *words):
    return [f"LOOP count={count} end={label}", *words, label+":"]


def dwell(ticks, *, release=False):
    """Watch CS for this many ticks. A timeout skips the cleanup word."""
    return [f"WAIT_PIN pin=2 level=1 timeout={ticks-1} on_timeout=skip",
            OFF if release else GUARD]


def four(tx=0xa5):
    """Eight half-period choices with SET, WAIT_PIN, SHIFT_STEP and HALT.

    A skipped dwell lands on its guard. When executed on a selected
    frame the dwell expires and skips that guard. On a real abort
    at a two-tick SCK probe, the next dwell must release immediately.
    """
    check(type(tx) is int and 0 <= tx < 256, "TX0 must be a byte")
    lines = [*begin(tx=tx), GUARD]
    for i in range(8):
        lines += [STEP, *dwell(18), HIGH.replace("timeout=0", "timeout=1")]
        if i == 7:
            for probe in range(5):
                lines += [*dwell(4, release=probe == 0), HIGH.replace("late", "finish")]
            break
        lines += [*dwell(4, release=True), SKIP, *dwell(6), SKIP, *dwell(8),
                  LOW.replace("timeout=0", "timeout=1"), GUARD]
    lines += [*LATE, *STALL, "finish:", OFF, *done()]
    source = "\n".join(lines)+"\n"
    image = assemble(source)
    check({k["opcode"] for k in image["instructions"]} == {"SET", "WAIT_PIN", "SHIFT_STEP", "HALT"},
          "four-class variant changed")
    return Program(source, image, dict(kind="spi-window", tx0=tx, half_ticks=[15, 22], classes=4))


def seven(tx=0xa5, *, initial=False):
    """A low clock skips the LOOP header. Its CS guard still executes once."""
    check(type(tx) is int and 0 <= tx < 256, "TX0 must be a byte")
    lines = [*begin(tx=tx), GUARD]
    for i in range(8):
        lines += [STEP, *repeat(f"high{i}", 17, GUARD), HIGH]
        if i == 7 and not initial:
            # Only here is the received byte already complete, so the
            # destructive jump on the last fall is safe.
            lines += repeat("exhausted", 10, GUARD, HIGH.replace("late", "finish"))
            break
        lines += repeat(f"first{i}", 3, GUARD)
        for n in (5, 7):
            lines += [SKIP, *repeat(f"guard{i}_{n}", n, GUARD)]
        lines += [LOW, GUARD]
    tail = ["finish:", OFF, *done()]
    lines += [*tail, *LATE, *STALL] if initial else [*LATE, *STALL, *tail]
    source = "\n".join(lines)+"\n"
    return Program(source, assemble(source), dict(kind="spi-window", tx0=tx, half_ticks=[15, 21],
                                                  control=initial))


def production(tx=0xa5, *, omitted=False):
    """Nine choices. Probe for the end of the bit at successive offsets.

    The slowest bit can finish 16 ticks after the fastest. Conditionally
    executing three one-word loops covers the spread. In blocks 2, 4
    and 6, a CS dwell replaces a counted loop. Its immediate release
    path buys a slot for the preceding low check at no extra cost.
    """
    check(type(tx) is int and 0 <= tx < 256, "TX0 must be a byte")
    lines = [*begin(tx=tx), GUARD]
    for i in range(8):
        lines.append(STEP)
        if i in (2, 4, 6) and not omitted:
            lines += ["WAIT_PIN pin=2 level=1 timeout=17 on_timeout=skip", OFF]
        else:
            lines += repeat(f"high{i}", 17 if i else 25, GUARD)
        lines += [HIGH.replace("timeout=0", "timeout=1") if i else HIGH, GUARD]
        if i == 7:
            lines += repeat("exhausted", 12, HIGH.replace("late", "finish"), GUARD)
            break
        if i and i % 2 == 0:
            lines.append(GUARD)
        counts = (5, 7) if not i else (4, 6, 7) if i % 2 else (3, 5, 7)
        for n in counts:
            lines += [SKIP, *repeat(f"guard{i}_{n}", n, GUARD)]
        if not i % 2:
            lines += [LOW, GUARD]
        else:
            lines.append(GUARD if omitted else LOW)
    lines += [*LATE, *STALL, "finish:", OFF, *done()]
    source = "\n".join(lines)+"\n"
    return Program(source, assemble(source), dict(kind="spi-window", tx0=tx, half_ticks=[15, 23],
                                                  control=omitted))


def experimental(lines):
    """Emit only a simulation image. A leading + marks an E0072 preserving jump."""
    locations = {i for i, line in enumerate(lines, 1) if "on_timeout=+" in line}
    raw = assemble("\n".join(lines).replace("on_timeout=+", "on_timeout=")+"\n")
    words = [int(w, 16) for w in raw["words"]]
    for inst in raw["instructions"]:
        if inst["line"] in locations:
            pc = inst["pc"]
            check(inst["opcode"] == "WAIT_PIN" and (words[pc] >> 24 & 3) == 1, "invalid patched jump")
            words[pc] |= 1 << 25
            locations.remove(inst["line"])
    check(not locations, "unused preserving target")
    binary = b"".join(w.to_bytes(4, "little") for w in words)
    return dict(schema=SCHEMA, interface_id=0x22, target=TARGET, idle_inputs=4,
                words=[f"{w:08x}" for w in words], payloads={"TX0": 0xa5, "TX1": 0},
                binary_sha256=hashlib.sha256(binary).hexdigest())


def polling(n=39, guards=2):
    """E0072 control and two microcode revisions. No new hardware."""
    check(guards in (0, 1, 2), "unknown guard layout")
    timeout = 20 if guards else 120
    lines = begin(timeout)
    for h in range(16):
        target = f"half{h+1}"
        clock = f"WAIT_PIN pin=0 level={h % 2} timeout=0 on_timeout=+{target}"
        lines.append(SAMPLE if h % 2 else DRIVE)
        if guards:
            lines.append(GUARD)
        lines += repeat(f"elapsed{h}", n, GUARD, clock)
        if guards == 2:
            lines.append(GUARD)
        lines += ["WAIT_PIN pin=2 level=1 timeout=0 on_timeout=stall", target+":"]
    result = experimental([*lines, OFF, *done(timeout), *STALL])
    if not guards and n == 32:
        check(result["binary_sha256"] == "7557fa5c31f003a72d243e5bc3dcde7d3fd44e3af50f6ad651a368b4b1eebfe4",
              "E0072 program changed")
    return result


def triple(*, unchecked=False):
    """E0072 only. All three legal edge times rejoin at the guard on edge+1."""
    # The first fall reuses a CS check from the first low interval.
    # On either entrance exactly one STEP has executed. This saves a
    # word for a real low-level check after the eighth fall.
    lines = begin()
    for i in range(8):
        lines += [f"bit{i}:", GUARD, STEP]
        if i:
            lines += [LOW.replace("late", "stall"),
                      "WAIT_PIN pin=2 level=1 timeout=10 on_timeout=skip", OFF]
        elif unchecked:
            lines += ["WAIT_PIN pin=2 level=1 timeout=11 on_timeout=skip", OFF]
        else:
            lines += ["WAIT_PIN pin=2 level=1 timeout=11 on_timeout=+rise_test", "first_guard:",
                      "WAIT_PIN pin=2 level=1 timeout=0 on_timeout=+bit1", OFF, "rise_test:"]
        lines += [LOW.replace("late", f"+rise{i}"), LOW.replace("late", "skip"), GUARD,
                  f"rise{i}:", GUARD, HIGH.replace("late", "stall"), *repeat(f"fall{i}", 11, GUARD)]
        if i or unchecked:
            lines += [HIGH.replace("late", f"+bit{i+1}"), SKIP, GUARD]
        else:
            lines += ["WAIT_PIN pin=0 level=0 timeout=1 on_timeout=+first_guard"]
    lines += ["bit8:", GUARD, OFF]
    if not unchecked:
        lines.append(LOW.replace("late", "stall"))
    return experimental([*lines, *done(), *STALL])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tx0", type=lambda s: int(s, 0), default=0xa5)
    cli.add_argument("--max-half", type=int, choices=(21, 22, 23), default=23)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    verify()
    program = {21: seven, 22: four, 23: production}[args.max_half](args.tx0)
    program.write(args.out)
    print(program.summary())
