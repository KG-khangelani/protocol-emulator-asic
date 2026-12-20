# SPDX-License-Identifier: Apache-2.0
"""Use the same public pins and clock checks as the A-series tops."""
from __future__ import annotations

from types import SimpleNamespace

from experiments.dense_store import hdl as public
from experiments.resident_io.traces import check
from experiments.timed_choice.assembler import bind
from . import rtl


def files(kind):
    check(kind == "rows", "wrong row family")
    return rtl.sources()


def build(out, *, pdk=None, netlist=None, qualified=None, mutation=None):
    check((netlist is None) == (qualified is None), "B1 route identity required for gate runs")
    task = bind(public.build, rtl=SimpleNamespace(sources=files), netlist_id=lambda kind: qualified)
    return task(out, "rows", pdk=pdk, netlist=netlist, mutation=mutation)


run = public.run
