# SPDX-License-Identifier: Apache-2.0
"""Close the E0077 comparison when the physical flow retained dead registers."""
from __future__ import annotations

import re
import subprocess

from experiments.formal_eqy import run_eqy as eq
from experiments.protocol_pack.run import ROOT, digest
from experiments.resident_io.traces import check

TOP = "tt_um_khangelani_protocol_emulator"
PASS = "SAT proof finished - no model found: SUCCESS!"


def signals(key):
    check(key in ("four", "split5"), "unexpected register set")
    bits = ["loop_active", *(f"loop_remaining[{i}]" for i in range(8))]
    if key == "four":
        bits.extend(f"shift_period[{i}]" for i in range(16))
    return [r"\engine."+n for n in bits]


def lemma(key):
    """Prove both obligations on the original netlist before rewriting any wire.

    At frame one impose only reset, or only the candidate invariant.
    Frame two checks the full conjunction. The everted SRAM data and all
    other state and inputs are unconstrained. No init value is supplied.
    """
    bits = signals(key)
    prove = " ".join(f"-prove {w} 0" for w in bits)
    step = " ".join(f"-set-at 1 {w} 0" for w in bits)
    return "\n".join([f"cd {TOP}", "opt_clean", "check -assert",
                      f"sat -verify -seq 2 -set-at 1 rst_n 0 -prove-skip 1 {prove}",
                      f"sat -verify -seq 2 {step} -prove-skip 1 {prove}",
                      *(f"connect -set {w} 1'b0" for w in bits),
                      "opt_expr", "opt_dff", "opt_clean", "check -assert", "cd .."])


def mounted(path):
    return "/workspace/"+path.relative_to(ROOT).as_posix()


def run_one(out, key, template, gate, name, netlist):
    """Replay exactly the same SAT steps and correspondence on the mutant."""
    path = out / f"equiv_{name}.ys"
    status = out / f"status_{name}.txt"
    check(template.count("design -stash gate") == template.count(mounted(gate))
          == template.count("status_initial.txt") == 1, "E0077 template changed")
    script = template.replace("design -stash gate", lemma(key)+"\ndesign -stash gate")
    script = script.replace(mounted(gate), mounted(netlist)).replace("status_initial.txt", status.name)
    path.write_bytes(script.encode())
    with (out / f"equiv_{name}.log").open("wb") as log:
        proc = subprocess.run(["docker", "run", "--rm", "--network", "none", "--memory=1500m", "--cpus=2",
                               "--mount", f"type=bind,src={ROOT},target=/workspace,readonly",
                               "--mount", f"type=bind,src={out},target={mounted(out)}",
                               eq.WORKBENCH_IMAGE, "yosys", "-s", mounted(path)],
                              stdout=log, stderr=subprocess.STDOUT, timeout=420)
    log = (out / f"equiv_{name}.log").read_text(encoding="utf-8")
    check(log.count(PASS) == 2 and status.is_file(), "missing reset, induction or equivalence result")
    text = status.read_text(encoding="utf-8")
    result = re.findall(r"Found (\d+) \$equiv cells in equiv:\s+"
                        r"Of those cells (\d+) are proven and (\d+) are unproven\.", text)
    check(len(result) == 1, "missing equivalence counts")
    total, proven, missing = map(int, result[0])
    check(total == proven+missing and proven > 0, "invalid cell counts")
    positive = name == "routed"
    if positive:
        check(proc.returncode == missing == 0 and text.strip().endswith("Equivalence successfully proven!"),
              "incomplete routed proof")
    else:
        check(proc.returncode == 1 and missing > 0 and text.strip().endswith(
            f"ERROR: Found {missing} unproven $equiv cells in 'equiv_status -assert'."), "lost mutant")
    print(name, "reset and induction PASS", len(signals(key)), "registers", proven, "/", total, flush=True)
    return dict(name=name, expect_pass=positive, rc=proc.returncode, equiv_cells_total=total,
                equiv_cells_proven=proven, equiv_cells_unproven=missing,
                alias_dffs_paired=script.count("\nequiv_add "), netlist_sha256=digest(netlist),
                status="PROVEN_EQUIVALENT" if positive else "MUTANT_CAUGHT_UNPROVEN",
                invariant=dict(registers=signals(key), reset="PASS", induction="PASS"))


def compare(key, src, gate, mutant, cells, out):
    # Preserve the original inconclusive run as such. Reuse its exact
    # module preparation, register aliases, output names and proof passes.
    initial = eq.run_yosys_equiv("initial", src, gate, cells, out, expect_pass=False)
    check(initial["rc"] == 1 and initial["equiv_cells_unproven"] > 0, "unexpected comparison outcome")
    initial = dict(status="INCONCLUSIVE", proven=initial["equiv_cells_proven"],
                   unproven=initial["equiv_cells_unproven"], netlist_sha256=initial["netlist_sha256"])
    print("initial", initial, flush=True)
    script = (out / "equiv_initial.ys").read_text(encoding="utf-8")
    return dict(initial=initial, actual=run_one(out, key, script, gate, "routed", gate),
                control=run_one(out, key, script, gate, "mutant", mutant))
