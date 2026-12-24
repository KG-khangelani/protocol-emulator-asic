# SPDX-License-Identifier: Apache-2.0
"""Run the dense-store proofs, or audit the compact machine-readable receipt."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess

from experiments.dense_store.rtl import IDS, identities
from experiments.protocol_pack.run import ROOT, digest, fresh_output, require
from tools.assembler import json_bytes
from tools.production_sram import sha, verify

from .reach import MUTANTS, directed
from .stage import HERE, induction
from .witness import frames, probe

EVIDENCE = ROOT / "evidence/E0118-dense-store/formal.json"
STATUS = "PASS_DENSE_STORE_INDUCTION_AND_PUBLIC_REACHABILITY"
VERSIONS = {
    "sby": "SBY v0.67-4-gfea6e46",
    "yosys": "Yosys 0.67+111 (git sha1 4821ed17b-dirty, Release, Clang /usr/bin/clang++ 21.1.8)",
    "z3": "Z3 version 4.15.5 - 64 bit",
    "btormc": "3.2.4",
}


def tasks():
    yield from induction()
    for kind in IDS:
        yield directed(kind)
    for key in MUTANTS:
        yield directed(mutant=key)


def inputs():
    profile = verify()
    bound = [HERE / n for n in ("__init__.py", "stage.py", "store.svh", "top.svh", "engine.svh",
                                 "reach.py", "witness.py", "run.py")]
    bound += [ROOT / "experiments/dense_store/rtl.py", ROOT / "test/test_dense_formal.py"]
    return {
        "profile_sha256": profile["profile_sha256"],
        "model_sha256": profile["model_sha256"],
        "generated_sha256": {key: identities(key) for key in IDS},
        "analysis_sha256": {p.relative_to(ROOT).as_posix(): digest(p) for p in bound},
    }


def inspect_proof(task, folder, log):
    """Check both SMT obligations, the arbitrary index and the actual array."""
    isolated = task.name == "store"
    count = 21 if isolated else 43
    attempts = [5, 4] if isolated else [5, 4, 3]
    if folder is not None:
        lines = (folder / "proof/model/design_smt2.smt2").read_text().splitlines()
        def labels(key):
            return [line for line in lines if line.startswith("; yosys-smt2-" + key + " ")]

        require(len(labels("assert")) == count, "assertion set changed")
        assumes = labels("assume")
        require(len(assumes) == 2 and "$auto$formalff" in assumes[0] and
                "check_assume_" in assumes[1], "assumption set changed")
        memory = labels("memory")
        shape = "8 32 2 1 sync" if isolated else "8 32 1 1 sync"
        require(len(memory) == 1 and memory[0].endswith(".memory " + shape), "unexpected SRAM shape")
        if isolated:
            observer = labels("anyconst")
            require(len(observer) == 1 and " 8 m1_program_store.v:" in observer[0] and
                    observer[0].endswith(" f_index"), "missing all-address observer")
        require([int(i) for i in re.findall(r"Checking assertions in step (\d+)", log)] ==
                list(range(task.depth)), "incomplete base case")
        require([int(i) for i in re.findall(r"Trying induction in step (\d+)", log)] == attempts,
                "unexpected induction steps")
        for marker in ("Temporal induction successful.", "returned pass for basecase",
                       "returned pass for induction", "successful proof by k-induction."):
            require(log.count(marker) == 1, "missing proof marker " + marker)
    return {"assertions_in_smt2": count, "base_steps_checked": task.depth,
            "induction_steps_tried": attempts, "basecase": "PASS", "induction": "PASS"}


def inspect_trace(task, folder, log):
    """Only the intended final public mismatch is a successful negative control."""
    bad = task.mode == "bmc"
    mutant = task.name.removeprefix("mutant-") if bad else ""
    tick = task.depth - 1
    rows = None
    if folder is not None:
        engine = folder / "proof/engine_0"
        replay = json.loads((engine / "trace.json").read_bytes())
        require(replay["generator"] == VERSIONS["yosys"] and replay["top"] == task.top and
                replay["steps"] == tick and len(replay["assertions"]) == 1, "wrong witness")
        event = replay["assertions"][0]
        typ = "$assert" if bad else "$cover"
        require(event["type"] == typ and event["step"] == tick, "wrong replay event")
        line = int(event["src"].split(":")[1].split(".")[0])
        target = b"assert (matched);" if bad else f"cover (tick == {tick} && good && matched);".encode()
        require(event["src"].startswith("public_reach.sv:") and line > 0 and
                task.files["public_reach.sv"].splitlines()[line-1].strip() == target,
                "wrong property in trace")
        tag = "failed assertion" if bad else "reached cover statement"
        for marker in (f"{tag} public_reach.", f" at {event['src']} step {tick}",
                       f"Converted {task.depth} time steps.", f"reachable at bound k = {tick} SATISFIABLE"):
            require(log.count(marker) == 1, "missing witness marker " + marker)
        rows = frames(engine / "trace.vcd")
    projected = probe(mutant, rows)
    result = {"step": tick, "checked_responses": len(projected["checks"]),
              "projection_sha256": sha(json_bytes(projected))}
    if bad:
        result["discrepancy"] = projected["checks"][-1]
    return result


def inspect(task, stages):
    folder = stages / task.name if stages is not None else None
    log = ""
    if folder is not None:
        require((folder / "proof.sby").read_bytes() == task.config(), "changed SBY task")
        for name, data in task.files.items():
            require((folder / name).read_bytes() == (folder / "proof/src" / name).read_bytes() == data,
                    "changed proof source " + name)
        log = (folder / "run.log").read_text(encoding="utf-8")
        require((folder / "proof/status").read_text().split()[0] == task.expected and
                log.rstrip().endswith(f"DONE ({task.expected}, rc=0)"), "unexpected SBY status")
    evidence = (inspect_proof if task.mode == "prove" else inspect_trace)(task, folder, log)
    return {"top": task.top, "mode": task.mode, "solver": task.solver, "depth": task.depth,
            "status": task.expected, "config_sha256": sha(task.config()),
            "staged_sha256": sha(json_bytes({name: sha(raw) for name, raw in task.files.items()})),
            **evidence}


def reconstruct(stages=None):
    """Build a deterministic receipt. With stages, check the solver files too."""
    return {"schema": "dense-store-formal-v1", "status": STATUS, "inputs": inputs(),
            "versions": VERSIONS, "tasks": {t.name: inspect(t, stages) for t in tasks()},
            "public": probe(), "index_bits": 8,
            "induction_environment": "First edge reset. All later inputs unrestricted.",
            "coverage": "A1 and A2 directed public reachability. Negative controls on A1."}


def replay_audit(path=EVIDENCE):
    """Validate retained bytes and source identities without invoking a solver."""
    path = Path(path)
    if path.is_dir():
        path = path / "formal.json"
    stages = path.parent / "stages"
    result = reconstruct(stages if stages.is_dir() else None)
    require(path.read_bytes() == json_bytes(result), "changed dense-store formal receipt")
    return result


def run(out):
    out = fresh_output(out)
    stages = out / "stages"
    stages.mkdir()
    original = inputs()
    for tool, expected in VERSIONS.items():
        flag = "-V" if tool == "yosys" else "--version"
        observed = subprocess.check_output([tool, flag], text=True, timeout=20).strip()
        require(observed == expected, f"unexpected {tool} version {observed}")
    for task in tasks():
        task.execute(stages)
        inspect(task, stages)
    result = reconstruct(stages)
    require(result["inputs"] == original, "inputs changed during proof")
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
            require(result == replay_audit(), "new proof differs from retained record")
    else:
        require(not args.compare, "--compare needs --out")
        result = replay_audit()
    print(result["status"], len(result["tasks"]), "tasks")


if __name__ == "__main__":
    main()
