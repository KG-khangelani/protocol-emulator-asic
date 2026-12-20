# SPDX-License-Identifier: Apache-2.0
"""Stage one disposable five-operation E0072 derivative in the E0096 flow."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import shutil

from experiments.protocol_pack.run import digest
from experiments.resident_io.traces import check
from experiments.routed_pareto import run_routed_pareto as flow
from experiments.routed_pareto.audit_routes import E92, load
from experiments.routed_pareto.close import run_flow
from experiments.routed_pareto.route_records import unpack
from tools.production_sram import verify
from .engine import engine

NAME = "hold5"


def identity_for(key=NAME):
    check(key == NAME, "unknown held design")
    return sha256(engine()).hexdigest()


def plan(key, name):
    """Use only the nine native buffers on this layout."""
    check(key == NAME and name == "plain", "unrecognized held plan")
    return None, None, 0


def stage(out):
    lock = verify()
    root = flow.resolve_work_root(out)
    root.mkdir(parents=True, exist_ok=False)
    seed = root / "setup/no_phase"
    script = flow.stage_variant("no_phase", seed)
    folder = root / NAME
    shutil.copytree(seed, folder)
    src = folder / "src"
    (src / "m1_engine.v").write_bytes(engine())
    check(digest(src / "m1_engine.v") == identity_for(), "staged engine mismatch")
    expected = unpack(E92 / "original.json.gz")["config"]
    check(load(src / "config_routed.json") == expected, "unmatched flow config")
    old_path = seed.relative_to(flow.ROOT).as_posix()
    new_path = folder.relative_to(flow.ROOT).as_posix()
    runner = folder / script.name
    code = script.read_text(encoding="utf-8")
    check(code.count(old_path) == 1, "unexpected runner")
    runner.write_bytes(code.replace(old_path, new_path).encode())
    check(lock == verify(), "production drift")
    return folder, runner, lock


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    design, launcher, production = stage(args.out)
    print("Staged", design, identity_for())
    run_flow(design, launcher, production)
