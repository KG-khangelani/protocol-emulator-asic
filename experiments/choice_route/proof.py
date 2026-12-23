# SPDX-License-Identifier: Apache-2.0
"""Run E0119's two logic checks and SRAM dependence controls on the exact A3 netlist."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.dense_route import proof
from . import endpoint, route


def run(folder, destination):
    proof.run(folder, destination, variant=route)
    for index in endpoint.CASES:
        endpoint.run(route.literal(destination), index)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    run(args.folder, args.out)
