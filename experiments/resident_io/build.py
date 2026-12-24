# SPDX-License-Identifier: Apache-2.0
"""Build loadable 0x22 firmware for resident events, serial decisions or Mode-0 SPI."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import NamedTuple

from tools.assembler import CAPACITY, artifacts, assemble, json_bytes, load_plan
from tools.event_program import unique
from .certificates import verify_binary
from .firmware import event_profile, event_source, spi_source
from .serial import majority_table, parity_table, serial_program


class Program(NamedTuple):
    source: str
    image: dict
    params: dict

    def summary(self):
        words = len(self.image["words"])
        return dict(words=words, free=CAPACITY - words, load_edges=len(load_plan(self.image)["steps"]),
                    binary_sha256=self.image["binary_sha256"], source_sha256=self.image["source_sha256"])

    def write(self, out: Path):
        files = dict(artifacts(self.image))
        files.update({"program.asm": self.source.encode("utf-8"),
                      "parameters.json": json_bytes(self.params), "cost.json": json_bytes(self.summary())})
        out.mkdir(parents=True, exist_ok=False)
        for name, data in files.items():
            (out / name).write_bytes(data)


def event(profile: dict) -> Program:
    source = event_source(profile)
    return Program(source, assemble(source), dict(kind="event", profile=profile))


def spi(min_half=15, slack=1, reply=0xa5) -> Program:
    if type(reply) is not int or not 0 <= reply <= 255:
        raise ValueError("TX0 must be a byte")
    source = spi_source(min_half, slack).replace(".data TX0 0xa5", f".data TX0 {reply:#04x}")
    return Program(source, assemble(source),
                   dict(kind="spi", half_ticks=[min_half, min_half+slack], tx0=reply))


def population(bits: int, ones) -> tuple:
    if type(bits) is not int or not 1 <= bits <= 9:
        raise ValueError("provide --bits in 1..9 for a population-count predicate")
    if any(type(x) is not int or not 0 <= x <= bits for x in ones):
        raise ValueError(f"population counts must be in 0..{bits}")
    return tuple(int(bin(x).count("1") in ones) for x in range(1 << bits))


def serial(table: tuple, period: int = 16) -> Program:
    source, image, cost = serial_program(table, period)
    verify_binary(table, period, image, cost)
    return Program(source, image, dict(kind="serial", table=list(table), period=period, certificate=cost))


TUNINGS = (12, 24, 49)


def examples() -> dict[str, Program]:
    return {
        "detector": event(event_profile("detector")),
        "feed": event(event_profile("feed_fixture")),
        "spi": spi(),
        **{f"spi_{t}": spi(t) for t in TUNINGS},
        "parity": serial(parity_table()),
        "parity_434": serial(parity_table(), 434),
        "majority": serial(majority_table()),
        "population_931": serial(population(9, [0, 1, 5, 7, 8, 9])),
    }


def write_examples(out: Path, programs: dict[str, Program]):
    out.mkdir(parents=True, exist_ok=False)
    for name, program in programs.items():
        program.write(out / name)
    (out / "index.json").write_bytes(json_bytes({k: p.summary() for k, p in programs.items()}))


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", type=Path, required=True, help="new directory")
    modes.add_parser("examples", parents=[common], help="build the entire replay set")
    events = modes.add_parser("event", parents=[common])
    events.add_argument("profile", type=Path, help="event-program-v1 JSON with a quiet root miss")
    target = modes.add_parser("spi", parents=[common])
    target.add_argument("--min-half", type=int, default=15)
    target.add_argument("--slack", type=int, default=1)
    target.add_argument("--tx0", type=lambda n: int(n, 0), default=0xa5)
    classifier = modes.add_parser("serial", parents=[common])
    classifier.add_argument("--period", type=int, default=16)
    classifier.add_argument("--bits", type=int)
    how = classifier.add_mutually_exclusive_group(required=True)
    how.add_argument("--ones", type=int, nargs="+", help="accepted population counts, requires --bits")
    how.add_argument("--table", type=Path, help="JSON array of zeros and ones in integer symbol order")
    args = cli.parse_args(argv)
    try:
        if args.mode == "examples":
            write_examples(args.out, examples())
            print(args.out / "index.json")
            return
        if args.mode == "event":
            program = event(json.loads(args.profile.read_bytes(), object_pairs_hook=unique))
        elif args.mode == "spi":
            program = spi(args.min_half, args.slack, args.tx0)
        else:
            if args.table is None:
                table = population(args.bits, args.ones)
            else:
                if args.bits is not None:
                    raise ValueError("--table determines its own bit count")
                raw = json.loads(args.table.read_bytes())
                if not isinstance(raw, list):
                    raise ValueError("expected a JSON array")
                table = tuple(raw)
            program = serial(table, args.period)
        program.write(args.out)
        print(json.dumps(program.summary(), indent=2))
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
