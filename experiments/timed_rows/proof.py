# SPDX-License-Identifier: Apache-2.0
"""Check the transition oracle on arbitrary words, and the stability of an actual SRAM wait."""
from __future__ import annotations

from hashlib import sha256
import re

from experiments.choice_formal import stage as choice
from experiments.dense_formal import stage as base
from experiments.dense_store import rtl as dense
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from . import rtl

HERE = rtl.HERE


def append(code, name):
    return base.replace(code, b"endmodule", (HERE / name).read_bytes()+b"\nendmodule")


def integrated(memory):
    code = {**base.vendor(), **rtl.sources()}
    check(code[base.STORE] == dense.sources()[base.STORE], "changed memory")
    if memory:
        code.update(base.observe())
    assertions = (base.HERE / "top.svh").read_bytes()
    # The loop and increment in the earlier assertion block have no B1 counterpart.
    cut = assertions.index(b"        if (loop_active_status)")
    finish = assertions.index(b"        if (ui_in[7:5] == 3'b101)", cut)
    assertions = (assertions[:cut]+assertions[finish:]).replace(b"F_ABI", b"8'hb1")
    top = base.replace(code["project.v"], b"endmodule", assertions + b"\nendmodule")
    code["project.v"] = append(choice.append(top, "top.svh"), "hold.svh")
    return base.Task("memory" if memory else "top", base.TOP, code, depth=6)


def direct():
    code = rtl.sources()["m1_engine.v"]
    return base.Task("transition", "m1_engine", {"m1_engine.v": append(code, "reference.svh")}, depth=4)


def tasks():
    return [direct(), integrated(False), integrated(True)]


MODELS = {
    "transition": (4, [4, 3, 2], "83a6b9a665ac40131e1f5947ace8ec66d12e21e70d28c68f5e8a4d284cd3a60f"),
    "top": (59, [6, 5, 4, 3], "ec28623d12130cf5e725fba75ad4c1b393f5138862dc05e7a61beb9c014bcdf1"),
    "memory": (80, [6, 5, 4, 3], "7940802dc2c0d5b2f448bf789995533c298896036f7abd3201745e7ceb87ed46"),
}


def audit(task, folder=None):
    claims, attempts, expected = MODELS[task.name]
    if folder is not None:
        compiled = folder / "proof"
        lines = (compiled / "model/design_smt2.smt2").read_bytes()
        check(sha256(lines).hexdigest() == expected, "changed solver model")
        check((folder / "proof.sby").read_bytes() == task.config(), "changed task")
        for n, raw in task.files.items():
            check((compiled / "src" / n).read_bytes() == (folder / n).read_bytes() == raw, "changed input")
        log = (folder / "run.log").read_text(encoding="utf-8")
        check(log.rstrip().endswith("DONE (PASS, rc=0)") and log.count("successful proof by k-induction") == 1
              and "returned pass for basecase" in log and "returned pass for induction" in log,
              "incomplete induction")
        check(list(map(int, re.findall(r"Checking assertions in step (\d+)", log))) == list(range(task.depth))
              and list(map(int, re.findall(r"Trying induction in step (\d+)", log))) == attempts, "solver steps")
        check(lines.count(b"; yosys-smt2-assert ") == claims, "wrong assertion count")
        check(lines.count(b"; yosys-smt2-assume ") == 1+int(task.name != "transition")+int(task.name == "memory"),
              "unexpected assumption")
    return dict(status="PASS", mode=task.mode, depth=task.depth, engine=task.solver,
                assertions=claims, induction_steps=attempts, smt2_sha256=expected,
                config_sha256=sha256(task.config()).hexdigest(),
                files_sha256=sha256(json_bytes({k: sha256(v).hexdigest() for k, v in task.files.items()})).hexdigest())


def run(out=None):
    results = {}
    for task in tasks():
        if out:
            task.execute(out)
        results[task.name] = audit(task, out / task.name if out else None)
    return results
