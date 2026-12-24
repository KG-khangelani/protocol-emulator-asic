# SPDX-License-Identifier: Apache-2.0
"""Check local timing and feedback rules on the actual sync and engine RTL."""
from pathlib import Path

from experiments.protocol_pack.run import ROOT
from experiments.subset_frontier.proof import task

HERE = Path(__file__).resolve().parent


def run(out):
    """Run induction, reachability and an intentionally incorrect deadline rule."""
    options = dict(top="rules", modules=[ROOT / "src/m1_input_sync.v"], files=[HERE / "rules.sv"])
    return dict(
        rules=task(out, "arrival-rules", depth=5, **options),
        cover=task(out, "arrival-cover", flag="-DWITNESSES", mode="cover", depth=12,
                   covers=5, **options),
        mutant=task(out, "arrival-mutant", flag="-DBAD_DEADLINE", mode="bmc", depth=8,
                    failure=("rules", 4), **options),
    )
