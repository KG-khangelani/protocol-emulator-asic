# SPDX-License-Identifier: Apache-2.0
"""Run the unmodified pin checker with the B2 files and optional identified gate netlist."""
from __future__ import annotations

from types import SimpleNamespace

from experiments.dense_store import hdl as public
from experiments.resident_io.traces import check
from experiments.timed_choice.assembler import bind
from . import rtl


def files(kind):
    check(kind == "staged", "wrong B2 family")
    return rtl.sources()


def build(out, *, pdk=None, netlist=None, qualified=None, mutation=None):
    check((netlist is None) == (qualified is None), "B2 route identity required for gate runs")
    task = bind(public.build, rtl=SimpleNamespace(sources=files), netlist_id=lambda kind: qualified)
    return task(out, "staged", pdk=pdk, netlist=netlist, mutation=mutation)


run = public.run
