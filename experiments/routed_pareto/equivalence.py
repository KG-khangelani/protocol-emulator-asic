# SPDX-License-Identifier: Apache-2.0
"""Run the E0077 Yosys comparison and an inverter substitution on an isolated route."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from experiments.formal_eqy import run_eqy as eq
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify
from .run_routed_pareto import STATIC_SRC_FILES, resolve_variant_dir

TOP = "tt_um_khangelani_protocol_emulator"


def verify_logic(folder: Path, out: Path):
    folder = resolve_variant_dir(folder.name, folder)
    # E0077 embeds internal paths in a Yosys script.
    for path in (folder, out.resolve()):
        if not re.fullmatch(r"[A-Za-z0-9_./-]+", path.relative_to(ROOT).as_posix()):
            raise ValueError("unsupported path in equivalence script")
    src = folder / "src"
    before = verify()
    mapped = json.loads((ROOT / "evidence/E0072-isa-pareto-ablation/pareto_report.json").read_bytes())
    sha = mapped["variants"][folder.name]["m1_engine_sha256"]
    check(digest(src / "m1_engine.v") == sha, "unexpected engine")
    for name in STATIC_SRC_FILES:
        check(digest(src / name) == digest(ROOT / "src" / name), f"changed source {name}")
    out = fresh_output(out)
    nl = src / f"runs/routed/final/nl/{TOP}.nl.v"
    mutant = out / "mutant.v"
    change = eq.make_single_gate_mutant(nl, mutant)
    cells = out / "cells.v"
    library = eq.generate_formal_stdcell_lib(eq.extract_used_cells([nl, mutant]), cells)
    inputs = [src / name for name in ("project.v", "m1_engine.v", "m1_program_store.v",
                                       "m1_data_store.v", "m1_input_sync.v")]
    if any(path.resolve() != path for path in [nl, *inputs]):
        raise ValueError("expected staged regular files")

    def compare(name, net, positive):
        result = eq.run_yosys_equiv(name, inputs, net, cells, out, expect_pass=positive)
        proven = result["equiv_cells_proven"]
        missing = result["equiv_cells_unproven"]
        check(type(proven) is int and proven > 0 and type(missing) is int
              and proven + missing == result["equiv_cells_total"], "no equivalence tally")
        check((result["rc"] == 0 and missing == 0) if positive else
              (result["rc"] != 0 and missing > 0), "expected measurable mismatch")
        result.pop("runtime_s")
        return result

    summary = dict(engine_sha256=sha, model_sha256=digest(cells), cell_types=len(library),
                   actual=compare("routed", nl, True), control=compare("mutant", mutant, False),
                   mutation=change)
    check(before == verify(), "production changed during proof")
    (out / "equivalence.json").write_bytes(json_bytes(summary))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="variant directory under build/routed_pareto")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    verify_logic(args.folder, args.out)
