# SPDX-License-Identifier: Apache-2.0
"""Build or audit the isolated A3 induction, reachability and sensitivity receipt."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess

from experiments.dense_formal.run import VERSIONS
from experiments.protocol_pack.run import ROOT, digest, fresh_output, require
from tools.assembler import json_bytes
from tools.production_sram import sha, verify

from . import cases, stage, witness
from .directed import witnesses

EVIDENCE = ROOT / "evidence/E0121-timed-choice/formal.json"
STATUS = "PASS_A3_PROJECTION_DEADLINE_AND_INTEGRATION"
# SHA-256 of the per-task model and witness digest manifest from the first
# checked workbench execution. This excludes paths, runtimes and log banners.
ARTIFACTS = "27af89e3a26e77759c6caba4549623e1115b8af33c5c559e91a71fd3f6aab4c3"
# SMT2 assertion count and SBY induction step numbers, in attempted order.
PROOFS = {"projection": (5, [5, 4]), "choice": (27, [5, 4, 3]),
          "top": (77, [5, 4, 3, 2]), "top-memory": (98, [5, 4, 3, 2])}


def inputs():
    lock = verify()
    names = ("__init__.py", "stage.py", "relation.sv", "monitor.svh", "top.svh",
             "cases.py", "directed.py", "witness.py", "run.py")
    paths = [stage.HERE / n for n in names]
    paths += [stage.dense.HERE / n for n in ("stage.py", "run.py", "store.svh", "engine.svh", "top.svh")]
    paths += [Path(stage.a2.__file__), Path(stage.a3.__file__), ROOT / "test/test_choice_formal.py"]
    return dict(profile_sha256=lock["profile_sha256"], model_sha256=lock["model_sha256"],
                a2_sha256=stage.a2.identities("seven"), a3_sha256=stage.a3.identities(),
                analysis_sha256={p.relative_to(ROOT).as_posix(): digest(p) for p in paths})


def tasks():
    yield from stage.induction()
    yield from witnesses()


def solver_files(task, folder):
    files = (("model/design_smt2.smt2",) if task.mode == "prove" else
             ("model/design_btor.btor", "engine_0/trace.wit", "engine_0/trace.vcd", "engine_0/trace.json"))
    return {p: digest(folder / "proof" / p) for p in files}


def proof(task, folder, log):
    count, attempts = PROOFS[task.name]
    top = task.name.startswith("top")
    observed = task.name == "top-memory"
    if folder is not None:
        lines = (folder / "proof/model/design_smt2.smt2").read_text().splitlines()

        def items(tag):
            return [line for line in lines if line.startswith("; yosys-smt2-" + tag + " ")]

        require(len(items("assert")) == count, "compiled assertion count")
        assumes = items("assume")
        require(len(assumes) == 1 + int(top) + int(observed) and "$auto$formalff" in assumes[0],
                "unexpected assumptions")
        if top:
            require("check_assume_project" in assumes[1], "public reset")
            memory = items("memory")
            shape = "8 32 2 1 sync" if observed else "8 32 1 1 sync"
            require(len(memory) == 1 and memory[0].endswith(".memory " + shape), "SRAM port count")
        if observed:
            index = items("anyconst")
            require("assume_m1_program_store" in assumes[2] and len(index) == 1 and
                    " 8 m1_program_store.v:" in index[0] and index[0].endswith(" f_index"),
                    "incorrect arbitrary-index observer")
        require([int(i) for i in re.findall(r"Checking assertions in step (\d+)", log)] ==
                list(range(task.depth)), "incomplete base case")
        require([int(i) for i in re.findall(r"Trying induction in step (\d+)", log)] == attempts,
                "induction steps changed")
        for marker in ("Temporal induction successful.", "returned pass for basecase",
                       "returned pass for induction", "successful proof by k-induction."):
            require(log.count(marker) == 1, "missing proof marker " + marker)
    return dict(assertions_in_smt2=count, induction_steps_tried=attempts, basecase="PASS",
                induction="PASS", initial_reset_assumed=top)


def trace(task, folder, log):
    tick = task.depth - 1
    rows = None
    if folder is not None:
        engine = folder / "proof/engine_0"
        summary = json.loads((engine / "trace.json").read_bytes())
        require(summary["generator"] == VERSIONS["yosys"] and summary["top"] == "witness" and
                summary["steps"] == tick and len(summary["assertions"]) == 1, "incomplete replay")
        event = summary["assertions"][0]
        failing = task.mode == "bmc"
        require(event["step"] == tick and event["type"] == ("$assert" if failing else "$cover"),
                "wrong replay event")
        tag = "failed assertion" if failing else "reached cover statement"
        target = b"assert (matched);" if failing else f"cover (tick == {tick} && good && matched);".encode()
        src = event["src"]
        line = int(src.split(":")[1].split(".")[0])
        require(src.startswith("witness.sv:") and line > 0 and
                task.files["witness.sv"].splitlines()[line-1].strip() == target,
                "counterexample to wrong property")
        for marker in (f"{tag} witness.", f" at {src} step {tick}", f"Converted {task.depth} time steps.",
                       f"reachable at bound k = {tick} SATISFIABLE"):
            require(log.count(marker) == 1, "missing witness marker " + marker)
        rows = witness.frames(engine / "trace.vcd")
    return witness.projection(task.name.split("-", 1)[1], rows)


def inspect(task, folder=None):
    log = ""
    if folder is not None:
        require((folder / "proof.sby").read_bytes() == task.config(), "changed proof task")
        for name, data in task.files.items():
            require((folder / name).read_bytes() == (folder / "proof/src" / name).read_bytes() == data,
                    "changed proof source " + name)
        log = (folder / "run.log").read_text(encoding="utf-8")
        require((folder / "proof/status").read_text().split()[0] == task.expected and
                log.rstrip().endswith(f"DONE ({task.expected}, rc=0)"), "solver failure")
    details = (proof if task.mode == "prove" else trace)(task, folder, log)
    return dict(mode=task.mode, top=task.top, solver=task.solver, depth=task.depth,
                status=task.expected, config_sha256=sha(task.config()),
                staged_sha256=sha(json_bytes({n: sha(v) for n, v in task.files.items()})),
                **details)


def timeline():
    t = cases.public()
    names = ("live", "clean", "transient", "penultimate", "paused", "paused-again", "expiry",
             "short", "different", "guard", "fault")
    rows = []
    for key in names:
        tick = t.labels[key]
        probes = t.checks[tick]
        rows.append([tick, (t.drives[tick] >> 16) & 1, probes["pc"], probes["state"],
                     probes.get("wait_left"), probes.get("sampled_inputs"), probes.get("prefetch_pc")])
    return dict(columns=["step", "ena", "pc", "state", "wait_left", "sampled", "prefetch"],
                rows=rows, unchecked="null")


def assemble_record(stages=None, locked=None):
    evidence, artifacts = {}, {} if stages is not None else locked
    for task in tasks():
        folder = None if stages is None else stages / task.name
        evidence[task.name] = inspect(task, folder)
        if folder is not None:
            artifacts[task.name] = solver_files(task, folder)
    require(sha(json_bytes(artifacts)) == ARTIFACTS, "solver artifacts differ from checked run")
    return dict(schema="choice-formal-v1", status=STATUS, versions=VERSIONS, inputs=inputs(),
                architectural_state_bits=128, engine_output_bits=136, public_timeline=timeline(),
                tasks=evidence, solver_artifacts_sha256=artifacts)


def replay_audit(folder=EVIDENCE):
    """Verify source bindings and the compact receipt, plus raw stages where present."""
    path = Path(folder)
    if path.is_dir():
        path = path / "formal.json"
    raw = path.read_bytes()
    stages = path.parent / "choice-stages"
    result = assemble_record(stages if stages.is_dir() else None, json.loads(raw)["solver_artifacts_sha256"])
    require(json_bytes(result) == raw, "changed choice formal receipt")
    return result


def run(out):
    out = fresh_output(out)
    stages = out / "choice-stages"
    stages.mkdir()
    original = inputs()
    for tool, expected in VERSIONS.items():
        flag = "-V" if tool == "yosys" else "--version"
        actual = subprocess.check_output([tool, flag], timeout=20, text=True).strip()
        require(actual == expected, f"wrong {tool} version {actual}")
    for task in tasks():
        task.execute(stages)
        inspect(task, stages / task.name)
    result = assemble_record(stages)
    require(result["inputs"] == original, "changed during proof")
    (out / "formal.json").write_bytes(json_bytes(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    if args.out:
        result = run(args.out)
        if args.compare:
            require(result == replay_audit(), "rerun differs from E0121")
    else:
        require(not args.compare, "--compare requires --out")
        result = replay_audit()
    print(result["status"], len(result["tasks"]), "tasks")


if __name__ == "__main__":
    main()
