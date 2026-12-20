# SPDX-License-Identifier: Apache-2.0
"""Construct isolated A1 and A2 top levels. Never modify a production input."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from experiments.isa_pareto.run_pareto import make_variant_engine, replace_once
from experiments.protocol_pack.run import ROOT, fresh_output
from experiments.resident_io.traces import check
from tools.production_sram import verify

HERE = Path(__file__).resolve().parent
IDS = {"full": 0xa1, "seven": 0xa2}
KEY = "minimal_complete_7op"
OLD = ROOT / "evidence/E0072-isa-pareto-ablation/pareto_report.json"
NAMES = ("project.v", "m1_engine.v", "m1_input_sync.v", "m1_data_store.v", "m1_program_store.v")


def top(text, kind):
    """Keep the existing bus and engine reset paths. Widen bank and expose loader state."""
    text = replace_once(text, "wire [3:0] program_bank;",
                        "wire [4:0] program_bank;\n    wire [7:0] initialized_count;\n"
                        "    wire load_error;", "bank")
    check(text.count("{4'd0, program_bank}") == text.count("8'h22") == 2, "changed ABI")
    text = text.replace("{4'd0, program_bank}", "{3'd0, program_bank}")
    text = text.replace("8'h22", f"8'h{IDS[kind]:02x}")
    text = replace_once(text, " : register_data_out_raw;",
                        " :\n                               (byte_address == 5'd8) ? initialized_count :\n"
                        "                               (byte_address == 5'd9) ? {7'd0, load_error} : register_data_out_raw;",
                        "readback")
    text = replace_once(text, ".program_bank(program_bank),",
                        ".program_bank(program_bank),\n        .initialized_count(initialized_count), "
                        ".load_error(load_error),", "connect")
    return replace_once(text, "                default: assert (uo_out == 8'b0);",
                        "                5'd8: assert (uo_out == initialized_count);\n"
                        "                5'd9: assert (uo_out == {7'd0, load_error});\n"
                        "                default: assert (uo_out == 8'b0);", "formal readback")


def sources(kind="full"):
    check(kind in IDS, "unknown isolated core")
    lock = verify()
    data = {name: (ROOT / "src" / name).read_bytes() for name in NAMES}
    if kind == "seven":
        text = make_variant_engine(data["m1_engine.v"].decode("ascii"), KEY)
        data["m1_engine.v"] = text.encode("ascii")
        engine_id = json.loads(OLD.read_bytes())["variants"][KEY]["m1_engine_sha256"]
        check(sha256(data["m1_engine.v"]).hexdigest() == engine_id, "E0072 engine drift")
    data["project.v"] = top(data["project.v"].decode("ascii"), kind).encode("ascii")
    data["m1_program_store.v"] = (HERE / "store.v").read_bytes()
    check(verify() == lock, "changed production inputs")
    return data


def identities(kind="full"):
    return {k: sha256(v).hexdigest() for k, v in sources(kind).items()}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--kind", choices=tuple(IDS), required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    folder = fresh_output(args.out)
    for filename, raw in sources(args.kind).items():
        (folder / filename).write_bytes(raw)
    print(json.dumps(identities(args.kind), sort_keys=True))
