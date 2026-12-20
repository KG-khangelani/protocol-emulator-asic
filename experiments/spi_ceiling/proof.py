# SPDX-License-Identifier: Apache-2.0
"""Local control and observation lemmas for both decoders."""
from pathlib import Path
from experiments.resident_io.formal import run_sby
from experiments.four_op.proof import EXPOSE
from experiments.protocol_pack.run import ROOT, digest

HERE = Path(__file__).resolve().parent
STRICT = ROOT / "experiments/spi_aperture/strict.sv"


def rule(out, name, rtl, mode="prove", *, twin=False, mutant=False, step=None):
    job = out / (name+"-"+("twin" if twin else "wrong" if mutant else mode))
    job.mkdir()
    top = "strict" if twin else "schedule"
    source = STRICT if twin else HERE / "schedule.sv"
    flag = "-DTWIN" if twin else "-DREJECT_FAULT_EXCEPTION" if mutant else ""
    engine = "smtbmc bitwuzla" if mode == "prove" else "btor btormc"
    depth = 8 if mode == "cover" else 6
    spec = f"""[options]
mode {mode}
depth {depth}
vcd_sim on
timeout 840

[engines]
{engine}

[script]
read_verilog -formal -sv {rtl.name}
expose {EXPOSE}
read_verilog -formal -sv {flag} {source.name}
prep -top {top}
memory_map
opt -full

[files]
{rtl}
{source}
"""
    result = run_sby(job, spec, mode, engine, depth, failure=(top, step) if mutant else None,
                     covers=2 if mode == "cover" else 0)
    return dict(result, engine_sha256=digest(rtl))


def lemmas(out):
    out = out.resolve()
    data = {}
    for name, rtl in (("v1", ROOT / "src/m1_engine.v"), ("branch", out / "council.v")):
        data[name] = dict(transition=rule(out, name, rtl), inputs=rule(out, name, rtl, twin=True),
                          cover=rule(out, name, rtl, "cover"),
                          fault=rule(out, name, rtl, "bmc", mutant=True, step=4))
    return data
