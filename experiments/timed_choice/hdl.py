# SPDX-License-Identifier: Apache-2.0
"""Apply the exact public dense-store bench and Verilator timing bench to A3."""
from __future__ import annotations

from types import SimpleNamespace

from experiments.byte_reply import sweep
from experiments.dense_store import hdl as dense
from experiments.resident_io.traces import check
from . import model, paths, rtl
from .assembler import bind


def files(kind):
    check(kind == "choice", "wrong A3 kind")
    return rtl.sources()


def build(out, *, pdk=None, netlist=None, qualified=None, mutation=None):
    check((netlist is None) == (qualified is None), "a routed identity is required for A3 gates")
    task = bind(dense.build, rtl=SimpleNamespace(sources=files), netlist_id=lambda kind: qualified)
    return task(out, "choice", pdk=pdk, netlist=netlist, mutation=mutation)


def disturbances(out, program):
    task = bind(sweep.run, rtl=SimpleNamespace(sources=files), Trace=model.Trace)
    return task(out, "choice", program, predicted=paths.predict(program))
