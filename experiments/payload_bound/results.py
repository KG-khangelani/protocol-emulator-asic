# SPDX-License-Identifier: Apache-2.0
"""Validate B1 SBY obligations and compare each replayed transition with a control image."""
from __future__ import annotations

import json
import re
import subprocess

from experiments.dense_formal.run import VERSIONS
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import sha

from . import proof

MODELS = {
    "projection": "8733b2fd7472062898c5750a9f42ae62715406cae9c2abc55e48caaa50a65bd2",
    "COUNT_RX": "af7b24638cfdb4f9c4069c738d287424b5646a6b4b21cd7fda605e5f6e2090e1",
    "DROP_PC": "850fbf3b933284cae20325d057ec77abcedfc1799855e8b3c3c8462f269c3019",
    "DROP_LEFT": "9b69c1d8ad9a695d964bcb08ce8a1a40992482711d7a9236df4a073b1482b301",
    "DROP_SCRATCH": "f3afbc01d7b2d06f01d6b65da34175f646cb546bb0ec7fb2a3d1bfb010a36f51",
    "DROP_TX": "9c290a8c7e44805f99b225997acecfa6903e5ad4150df71c09456797a9d42306",
}
TOOLS = {k: VERSIONS[k] for k in ("sby", "yosys", "z3")}


def frames(path):
    """Read the first two pre-edge samples from the workbench's Yosys replay."""
    labels = {proof.signal(key, side): width for side in "xy" for key, width in proof.WIDTHS.items()}
    scope, symbols, values = [], {}, {}
    samples = []
    now = None
    for line in path.read_text(encoding="ascii").splitlines():
        if line.startswith("$scope "):
            scope.append(line.split()[2])
        elif line.startswith("$upscope "):
            scope.pop()
        elif line.startswith("$var ") and scope == ["payload_pair"]:
            _, _, width, symbol, name, *_ = line.split()
            if name in labels:
                check(symbol not in symbols and name not in symbols.values() and int(width) == labels[name],
                      "malformed VCD field")
                symbols[symbol] = name
        elif line.startswith("#"):
            tick = int(line[1:])
            check(tick == (0 if now is None else now+5), "wrong VCD spacing")
            if now in (0, 10):
                check(values.keys() == labels.keys(), "missing VCD data")
                samples.append(dict(values))
            now = tick
        elif line.startswith("b"):
            bits, symbol = line[1:].split()
            if symbol in symbols and now in (0, 5, 10):
                check(set(bits) <= set("01"), "unknown observation")
                values[symbols[symbol]] = int(bits, 2)
    check(now == 30 and len(samples) == 2, "incomplete replay")
    return [[{name: frame[proof.signal(name, side)] for name in proof.WIDTHS} for frame in samples]
            for side in "xy"]


def failure(task, case, engine, log):
    lines = task.files["pair.sv"].decode().splitlines()
    indexes = [i for i, s in enumerate(lines, 1) if s.strip() == proof.NEGATIVE[task.name]]
    check(len(indexes) == 1, "wrong probe location")
    if engine is not None:
        data = json.loads((engine / "trace.json").read_bytes())
        check(data["generator"] == TOOLS["yosys"] and data["top"] == task.top and
              data["steps"] == 2 and len(data["assertions"]) == 1, "wrong witness")
        event = data["assertions"][0]
        src = event["src"]
        check(event["step"] == 2 and event["type"] == "$assert" and
              src.startswith(f"pair.sv:{indexes[0]}.") and
              log.count("Assert failed in payload_pair: "+src) == 1 and
              log.count(f" at {src} step 2") == 1 and log.count("failed assertion payload_pair.") == 1,
              "unintended failure")
        check(frames(engine / "trace.vcd") == case, "witness does not match public control")
    return dict(assertion_line=indexes[0], failed_step=2, context_sha256=sha(json_bytes(case)))


def inspect(task, probes, folder=None):
    negative = task.mode == "bmc"
    attempts = [] if negative else [4, 3, 2, 1]
    checks = list(range(3 if negative else 4))
    count = 75 if negative else 74
    log = ""
    engine = None
    if folder is not None:
        root = folder / task.name
        job = root / "proof"
        engine = job / "engine_0"
        check((root / "proof.sby").read_bytes() == task.config(), "changed SBY")
        for name, data in task.files.items():
            check((root / name).read_bytes() == (job / "src" / name).read_bytes() == data,
                  "changed proof input "+name)
        log = (root / "run.log").read_text(encoding="utf-8")
        check((job / "status").read_text().split()[0] == task.expected and
              log.rstrip().endswith(f"DONE ({task.expected}, rc=0)") and
              not any(x in log for x in ("ERROR:", "TIMEOUT", "UNKNOWN")), "missing solver verdict")
        check(list(map(int, re.findall(r"Checking assertions in step (\d+)", log))) == checks and
              list(map(int, re.findall(r"Trying induction in step (\d+)", log))) == attempts, "solver scope")
        model = (job / "model/design_smt2.smt2").read_bytes()
        check(sha(model) == MODELS[task.name], "changed solver model")
        memories = [s for s in model.splitlines() if s.startswith(b"; yosys-smt2-memory ")]
        assumes = [s for s in model.splitlines() if s.startswith(b"; yosys-smt2-assume ")]
        check(len(memories) == 2 and all(s.endswith(b".memory 8 32 2 1 sync") for s in memories) and
              len(assumes) == 1 and b"$auto$formalff" in assumes[0] and
              model.count(b"; yosys-smt2-assert ") == count, "unexpected assertions or solver assumptions")
        if not negative:
            for marker in ("Temporal induction successful.", "returned pass for basecase",
                           "returned pass for induction", "successful proof by k-induction."):
                check(log.count(marker) == 1, "incomplete induction")
    extra = (failure(task, probes[task.name], engine, log) if negative else
             dict(basecase="PASS", induction="PASS", attempts=attempts))
    return dict(solver=task.solver, mode=task.mode, status=task.expected, depth=task.depth,
                assertions=count, checked_steps=checks, smt2_sha256=MODELS[task.name],
                inputs_sha256=sha(json_bytes({n: sha(v) for n, v in task.files.items()})),
                config_sha256=sha(task.config()), **extra)


def run(probes, folder=None, *, execute=False):
    check(set(probes) == set(proof.NEGATIVE), "missing control context")
    if execute:
        check(folder is not None, "missing work directory")
        for key, flag in (("sby", "--version"), ("yosys", "-V"), ("z3", "--version")):
            check(subprocess.check_output([key, flag], text=True).strip() == TOOLS[key], "wrong "+key)
    records = {}
    for name in ("projection", *proof.NEGATIVE):
        task = proof.task(name, probes)
        if execute:
            task.execute(folder)
        records[name] = inspect(task, probes, folder)
    return dict(versions=TOOLS, tasks=records)
