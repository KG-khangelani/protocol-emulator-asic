# SPDX-License-Identifier: Apache-2.0
"""Read the executed monitor, solver summaries, VCD predicates and lint report."""
from __future__ import annotations

from pathlib import PurePosixPath

from experiments.four_op import solver_receipt as sby
from experiments.protocol_pack.run import ROOT, digest
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import load, sha
from experiments.routed_pareto.closures import receipt
from tools.assembler import json_bytes
from . import projection as proof

COVERS = {"rejected": 3, "aborted": 4, "immediate": 5, "expired": 6, "committed": 9}
PREFETCH = ("prefetch[0]", "prefetch[1]")


def expected(production):
    sources, jobs = proof.sources(), {}
    for name, (mode, depth, _) in proof.JOBS.items():
        job = dict(mode=mode, depth=depth, status="PASS", engine="smtbmc bitwuzla")
        if mode == "bmc":
            job.update(status="FAIL", counterexample_step=proof.FAILURES[name])
        if mode == "cover":
            job["reached_steps"] = list(COVERS.values())
        jobs[name] = job
    return dict(status="PASS_HELD_PROJECTION", engine_sha256=sha(sources["period"][1]),
                production_profile=production["profile_sha256"], monitor_sha256=digest(proof.PAIR),
                sources={k: [sha(src) for src in pair] for k, pair in sources.items()}, jobs=jobs)


def predicates(name):
    lines = proof.PAIR.read_text(encoding="ascii").splitlines()

    def locate(statement):
        line, = [n for n, s in enumerate(lines, 1) if s.strip() == statement]
        return line

    if name == "examples":
        for i, (label, step) in enumerate(COVERS.items()):
            conditions = {"started": 1, label: 1, "side[1].state": 3 if label == "rejected" else 0}
            if label == "rejected":
                conditions.update({"last_issue": 0xb6680000, "side[1].write": 0})
            if label in ("immediate", "expired", "aborted"):
                conditions.update({"side[1].loop": 0, "side[1].shifting": int(label != "aborted")})
            if label == "committed":
                conditions.update({"reset_n": 1, "ena": 1, "side[1].write": 1, "side[1].bits": 7})
            yield f"trace{i}", locate("cover ("+label+");"), step, conditions
    if name in proof.FAILURES:
        conditions = {"started": 1, "reset_n": 1, "valid": 1, "ena": 1,
                      "supported": int(name == "destructive")}
        if name == "destructive":
            conditions.update({"side[0].shifting": 1, "side[1].shifting": 0})
        yield "trace", locate("assert (prefetch[0] == prefetch[1]);"), proof.FAILURES[name], conditions


def validate(record, production):
    """Recheck every verdict and the sampled value behind each reported step."""
    projected = expected(production)
    logs = {}
    for name, job in projected["jobs"].items():
        bad = name in proof.FAILURES
        prefix = "engine_0 ("+job["engine"]+") returned "
        summary = [prefix+("FAIL" if bad else "pass")]
        if job["mode"] == "prove":
            summary = [prefix+"pass for basecase", prefix+"pass for induction",
                       "engine_0 did not produce any traces", "successful proof by k-induction."]
        witnesses = {}
        for trace, line, step, conditions in predicates(name):
            label, action = ("counterexample", "failed assertion") if bad else ("cover", "reached cover statement")
            summary += [f"{label} trace: check/engine_0/{trace}.vcd", f"{action} pair.sv:{line} step {step}"]
            values = record["logs"][name]["witnesses"][trace]
            x, y = (values[k] for k in PREFETCH)
            check(all(type(v) is int and 0 <= v < 256 for v in (x, y)) and (x != y) == bad,
                  "wrong witness fetch relation")
            if bad:
                word = values["word"]
                check(type(word) is int and 0 <= word < (1 << 32) and word >> 29 == 5
                      and (word >> 2) & 0xfffff == ((1 << 19) if name == "alias" else 0)
                      and (word >> 25) & 7 != (word >> 22) & 7, "wrong serial control")
                conditions["word"] = word
            witnesses[trace] = {**conditions, PREFETCH[0]: x, PREFETCH[1]: y}
        summary.append("DONE (FAIL, rc=2)" if bad else "DONE (PASS, rc=0)")
        logs[name] = dict(summary=summary, witnesses=witnesses)
    lint = record["lint"]
    files = {k: sha(v) for k, v in proof.lint_files().items()}
    check(lint["version"].startswith("Verilator 5.") and len(lint["lines"]) == 3
          and lint["lines"][0] == "- V e r i l a t i o n   R e p o r t: "+lint["version"]
          and lint["lines"][1].startswith("- Verilator: Built from ")
          and lint["lines"][2].startswith("- Verilator: Walltime ")
          and sha(("\n".join(lint["lines"])+"\n").encode()) == lint["log_sha256"], "unconfirmed lint")
    expected_lint = dict(status="PASS", files=files, command=proof.lint_command(PurePosixPath(".")),
                         version=lint["version"], lines=lint["lines"], log_sha256=lint["log_sha256"])
    check(json_bytes(record) == json_bytes(dict(projected, logs=logs, lint=expected_lint)),
          "inconsistent projection or lint receipts")
    return dict(projected, lint=dict(status="PASS", version=lint["version"]), covers=COVERS,
                counterexamples={k: logs[k]["witnesses"]["trace"] for k in proof.FAILURES})


def collect(out, production):
    projected = load(out / "projection.json")
    check(json_bytes(projected) == json_bytes(expected(production)), "different projection")
    command, lines = receipt(out, "lint")
    args, versions = receipt(out, "version")
    relative = out.resolve().relative_to(ROOT).as_posix()
    prefix = PurePosixPath(command[4]).parent
    check(prefix.is_absolute() and ".." not in prefix.parts and str(prefix).endswith("/"+relative)
          and command == proof.lint_command(prefix) and args == ["verilator", "--version"]
          and len(versions) == 1, "wrong lint command")
    lint = dict(status="PASS", files={k: digest(out / k) for k in proof.lint_files()},
                command=proof.lint_command(PurePosixPath(".")), version=versions[0],
                lines=lines, log_sha256=digest(out / "lint.log"))
    logs = {}
    for name, job in projected["jobs"].items():
        folder = out / name
        spec, script, _ = proof.specification(name)
        for path in ("check.sby", "check/config.sby"):
            check(sby.commands(folder / path) == spec, "wrong solver configuration")
        for src in (folder, folder / "check/src"):
            check([digest(src / k) for k in ("reference.v", "candidate.v")] == projected["sources"][name]
                  and digest(src / "pair.sv") == projected["monitor_sha256"], "different solver inputs")
        sby.check_yosys(folder, script)
        witnesses = {}
        for trace, _, step, conditions in predicates(name):
            signals = [*conditions, *PREFETCH]
            if name in proof.FAILURES:
                signals.append("word")
            witnesses[trace] = sby.witness(folder / f"check/engine_0/{trace}.vcd", step, signals)
        logs[name] = dict(summary=sby.summary(folder, job), witnesses=witnesses)
    record = dict(projected, logs=logs, lint=lint)
    validate(record, production)
    return record
