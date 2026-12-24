# SPDX-License-Identifier: Apache-2.0
"""Predict and demand a specific first public divergence for each broken engine."""
from __future__ import annotations

from hashlib import sha256
import re
import subprocess

from experiments.dense_store import hdl as public
from experiments.dense_store.model import Observation
from experiments.resident_io.traces import check
from . import hdl, model, rtl, workloads

ENGINE = "m1_engine.v"
CHANGES = {
    "stale": (b"assign shift_result_data = (scratch & ~bit_mask) | (sampled_inputs[io_pin] ? bit_mask : 8'd0);",
              b"assign shift_result_data = scratch;"),
    "timeout": (b"truth = hit;", b"truth = hit && !last;"),
    "priority": (b"truth = a_hit && !veto;", b"truth = a_hit;"),
    "mask": (b"next_oe = instruction[23:16];", b"next_oe = operand;"),
    "pause": (b"else if (ena && !state[1])", b"else if ((ena || state == Waiting) && !state[1])"),
    "truncate": (b"truth ? instruction[31:24]", b"truth ? {1'b0, instruction[30:24]}"),
}


def control(name):
    tr = model.Trace()

    def load(*lines, idle=0):
        tr.load(name, workloads.image(*lines, "HALT", idle=idle))

    if name == "stale":
        load("LITERAL value=84", "TAKE rx=0 bit=0 commit=1", idle=1)
        tr.edge(1)
        tr.edge()
        wrong = dict(rx=84)
    elif name == "timeout":
        load("UNTIL level=1 clocks=3 no=2", "HALT")
        tr.edge(1)
        tr.edge()
        tr.edge()
        wrong = dict(pc=2, status=34)
    elif name == "priority":
        load("WATCH level=1 veto=1 block=1 mode=event clocks=1 no=2", "HALT", idle=3)
        tr.edge()
        wrong = dict(pc=1, status=33)
    elif name == "mask":
        load("PORT oe=48 value=0")
        tr.edge()
        wrong = dict(oe=0)
    elif name == "pause":
        load("AT clocks=2")
        tr.edge()
        tr.edge(enable=False)
        wrong = dict(pc=1, status=33)
    else:
        check(name == "truncate", "unknown mutation")
        load("AT clocks=1 yes=128", *(["HALT"]*127), idle=1)
        tr.edge()
        wrong = dict(pc=0)
    return tr, wrong


def mutate(data, name):
    before, after = CHANGES[name]
    check(data[ENGINE].count(before) == 1, "mutation anchor lost")
    data[ENGINE] = data[ENGINE].replace(before, after)


def run(name, out=None):
    tr, changes = control(name)
    expected = bytes(tr.records[-8:])
    predicted = Observation._make(expected)._replace(**changes)
    check(bytes(predicted) != expected, "control has no effect")
    data = rtl.sources()
    mutate(data, name)
    row = dict(trace=tr.summary(), altered_engine_sha256=sha256(data[ENGINE]).hexdigest(),
               offset=tr.summary()["edges"]-1, expected=expected.hex(), got=bytes(predicted).hex(),
               fields=sorted(changes), detected_by=list(public.RTL))
    if out:
        folder = out / name
        folder.mkdir()
        trace = tr.save(folder / "bad.hex")
        built = hdl.build(folder, mutation=lambda v: mutate(v, name))
        check(built["sources"][ENGINE] == row["altered_engine_sha256"], "wrong change")
        for backend in public.RTL:
            command = public.command(folder, backend, "bad", trace["edges"])
            task = subprocess.run(command, cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
            (folder / (backend+"-failure.log")).write_bytes(task.stdout)
            fails = re.findall(rb"edge (\d+) stimulus [0-9a-f]{6} expected ([0-9a-f]{16}) got ([0-9a-f]{16})",
                               task.stdout.lower())
            target = tuple(str(row[k]).encode("ascii") for k in ("offset", "expected", "got"))
            check(task.returncode != 0 and fails == [target], ("wrong first failure", name, backend, fails, target))
            print(name, backend, "rejected at public edge", row["offset"], flush=True)
    return row
