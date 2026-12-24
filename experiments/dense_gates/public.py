# SPDX-License-Identifier: Apache-2.0
"""Bind identified functional gates to a prior timed public campaign through exact vectors."""
from __future__ import annotations

from hashlib import sha256
import json

from experiments.dense_store import hdl, run as store
from experiments.protocol_pack.run import digest
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify


def material(module):
    path = module.EVIDENCE / "result.json"
    raw = path.read_bytes()
    report = json.loads(raw)
    check(report["status"] == module.STATUS and report["production"] == verify()
          and report["inputs"] == module.sources() and json_bytes(report) == raw,
          ("stale workload", path.name))
    return report, sha256(raw).hexdigest()


def confirm(route, folder, status):
    report = route.replay_audit(folder)
    check(report["status"] == status and report["production"] == verify()
          and json_bytes(report) == (folder / "result.json").read_bytes(), "different physical result")
    return report


def qualify(physical, sources, trace_sets, total, *, out=None, build=None):
    check((out is None) == (build is None), "partial replay")
    check(physical["sources"] == sources and physical["quality"]["status"] == "PASS_MEASURED_CHECKS",
          "unmatched or rejected route")
    identity = physical["files"]["nl_v"]
    built = dict(versions=store.versions(), sources=sources, cells=hdl.cells(), netlist=identity)
    traces = {}
    for name, (accepted, produce) in trace_sets.items():
        if out:
            seen = produce(out)
            check(json_bytes(seen) == json_bytes(accepted), ("changed public program", name))
        traces[name] = accepted["trace"]
    counts = {name: t["edges"] for name, t in traces.items()}
    check(total == sum(counts.values()) and min(counts.values()) > 0, "unexpected gate coverage")
    receipts = {name: counts for name in hdl.ALL}
    if out:
        check(build(out, identity) == built, "different gate or source files")
        check(hdl.run(out, traces, gates=True) == receipts, "public gate mismatch")
    return dict(build=built, backends=receipts, edges_per_backend=total,
                vectors_sha256={n: t["vectors_sha256"] for n, t in traces.items()})


def write(out, folder, row, compare):
    data = json_bytes(row)
    if compare:
        check((folder / "gates.json").read_bytes() == data, "gate evidence mismatch")
    (out / "gates.json").write_bytes(data)
    print(row["status"], row["edges_per_backend"], "edges on each backend", flush=True)


def inputs(driver, folder):
    return dict(driver=digest(driver), shared=digest(driver.parent.parent / "dense_gates/public.py"),
                route=digest(folder / "result.json"), bench=digest(hdl.BENCH), library_list=digest(hdl.ORDER))
