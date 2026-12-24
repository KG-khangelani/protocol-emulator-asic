# SPDX-License-Identifier: Apache-2.0
"""Capture and re-evaluate an experimental route with the same rules as E0092."""
from __future__ import annotations

import gzip
import json
import re

from experiments.protocol_pack.run import ROOT, digest
from tools.assembler import json_bytes
from . import run_routed_pareto as flow
from .audit_routes import (CORNERS, E75, E92, FINAL, REFERENCE, assess, fanout_components,
                           load, require, sha)


def unpack(path):
    with gzip.open(path, "rb") as handle:
        raw = handle.read(512 * 1024 + 1)
    require(len(raw) <= 512 * 1024, "oversized capture")
    return json.loads(raw)


def save(path, record):
    body = json_bytes(record)
    with path.open("xb") as out:
        out.write(gzip.compress(body, mtime=0))


def capture(folder, engine, *, script=None, plugin=None):
    """Authenticate staged design files before accepting any measurements."""
    src = folder / "src"
    run = src / "runs/routed"
    require(digest(src / "m1_engine.v") == engine, "unexpected engine")
    for name in flow.STATIC_SRC_FILES:
        require(digest(src / name) == digest(ROOT / "src" / name), f"source drift {name}")
    for name in flow.PLUGIN_FILES:
        require(digest(folder / name) == digest(ROOT / name), f"plugin drift {name}")
    template = gzip.decompress(flow.TEMPLATE_DEF_GZ.read_bytes())
    require((folder / "tt_block_8x4_pgvdd.def").read_bytes() == template, "changed floorplan")

    def one(pattern):
        choices = list(run.glob(pattern))
        require(len(choices) == 1, f"expected one {pattern} in {run}")
        return choices[0].read_bytes().decode()

    data = dict(engine=engine, config=load(src / "config_routed.json"),
                files={key: digest(run / "final" / name) for key, name in FINAL.items()},
                metrics=one("final/metrics.json"), power={},
                reports={k: one(f"*-openroad-stapostpnr/{k}/checks.rpt") for k in CORNERS})
    for step in ("openroad-generatepdn", "project-checksrampower", "openroad-irdropreport"):
        log = one(f"*-{step}/{step}.log")
        data["power"][step] = [line for line in log.splitlines()
                               if "PSM-0040]" in line or "[ERROR PSM-0069]" in line]
    nl = one("final/" + FINAL["nl_v"])
    data["fanout"] = fanout_components(nl, data["reports"][CORNERS[0]])
    data["diodes"] = len(re.findall(r"^ +sg13cmos5l_antennanp ", nl, flags=re.M))
    data["buffers"] = []
    data["repair"] = {}
    if script is not None:
        for name, text in (("pin_buffers.tcl", script), ("pin_repair.py", plugin)):
            require((folder / name).read_bytes() == text.encode(), "repair drift " + name)
            data["repair"][name] = sha(text.encode())
        log = one("*-experiment-pinbuffers/experiment-pinbuffers.log")
        data["buffers"] = [line for line in log.splitlines() if line.startswith("RELIEF ")]
    else:
        require(not list(run.glob("*-experiment-pinbuffers")), "unexpected buffer step")
    return data


def assess_route(data, key, engine, *, baseline, count=0, script=None, plugin=None):
    cfg = unpack(E92 / (baseline + ".json.gz"))["config"]
    require(data["config"] == cfg, "unmatched experimental constraints")
    expected = {} if script is None else {"pin_buffers.tcl": sha(script.encode()),
                                          "pin_repair.py": sha(plugin.encode())}
    require(data["repair"] == expected, "wrong buffer plan")
    require(len(data["buffers"]) == count and all(row.startswith(f"RELIEF {i} ")
            for i, row in enumerate(data["buffers"])), "buffer count or order changed")
    original = {REFERENCE: load(E75)[REFERENCE]}
    row = assess(key, data, original, {key: dict(m1_engine_sha256=engine)}, {})
    reference = load(E92 / "result.json")["routes"][REFERENCE]
    for attr in ("die_um2", "macro_um2"):
        require(row[attr] == reference[attr], f"changed {attr}")
    require(type(data["diodes"]) is int and data["diodes"] >= 0, "invalid diode count")
    row.update(added_buffers=count, antenna_diodes=data["diodes"], capture_sha256=sha(json_bytes(data)))
    return row


def verify_equivalence(eq, data):
    success, mutant = eq["actual"], eq["control"]
    nl = data["files"]["nl_v"]
    require(eq["engine_sha256"] == data["engine"] and success["netlist_sha256"] == nl,
            "wrong proof inputs")
    require(success["rc"] == 0 and success["status"] == "PROVEN_EQUIVALENT"
            and success["equiv_cells_total"] == success["equiv_cells_proven"] > 0
            and success["equiv_cells_unproven"] == 0, "incomplete equivalence")
    require(mutant["rc"] != 0 and mutant["status"] == "MUTANT_CAUGHT_UNPROVEN"
            and mutant["netlist_sha256"] != nl and mutant["equiv_cells_unproven"] > 0
            and mutant["equiv_cells_total"] == mutant["equiv_cells_proven"] + mutant["equiv_cells_unproven"],
            "unconfirmed control")
    return dict(proven=success["equiv_cells_proven"], mutant_unproven=mutant["equiv_cells_unproven"],
                aliases=success["alias_dffs_paired"])
