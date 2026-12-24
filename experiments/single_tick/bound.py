# SPDX-License-Identifier: Apache-2.0
"""Check the control-flow premise of the two-copy exclusion on the RTL."""
from pathlib import Path

from experiments.subset_frontier.proof import task

HERE = Path(__file__).resolve().parent


def run(out):
    args = dict(top="successors", files=[HERE / "successors.sv"])
    return dict(
        fanout=task(out, "edges", depth=5, **args),
        cover=task(out, "edges-cover", flag="-DEXAMPLES", mode="cover", depth=10, covers=4, **args),
        control=task(out, "edges-control", flag="-DOMIT_TIMEOUT_EDGE", mode="bmc", depth=6,
                     failure=("successors", 2), **args))
