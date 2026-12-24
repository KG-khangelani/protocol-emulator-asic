# SPDX-License-Identifier: Apache-2.0
"""Place, route or formally compare the 157-bit B2 forwarding system."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from types import SimpleNamespace

from experiments.dense_route import proof, route as dense
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import sha
from experiments.rows_route import route as b1
from experiments.staged_rows import rtl as staged

KEY = "b2"
VARIANT = sys.modules[__name__]
rtl = SimpleNamespace(IDS={KEY: staged.ID})
lint_command = dense.lint_command
CHANGED = {
    "project.v": "3eec4e3d6ffa97713d7c929874de27f80d7074f2326e904a3f1c6df85b8ee3e3",
    "m1_engine.v": "81be97a67b3466e7e5969bcb0cbed391d694540afaf0df8baaad039a7464db6e",
    "m1_data_store.v": "d636033115831f9d7388a5505c431e7455489a20072af373eab0a4cd309817ea",
}
# The B2 mapper exposes an inverter on host selector bit 5. Bits 6 and 7
# have no inverter reachable through buffers alone in this mapping.
CONTROL_PIN = "ui_in[5]"
REPAIRS = {(KEY, "men"): dense.isolate([(223.28, 436.05, 4, "store.program_memory/A_MEN")])}


def identities(kind):
    check(kind == KEY and staged.ID == 0xb2, "wrong forwarding experiment")
    hashes = staged.identities()
    check(hashes == {**b1.identities(b1.KEY), **CHANGED}, "changed B2 inputs")
    return hashes


def sources(kind):
    rtl_files = staged.sources()
    check({k: sha(v) for k, v in rtl_files.items()} == identities(kind), "unexpected generated source")
    return rtl_files


def inventory(kind):
    check(kind == KEY, "wrong forwarding engine")
    # Synthesis names the existing scratch Qs for their new data-store input.
    # Use that alias on both sides and require a separate Q for each TX bit.
    relation = b1.inventory(b1.KEY)
    aliases = {f"engine.scratch[{i}]": f"data_store.stage_byte[{i}]" for i in range(8)}
    relation["paired"] = sorted(aliases.get(n, n) for n in relation["paired"])
    check(len(set(relation["paired"])) == 157 and set(aliases.values()) <= set(relation["paired"]),
          "unmatched scratch aliases")
    return relation


def plan(kind, name):
    check(kind == KEY, "wrong B2 design")
    if name == "plain":
        return None, None, 0
    check((kind, name) in REPAIRS, "unknown B2 repair")
    commands, lines = REPAIRS[kind, name]
    template = Path(dense.flow.__file__).with_name("rebalance.tcl").read_text(encoding="utf-8")
    check(template.count("# PLAN") == 1, "changed repair template")
    return template.replace("# PLAN", commands), dense.plugin(), len(lines)


def design(folder):
    return dense.design(folder, variant=VARIANT)


def check_sources(folder):
    return dense.check_sources(folder, variant=VARIANT)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--plan", default="plain")
    mode.add_argument("--proof", type=Path)
    args = cli.parse_args()
    if args.proof:
        proof.run(args.proof, args.out, variant=VARIANT)
    else:
        dense.run(KEY, args.out, args.plan, variant=VARIANT)
