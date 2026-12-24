# SPDX-License-Identifier: Apache-2.0
"""Generate load-ready Manchester or complete Ethernet digital examples."""
from __future__ import annotations

import argparse
from pathlib import Path

from tools.production_sram import verify
from .frame import compile_frame, LOCAL
from .pipeline import compile_byte


def byte(s):
    value = int(s, 0)
    if not 0 <= value <= 255:
        raise argparse.ArgumentTypeError("expected one byte")
    return value


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    choices = cli.add_subparsers(dest="command", required=True)
    packet = choices.add_parser("frame")
    inputs = packet.add_mutually_exclusive_group()
    inputs.add_argument("--fill", type=byte, default=0x55)
    inputs.add_argument("--hex", help="46 payload octets in hexadecimal")
    packet.add_argument("--source", type=bytes.fromhex, default=LOCAL, help="locally administered source MAC in hex")
    packet.add_argument("--strategy", choices=("gpio", "rotate", "search"), default="gpio")
    single = choices.add_parser("byte")
    single.add_argument("--tx0", type=byte, default=0xa5)
    single.add_argument("--ethernet", action="store_true")
    args = cli.parse_args(argv)
    verify()
    try:
        if args.command == "byte":
            program = compile_byte(ethernet=args.ethernet, payload=args.tx0)
        else:
            payload = bytes([args.fill])*46 if args.hex is None else bytes.fromhex(args.hex)
            program = compile_frame(payload, source=args.source,
                                    bursts=args.strategy == "rotate", search=args.strategy == "search")
        program.write(args.out)
    except (ValueError, FileExistsError) as error:
        cli.error(str(error))
    print(program.summary())


if __name__ == "__main__":
    main()
