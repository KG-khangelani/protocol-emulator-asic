# SPDX-License-Identifier: Apache-2.0
"""Route or prove the frozen B1 timed-row system on the E0119 floorplan."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from types import SimpleNamespace

from experiments.dense_route import proof, route as dense
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import sha
from experiments.timed_rows import rtl as rows

KEY = "b1"
VARIANT = sys.modules[__name__]
rtl = SimpleNamespace(IDS={KEY: rows.ID})
lint_command = dense.lint_command
ENGINE = "ceb4fa4fb815b2e9af0f9df8c67ed9ce2792d7f832c63a36899b87b4f8a43a99"
TOP = "055374a9b56308ef237b80943ad86b619e92046054be511fd5e9bac4f97e7119"
REPAIRS = {}


def identities(kind):
    check(kind == KEY and rows.ID == 0xb1, "wrong row interface")
    hashes = rows.identities()
    expected = {**dense.identities("seven"), "project.v": TOP, "m1_engine.v": ENGINE}
    check(hashes == expected, "B1 inputs changed")
    return hashes


def sources(kind):
    data = rows.sources()
    check({k: sha(v) for k, v in data.items()} == identities(kind), "changed B1 source generation")
    return data


def inventory(kind):
    """Count the 50 controller bits and all loader, data and synchronizer bits."""
    check(kind == KEY, "unknown row engine")
    fields = {
        32: "store.word_zero", 16: "engine.wait_left",
        8: ("engine.pc engine.gpio_value engine.gpio_oe engine.scratch engine.sampled_inputs "
            "input_sync.metastability_stage data_store.rx_result data_store.tx_payload "
            "data_store.tx_payload_alt initialized_count program_length store.read_address"),
        5: "program_bank", 2: "engine.state store.read_lane",
        1: "load_error program_ready store.read_present data_store.rx_valid",
    }
    names = {f"{field}[{i}]" if width > 1 else field for width, group in fields.items()
             for field in group.split() for i in range(width)}
    check(len(names) == 157, "incomplete B1 state inventory")
    return dict(paired=sorted(names), rtl_only=[], reset_zero=True, zero=dict(gate=[], gold=[]))


def plan(kind, name):
    check(kind == KEY, "wrong row route")
    if name == "plain":
        return None, None, 0
    check((kind, name) in REPAIRS, "unknown B1 repair")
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
