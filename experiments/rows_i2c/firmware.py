# SPDX-License-Identifier: Apache-2.0
"""Build fixed B1 write, read and repeated-START controller images."""
from __future__ import annotations

import argparse
from functools import cache
from pathlib import Path

from experiments.resident_io.traces import check
from experiments.timed_rows import assembler

KINDS = ("write", "read", "write_read")
MUTATIONS = ("", "active-high", "cleanup-holds-sda", "late-input-accepted", "early-timeout",
             "wrong-order", "mark-only", "no-commit", "wrong-repeat", "short-cycle")


def payloads(kind, address, byte):
    check(kind in KINDS and type(address) is int and 8 <= address < 120 and
          type(byte) is int and 0 <= byte < 256, "invalid transaction")
    return {"TX0": 2*address+int(kind == "read"), "TX1": byte}


def source(kind, *, address=0x52, byte=0x96, mutation="", offset=-1):
    """The receive offset is relative to the falling SCL edge, in clocks."""
    data = payloads(kind, address, byte)
    check(mutation in MUTATIONS and type(offset) is int and offset in (-1, 1, 2, 3),
          "unknown control")
    tail = 80 + (mutation == "late-input-accepted") - (mutation == "early-timeout")
    high = 237 - (mutation == "short-cycle")
    lines = [".target rows255-b1", ".idle 3", *(f".data {key} {value}" for key, value in data.items())]
    low = "PIN out=0 mode=low"
    free = "PIN out=1 mode=release"
    pull = "PIN out=1 mode=low"

    def rise(name, spent):
        # Budget from the last falling edge. The first wait includes
        # the clock immediately after release. A high on either expiry
        # goes to the same high-period delay without any extra cycle.
        lines.extend([f"AT clocks={259-spent}", "PIN out=0 mode=release",
                      f"UNTIL pin=0 level=1 clocks=49920 yes={name}_high",
                      f"UNTIL pin=0 level=1 clocks={tail} no=timeout", f"{name}_high:"])

    def pulse(name, spent, *, ack=False):
        rise(name, spent)
        lines.extend([f"AT clocks={high}", low+(" pin=1 yes=nack" if ack else "")])

    def send(name, slot, bits, spent=0):
        for bit in bits:
            od = int(not (mutation == "active-high" and slot == 0 and bit == 7))
            lines.append(f"SEND out=1 bit={bit} slot={slot} od={od}")
            pulse(f"{name}_{bit}", spent+1)
            spent = 0
        lines.append(free)
        pulse(name+"_ack", 1, ack=True)

    def receive(spent=0):
        for bit in range(7, -1, -1):
            rise(f"rx_{bit}", spent)
            lane = 7-bit if mutation == "wrong-order" else bit
            commit = int(bit == 0 and mutation != "no-commit")
            take = f"TAKE rx=1 bit={lane} commit={commit}"
            if offset == -1:
                lines.extend([f"AT clocks={high-1}", take, low])
                spent = 0
            else:
                lines.extend([f"AT clocks={high}", low])
                if offset > 1:
                    lines.append(f"AT clocks={offset-1}")
                lines.append(take)
                spent = offset
        lines.append(free)
        pulse("final_nack", spent+1)

    lines.extend(["PORT oe=28 value=0", "AT clocks=234", pull, "AT clocks=199", low])
    if kind == "write_read":
        # The seven address bits, R/W clock and ACK are shared. Scratch
        # runs 0 -> 1 -> 2 -> 0 -> 0 across both passes. No TAKE yet.
        lines.append("address:")
        for bit in range(7, 0, -1):
            od = int(not (mutation == "active-high" and bit == 7))
            lines.append(f"SEND out=1 bit={bit} slot=0 od={od}")
            pulse(f"address_{bit}", 1)
        count = 1 if mutation == "wrong-repeat" else 3
        lines.extend([f"REPEAT count={count} yes=read_bit", pull+" to=rw",
                      "read_bit: "+free, "rw:"])
        pulse("rw", 2)
        lines.append(free)
        pulse("address_ack", 1, ack=True)
        lines.append("REPEAT count=1 yes=reading")
        send("data", 1, range(7, -1, -1), 1)
        lines.append(free)
        rise("restart", 1)
        lines.extend(["AT clocks=235", pull, "AT clocks=199", low+" to=address", "reading:"])
        receive(1)
    else:
        send("address", 0, range(7, -1, -1))
        if kind == "write":
            send("data", 1, range(7, -1, -1))
        else:
            receive()

    # Scratch is free once the byte is committed. Carry the outcome
    # through one shared STOP. TIMEOUT bypasses STOP on a stuck bus.
    terminal = ("MARK mask=12" if mutation == "mark-only" else
                f"PORT oe={30 if mutation == 'cleanup-holds-sda' else 28} value=12")
    lines.extend(["LITERAL value=0 to=stop", "nack: LITERAL value=1", "stop: "+pull])
    rise("stop", 2)
    lines.extend(["AT clocks=199", free, "AT clocks=233", "REPEAT count=1 yes=ok",
                  "PORT oe=28 value=8 to=done", "ok: PORT oe=28 value=4 to=done",
                  "timeout: "+terminal, "done: HALT"])
    return "\n".join(lines)+"\n"


@cache
def image(kind, mutation="", offset=-1):
    data = assembler.assemble(source(kind, mutation=mutation, offset=offset))
    check(not data["warnings"] and data["interface_id"] == 0xb1, "unexpected image")
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=KINDS)
    cli.add_argument("--address", type=lambda n: int(n, 0), default=0x52)
    cli.add_argument("--byte", type=lambda n: int(n, 0), default=0x96)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    print(assembler.write(args.out, source(args.kind, address=args.address, byte=args.byte)))
