# SPDX-License-Identifier: Apache-2.0
"""Alternate the two digital observations over SE0 and the idle guard."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.resident_io.build import Program
from experiments.resident_io.traces import check
from experiments.token_reply.firmware import compile_endpoint as baseline, delay, expect, recognize, respond, wire
from tools.assembler import TARGET, assemble
from tools.production_sram import verify


def compile_endpoint(address, endpoint):
    original = baseline(address, endpoint)
    symbols = wire(9, address | (endpoint << 7))
    match = list(recognize(symbols))
    drain = match.index("drain:")
    release = list(respond())
    # Keep all J/K cells before the EOP. Start the SE0 loop one clock
    # before the old K observation. Replace six SE0 and two J words.
    start = drain - 8
    check(match[start:start+2] == [expect(0, 0), expect(1, 0)]
          and match[start+3:start+5] == match[start:start+2]
          and match[start+6:drain] == [expect(0, 0), expect(1, 0, limit=112, miss="reply")]
          and release[-3:] == ["SET mask=3 value=0 oe=0", expect(1, 0), "HALT"], "changed G20 epilogue")
    def duration(i):
        instruction = match[i]
        check(instruction.startswith("WAIT cycles="), "expected delay between cells")
        return 1 + int(instruction.split("=")[1])

    distance = 4 + duration(start+2) + duration(start+5)
    source = "\n".join([
        f".target {TARGET}", ".idle 2",
        *match[:start-1], delay(duration(start-1)-1),
        "LOOP count=18 end=se0_end", expect(0, 0), expect(1, 0),
        "se0_end:", delay(distance-36-1),
        "LOOP count=57 end=reply", expect(0, 0), expect(1, 1),
        *release[:-2], *match[drain:], "",
    ])
    image = assemble(source)
    check(len(image["words"]) == len(original.image["words"])-3, "unexpected program length")
    return Program(source, image, dict(original.params, se0_pairs=18, idle_pairs=57))


def programs():
    for value in range(2048):
        yield compile_endpoint(value & 127, value >> 7).image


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
