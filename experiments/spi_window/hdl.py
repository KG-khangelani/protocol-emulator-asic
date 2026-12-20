# SPDX-License-Identifier: Apache-2.0
"""Use the unchanged E0072 and E0108 engine generators and hash-checked gate files."""
from __future__ import annotations

import json

from experiments.isa_pareto.run_pareto import make_variant_engine
from experiments.protocol_pack.run import ROOT, digest, run_cmd
from experiments.resident_io.traces import check
from experiments.spi_aperture.run import BENCH, replay
from experiments.token_stream.hdl import compile_system
from experiments.trimmed.engine import engine

OLD = ROOT / "evidence/E0072-isa-pareto-ablation/pareto_report.json"
REPAIR = ROOT / "evidence/E0096-repaired-routes/result.json"
TRIM = ROOT / "evidence/E0108-constant-state/result.json"
KEY = "council_non_abort_waitpin"


def cores(out, production):
    variant = make_variant_engine((ROOT / "src/m1_engine.v").read_text(encoding="ascii"), KEY)
    extended = json.loads(OLD.read_bytes())["variants"][KEY]["m1_engine_sha256"]
    records = {}
    for label, path, name in (("extension", REPAIR, "extended"), ("four", TRIM, "four-address")):
        data = json.loads(path.read_bytes())
        row = data["routes"][name]
        check(data["production"] == production and row["quality"]["status"] == "PASS_MEASURED_CHECKS",
              "changed route conditions "+label)
        check(row["variant"] == (KEY if label == "extension" else "four"), "route identity "+label)
        records[label] = dict(engine=extended if label == "extension" else row["engine_sha256"],
                              netlist=row["files"]["nl_v"])
    for label, file, code in (("extension", "council.v", variant.encode("ascii")),
                              ("four", "trimmed.v", engine("four"))):
        (out / file).write_bytes(code)
        check(digest(out / file) == records[label]["engine"], "engine identity "+label)
    return records


def build(out, pdk, production, extended, four, records):
    info = compile_system(out, production, pdk, None, BENCH, "resident_pins")
    common = ["-DFUNCTIONAL", "-DSYNTHESIS", f"-I{ROOT/'src'}"]
    common += [str(out / "models" / name) for name in sorted(production["model_sha256"])]
    libs = [str(pdk.resolve() / "ihp-sg13cmos5l/libs.ref" / name) for name in info["cells"]]
    for label, file, path in (("extension", "council.v", extended), ("four", "trimmed.v", four)):
        path = path.resolve()
        check(digest(path) == records[label]["netlist"], "wrong netlist "+label)
        rtl = [str(out / file if k == "m1_engine.v" else ROOT / "src" / k)
               for k in sorted(production["source_sha256"])]
        for key, sources in ((label, rtl), (label+"_gates", ["-DSIM", *libs, str(path)])):
            run_cmd(["iverilog", "-g2012", "-s", "resident_pins", "-o", str(out / key),
                     *common, *sources, str(BENCH)], out, "compile-"+key, 180)
        check(digest(path) == records[label]["netlist"], "changed while compiling "+label)
    return dict(info, alternatives=records)


def play(out, traces, extended):
    normal = {k: v for k, v in traces.items() if k not in extended}
    extra = {k: traces[k] for k in extended}
    subset = {k: traces[k] for k in ("exact", "four")}
    result = {}
    for keys, group in ((("icarus", "verilated", "gates"), normal),
                        (("extension", "extension_gates"), extra),
                        (("four", "four_gates"), subset)):
        for key in keys:
            result[key] = replay(out, key, group)
    return result
