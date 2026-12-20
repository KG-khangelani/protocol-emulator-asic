# SPDX-License-Identifier: Apache-2.0
"""Specialize a single od128 program to one digital USB IN token and NAK reply."""
from __future__ import annotations

import argparse
from itertools import groupby
from pathlib import Path

from experiments.resident_io.build import Program
from tools.assembler import TARGET, assemble
from tools.production_sram import verify


def bits(value, length):
    return [(value >> i) & 1 for i in range(length)]


def wire(pid, payload=None):
    """Compile-time reflected CRC, bit stuffing and line coding."""
    packet = bits(0x80, 8) + bits(pid | ((15 ^ pid) << 4), 8)
    if payload is not None:
        q = 31
        for bit in bits(payload, 11):
            packet.append(bit)
            q = (q >> 1) ^ (0x14 if bit != (q & 1) else 0)
        packet += bits(31 ^ q, 5)
    output = []
    ones, level = 0, 2
    for bit in packet:
        if not bit:
            level = 3 - level
        output.append(level)
        ones = ones + 1 if bit else 0
        if ones == 6:
            level = 3 - level
            output.append(level)
            ones = 0
    return output + [0, 0, 2]


def delay(ticks):
    if ticks < 1:
        raise ValueError("empty delay")
    return f"WAIT cycles={ticks-1}"


def expect(pin, level, *, limit=0, miss="drain"):
    return f"WAIT_PIN pin={pin} level={level} timeout={limit} on_timeout={miss}"


def recognize(symbols, *, original=False):
    """Check both pins in every cell. Reacquire the J to K edge of IN cell 15."""
    yield "armed:"
    yield expect(0, 1, limit=65535, miss="armed")
    yield delay(14)
    yield "LOOP count=3 end=tail"
    for n in [0, 1, *range(6, len(symbols))]:
        if n == 6:
            yield "tail:"
        symbol = symbols[n]
        yield expect(0, symbol & 1)
        if n < len(symbols)-1 or original:
            yield expect(1, symbol >> 1)
        if n == 14:
            yield expect(0, 1, limit=30)
            yield delay(15)
        elif n == len(symbols)-1:
            # The first guard tick checks the high J bit too. A low
            # anywhere in this window falls through to the idle search.
            yield expect(1, 0, limit=111 if original else 112, miss="reply")
        else:
            if n < 6:
                interval = 33 + n
            else:
                # 217 + 266 = 483, 2 checks, then reacquire at tick 485.
                i = n - (6 if n < 15 else 15)
                interval = 33 + int(i % 3 == (2 if n < 15 else 1))
            yield delay(interval-2)
    # A clean packet cannot have 246 consecutive J samples. Repeatedly
    # check for a long idle before searching for the next synchronization.
    yield "drain:"
    if not original:
        # Without tracking the start of J, a K to J transition can align
        # with the second instruction below and halt on a valid packet.
        yield expect(1, 1, limit=65535)
    yield expect(1, 0, limit=245, miss="armed")
    yield expect(1, 1, miss="drain")
    yield "HALT"


def respond():
    """Run-length encode the output and reuse one SYNC loop."""
    yield "reply:"
    yield "LOOP count=3 end=pid_tail"
    for value, ticks in ((1, 33), (2, 34)):
        yield f"SET mask=3 value={value} oe=3"
        yield delay(ticks-1)
    yield "pid_tail:"
    n, last = 6, 201
    for symbol, run in groupby(wire(0xA)[6:]):
        n += len(list(run))
        end = (100*n+1)//3
        yield f"SET mask=3 value={symbol} oe=3"
        yield delay(end-last-1)
        last = end
    yield "SET mask=3 value=0 oe=0"
    yield expect(1, 0, miss="drain")
    yield "HALT"


def compile_endpoint(address, endpoint, *, original=False):
    if type(address) is not int or not 0 <= address <= 127:
        raise ValueError("address must be an unsigned seven-bit number")
    if type(endpoint) is not int or not 0 <= endpoint <= 15:
        raise ValueError("endpoint must be an unsigned four-bit number")
    symbols = wire(9, address | (endpoint << 7))
    source = "\n".join([f".target {TARGET}", ".idle 2", *recognize(symbols, original=original), *respond(), ""])
    return Program(source, assemble(source), dict(address=address, endpoint=endpoint, policy="NAK",
                                                 input_cells=len(symbols), output_cells=19))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--address", type=int, required=True)
    cli.add_argument("--endpoint", type=int, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    verify()
    image = compile_endpoint(args.address, args.endpoint)
    image.write(args.out)
    print(image.summary())
