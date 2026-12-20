# SPDX-License-Identifier: Apache-2.0
"""Direct reset and one-clock SAT obligations on a pair of flattened machines."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess

from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.routed_pareto.audit_routes import TOP, require, sha
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import qualify, route

MACRO = "RM_IHPSG13_1P_256x32_c2_bm_bist"
PREFIX = "store.program_memory."
INPUTS = {"clk": 1, "ena": 1, "rst_n": 1, "ui_in": 8, "uio_in": 8, PREFIX + "A_DOUT": 32}
OUTPUTS = {"uo_out": 8, "uio_out": 8, "uio_oe": 8, PREFIX + "A_DLY": 1, PREFIX + "A_BIST_EN": 1}
for stem in ("A_", "A_BIST_"):
    for leaf, width in dict(CLK=1, MEN=1, WEN=1, REN=1, ADDR=8, DIN=32, BM=32).items():
        OUTPUTS[PREFIX + stem + leaf] = width
FLOPS = {"$dff", "$sdff", "$sdffe", "$dffe", "$sdffce"}


def prepare(folder, net, cells):
    """Preserve Q aliases and state, including zero-valued flops after reset."""
    def path(p):
        return "/work/" + qualify.literal(p).relative_to(ROOT).as_posix()

    rtl = " ".join(path(folder / "src" / name) for name in qualify.RTL)
    views = (("gold", rtl, "opt"),
             ("gate", path(cells) + "\nread_verilog -sv " + path(net), None),
             ("mutant", path(cells) + "\nread_verilog -sv mutant.v", None))
    gates = """delete t:sg13cmos5l_antennanp t:sg13cmos5l_decap_4 t:sg13cmos5l_decap_8 t:sg13cmos5l_fill_1 t:sg13cmos5l_fill_2
opt_expr
opt_dff"""
    return "".join(f"""read_verilog -sv {path(folder / "src" / (MACRO + ".vh"))}
read_verilog -sv {sources}
hierarchy -check -top {TOP}
proc
flatten
{optimization or gates}
expose -evert {TOP}/t:{MACRO}
splitnets
opt_clean
check -assert
write_json state-{name}.json
design -reset
""" for name, sources, optimization in views)


def state(module):
    """Return each distinct Q bit and all its visible scalar aliases."""
    ports = module["ports"]
    expected = {k: (direction, n) for direction, widths in (("input", INPUTS), ("output", OUTPUTS))
                for k, n in widths.items()}
    require({k: (v["direction"], len(v["bits"])) for k, v in ports.items()} == expected,
            "wrong public or SRAM boundary")
    inputs = [bit for k in INPUTS for bit in ports[k]["bits"]]
    require(len(set(inputs)) == len(inputs) and all(type(b) is int for b in inputs),
            "aliased or constant inputs")
    require(not module.get("memories"), "unexpected internal memory")
    names = {}
    for cell in module["cells"].values():
        kind, wires = cell["type"], cell["connections"]
        if kind not in FLOPS:
            require(kind.startswith("$") and "Q" not in wires and not kind.startswith("$mem"),
                    "unrecognized cell " + kind)
            continue
        require(wires["CLK"] == ports["clk"]["bits"] and int(cell["parameters"]["CLK_POLARITY"], 2) == 1,
                "wrong state clock")
        for q in wires["Q"]:
            require(type(q) is int and q not in names and q not in inputs, "ambiguous state driver")
            names[q] = set()
    for name, net in module["netnames"].items():
        require("init" not in net.get("attributes", {}), "initial state constraint")
        bits = net["bits"]
        if not net["hide_name"] and len(bits) == 1 and bits[0] in names:
            names[bits[0]].add(name)
    require(names and all(names.values()), "unnamed or missing state")
    return names


def expected_relation(key, *, retained=None):
    """Check the correspondence against a separate inventory of both designs."""
    trimmed = key.startswith("trim-")
    key = key.removeprefix("trim-")
    require(key in ("four", "split5"), "unknown state inventory")
    fields = {
        128: "store.word_valid", 32: "store.word_zero", 16: "engine.wait_left",
        8: ("data_store.rx_result data_store.tx_payload data_store.tx_payload_alt "
            "engine.gpio_oe engine.gpio_value engine.pc engine.sampled_inputs engine.shift_rx_data "
            "engine.shift_tx_data engine.wait_failure_pc input_sync.metastability_stage "
            "program_length store.read_address"),
        4: "program_bank", 3: "engine.shift_bits_done engine.shift_rx_pin engine.shift_tx_pin engine.wait_pin",
        2: "engine.state store.read_lane",
        1: ("data_store.rx_valid engine.shift_active engine.shift_msb_first engine.wait_is_input "
            "engine.wait_level engine.wait_timeout_jump engine.wait_timeout_skip program_ready store.read_present"),
    }
    live = {f"{field}[{i}]" if width > 1 else field for width, names in fields.items()
            for field in names.split() for i in range(width)}
    fixed = {"engine.loop_active"} | {f"engine.loop_remaining[{i}]" for i in range(8)}
    # Yosys merged loop_end and loop_start, keeping both names on each bit.
    extra = {f"engine.loop_end[{i}]" for i in range(8)}
    period = {f"engine.shift_period[{i}]" for i in range(16)}
    phase = {"engine.phase_active", "engine.phase_prepared"}
    if key == "four":
        fixed |= period
        extra |= phase
    else:
        live |= phase | {"engine.shift_period[0]"}
        extra |= period - live
    if trimmed:
        fixed = set()
        # After deleting the loops and period, only the unused four-class
        # phase flags can remain as RTL-only state after optimization.
        extra = phase if key == "four" else set()
        if retained is not None:
            require(set(retained) <= extra, "unexpected trimmed RTL state")
            extra = set(retained)
        if key == "split5":
            live.remove("engine.shift_period[0]")
            live.add("engine.delayed_sample")
    paired = sorted(live | fixed)
    indices = [i for i, name in enumerate(paired) if name in fixed]
    result = dict(paired=paired, rtl_only=sorted(extra),
                  zero=dict(gate=indices, gold=indices + list(range(len(paired), len(paired) + len(extra)))))
    if trimmed:
        result["reset_zero"] = True
    return result


def match(key, gold, gate):
    """A bijection on live state. Every unmatched bit needs a zero proof."""
    aliases = {n: q for q, group in gold.items() for n in group}
    pairs = {}
    for q, group in gate.items():
        common = group & aliases.keys()
        require(len({aliases[n] for n in common}) == 1, "missing or ambiguous Q match")
        name = next(iter(common))
        # Either name of the one live period bit can survive synthesis.
        if key == "trim-split5" and "engine.delayed_sample" in gold[aliases[name]]:
            name = "engine.delayed_sample"
        else:
            require(len(common) == 1, "multiple shared names for Q")
        pairs[name] = (aliases[name], q)
    require(len(pairs) == len(gate) == len({v[0] for v in pairs.values()}),
            "incomplete or repeated Q pairing")
    phases = {"engine.phase_active", "engine.phase_prepared"}
    retained = phases & aliases.keys() if key == "trim-four" else None
    relation = expected_relation(key, retained=retained)
    ordered, extra = relation["paired"], relation["rtl_only"]
    require(ordered == sorted(pairs) and all(n in aliases for n in extra), "wrong Q inventory")
    if not key.startswith("trim-"):
        for i in range(8):
            require(aliases.get(f"engine.loop_start[{i}]") == aliases[f"engine.loop_end[{i}]"],
                    "missing merged loop aliases")
    watches = dict(gold=[pairs[n][0] for n in ordered] + [aliases[n] for n in extra],
                   gate=[pairs[n][1] for n in ordered])
    for name, mapping in (("gold", gold), ("gate", gate)):
        require(len(watches[name]) == len(mapping) and set(watches[name]) == set(mapping), "unwatched state")
    return watches, relation


def instrument(module, bits):
    require("watch_q" not in module["netnames"], "watch port collision")
    module["attributes"].pop("top", None)
    module["ports"]["watch_q"] = dict(direction="output", bits=bits)
    module["netnames"]["watch_q"] = dict(hide_name=0, bits=bits, attributes={})
    return module


def miter(watches, relation):
    def short(name):
        return name.removeprefix(PREFIX)

    inputs = [f"input [{n-1}:0] {short(k)}" for k, n in INPUTS.items()]
    msb = sum(OUTPUTS.values()) - 1
    if relation.get("reset_zero"):
        inputs.append("output reset_zero")
    lines = ["module pair(" + ", ".join(inputs) +
             f", output held, linked, joined, pins_ok, output [{msb}:0] differences);"]
    zeros = []
    for side in ("gold", "gate"):
        bits = watches[side]
        ports = [f".\\{k} ({short(k)})" for k in INPUTS]
        for name, n in OUTPUTS.items():
            wire = side + "_" + short(name)
            lines.append(f"wire [{n-1}:0] {wire};")
            ports.append(f".\\{name} ({wire})")
        vector = "{" + ", ".join(side + "_" + short(k) for k in OUTPUTS) + "}"
        lines.append(f"wire [{msb}:0] {side}_pins = {vector};")
        lines.append(f"wire [{len(bits)-1}:0] {side}_q;")
        ports.append(f".watch_q({side}_q)")
        lines.append(f"{side} u_{side}(" + ", ".join(ports) + ");")
        zeros.extend(f"{side}_q[{i}]" for i in relation["zero"][side])
    if relation.get("reset_zero"):
        lines.append("assign reset_zero = ~|{gold_q, gate_q};")
    lines.extend(["assign held = ~|{" + ", ".join(zeros) + "};" if zeros else "assign held = 1'b1;",
                  f"assign linked = gold_q[{len(watches['gate'])-1}:0] == gate_q;",
                  "assign joined = held && linked;",
                  "assign differences = gold_pins ^ gate_pins;",
                  "assign pins_ok = ~|differences;", "endmodule"])
    return "\n".join(lines) + "\n"


SAT = "sat -timeout 180 -enable_undef -set-def-inputs -set-init-def"
JOBS = {
    "reset": "-seq 2 -set-at 1 rst_n 0 -prove-skip 1 -prove joined 1 -verify",
    "constants": "-seq 2 -set-at 1 held 1 -prove-skip 1 -prove held 1 -verify",
    "step": "-seq 2 -set-at 1 joined 1 -prove-skip 1 -prove linked 1 -verify",
    "pins": "-seq 1 -set-at 1 joined 1 -prove pins_ok 1 -verify",
    "witness": "-seq 2 -set-at 1 rst_n 0 -set-at 2 rst_n 1 -set-at 2 ena 1 -set-at 2 joined 1 -show joined",
    "control": ("-seq 2 -set-at 1 rst_n 0 -set-at 2 rst_n 1 -set-at 2 ena 1 "
                "-prove-skip 1 -prove pins_ok 1 -falsify -show pins_ok,differences,rst_n,ena,ui_in,uio_in,A_DOUT"),
}


def obligations(relation=None):
    jobs = dict(JOBS)
    if relation and relation.get("reset_zero"):
        jobs["reset_zero"] = "-seq 2 -set-at 1 rst_n 0 -prove-skip 1 -prove reset_zero 1 -verify"
        if not any(relation["zero"].values()):
            del jobs["constants"]
    return jobs


def solve_script(stem, relation=None):
    commands = [f"read_json {stem}.json", f"read_verilog {stem}-pair.v", "hierarchy -check -top pair",
                "flatten", "opt_clean", "check -assert"]
    for job, opts in obligations(relation).items():
        if (job == "control") == (stem == "mutant"):
            commands.append(f"tee -o {job}.txt {SAT} {opts}")
    return "\n".join(commands) + "\n"


def yosys(out, stem, script):
    (out / (stem + ".ys")).write_bytes(script.encode())
    user = ["--user", f"{os.getuid()}:{os.getgid()}"] if hasattr(os, "getuid") else []
    cmd = ["docker", "run", "--rm", "--network", "none", "--cpus", "1", "--memory", "1500m",
           *user, "--env", "HOME=/tmp", "--mount", f"type=bind,source={ROOT},target=/work,readonly",
           "--mount", f"type=bind,source={out},target=/job", "-w", "/job", qualify.eq.WORKBENCH_IMAGE,
           "yosys", "-s", stem + ".ys"]
    with (out / (stem + ".log")).open("wb") as log:
        subprocess.run(cmd, check=True, stdout=log, stderr=subprocess.STDOUT)


def transcript(raw):
    """Keep the actual queries and solver outcomes, excluding ASCII art and initial-state dumps."""
    prefixes = ("Using SAT solver", "Setting up time step", "Import set-constraint", "Import def constraint",
                "Import proof-constraint", "Imported ", "No constraints for initial state found.",
                "SAT proof finished", "SAT solving finished", "Solving problem with")
    return [line.strip() for line in raw.splitlines()
            if line.startswith(prefixes) or re.match(r"^\s+[12]\s+\\", line)]


def inspect_job(name, lines, relation=None):
    """Read each asserted or assumed equation back from Yosys at the right frame."""
    opts = obligations(relation)[name]
    depth = int(opts.split()[1])
    success = "SAT proof finished - no model found: SUCCESS!"
    counter = "SAT proof finished - model found: FAIL!"
    model = "SAT solving finished - model found:"
    marker = {"control": counter, "witness": model}.get(name, success)
    require([s for s in lines if s.startswith("SAT ")] == [marker], "wrong SAT conclusion " + name)
    require(lines.count("No constraints for initial state found.") == 1 and
            lines.count("Using SAT solver `minisat`.") == 1, "initial state or solver drift")
    steps = [s for s in lines if s.startswith("Setting up time step")]
    require(steps == [f"Setting up time step {i}:" for i in range(1, depth+1)], "missing SAT frame")
    for i, start in enumerate(steps, 1):
        end = lines.index(steps[i]) if i < depth else lines.index(marker)
        frame = lines[lines.index(start)+1:end]
        expected = [fr"Import set-constraint for this timestep: \{n} = 1'{b}"
                    for n, b in re.findall(f"-set-at {i} " + r"(\w+) ([01])", opts)]
        expected += [f"Import def constraint for this timestep: \\{n.removeprefix(PREFIX)}" for n in INPUTS]
        if i > 1 or "-prove-skip" not in opts:
            expected += [fr"Import proof-constraint: \{n} = 1'{b}" for n, b in re.findall(r"-prove (\w+) ([01])", opts)]
        require([s for s in frame if s.startswith("Import ")] == expected, "changed SAT obligation " + name)
        require(sum(bool(re.fullmatch(r"Imported [1-9]\d* cells to SAT database\.", s))
                    for s in frame) == 1, "empty SAT problem")
    if name == "witness":
        require(any(re.fullmatch(r"2\s+\\joined\s+1\s+1\s+1", s) for s in lines), "no reachable joined state")
        return dict(status="SAT")
    if name != "control":
        return dict(status="UNSAT")
    # The mutant must differ at a definite pin immediately after a reset edge.
    rows = [s.split() for s in lines if s.startswith("2 ")]
    values = {r[1][1:]: r[-1] for r in rows}
    widths = dict(pins_ok=1, differences=sum(OUTPUTS.values()), rst_n=1, ena=1, ui_in=8, uio_in=8, A_DOUT=32)
    require(len(rows) == len(widths) and values.keys() == widths.keys() and
            all(re.fullmatch("[01]{%d}" % n, values[k]) for k, n in widths.items()) and
            values["rst_n"] == values["ena"] == "1" and values["pins_ok"] == "0", "bad control trace")
    delta = values.pop("differences")
    pins = {}
    for port, width in OUTPUTS.items():
        mask, delta = int(delta[:width], 2), delta[width:]
        if mask:
            pins[port] = mask
    require(pins, "mutant did not change any pin")
    return dict(status="SAT", differences=pins, frame2={n: int(v, 2) for n, v in values.items()})


def receipt(path, name, relation=None):
    lines = transcript(path.read_text(encoding="utf-8"))
    return dict(log_sha256=digest(path), transcript=lines, **inspect_job(name, lines, relation))


def validate(result, key, engine_sha256, netlist_sha256, model_sha256, mutant_sha256, production_profile):
    """Recheck a compact receipt against the same inputs as its sibling proof."""
    identifiers = dict(engine_sha256=engine_sha256, netlist_sha256=netlist_sha256,
                       model_sha256=model_sha256, mutant_sha256=mutant_sha256, production_profile=production_profile)
    require(mutant_sha256 != netlist_sha256 and all(result[k] == h and re.fullmatch("[a-f0-9]{64}", h)
                                                   for k, h in identifiers.items()), "different proof inputs")
    relation = expected_relation(key, retained=result["relation"]["rtl_only"])
    widths = dict(gate=len(relation["paired"]), gold=len(relation["paired"]) + len(relation["rtl_only"]))
    bench = miter({name: range(width) for name, width in widths.items()}, relation)
    require(result["status"] == "PASS_RESET_LOCKSTEP" and result["variant"] == key and
            result["miter_sha256"] == sha(bench.encode()) and
            result["scripts"] == {k: sha(solve_script(k, relation).encode()) for k in ("gate", "mutant")} and
            json_bytes(result["relation"]) == json_bytes(relation), "inconsistent lockstep relation")
    require(set(result["jobs"]) == set(obligations(relation)), "incomplete lockstep proof")
    for name, job in result["jobs"].items():
        require(re.fullmatch("[a-f0-9]{64}", job["log_sha256"]), "invalid transcript hash")
        observed = inspect_job(name, job["transcript"], relation)
        require({k: v for k, v in job.items() if k not in ("log_sha256", "transcript")} == observed,
                "invalid SAT receipt " + name)
    return dict(status=result["status"], state_bits=widths, zero_bits={k: len(v) for k, v in relation["zero"].items()},
                public_outputs=24, sram_inputs=sum(OUTPUTS.values())-24, shared_read_data=32,
                mutant_differences=result["jobs"]["control"]["differences"])


def run(folder, destination, models=None, *, trimmed=False):
    production = verify()
    experiment = route
    if trimmed:
        from experiments.trimmed import route as experiment
    folder, net, design = qualify.design(folder, variant=experiment)
    key = ("trim-" if trimmed else "") + folder.name
    models = qualify.literal(models or Path("build") / ("equiv-" + key))
    cells = qualify.literal(models / "cells.v")
    out = fresh_output(qualify.literal(destination))
    cell_sha = digest(cells)
    qualify.eq.make_single_gate_mutant(net, out / "mutant.v")
    mutant_sha = digest(out / "mutant.v")
    require(mutant_sha == digest(qualify.literal(models / "mutant.v")) != design["files"]["nl_v"],
            "unexpected inversion control")
    yosys(out, "prepare", prepare(folder, net, cells))

    def read(name):
        return json.loads((out / ("state-" + name + ".json")).read_bytes())["modules"][TOP]

    for stem in ("gate", "mutant"):
        gold, gate = read("gold"), read(stem)
        watches, mapping = match(key, state(gold), state(gate))
        if stem == "gate":
            relation = mapping
            (out / "relation.json").write_bytes(json_bytes(relation))
        require(mapping == relation, "mutation changed the proof relation")
        modules = dict(gold=instrument(gold, watches["gold"]), gate=instrument(gate, watches["gate"]))
        (out / (stem + ".json")).write_bytes(json.dumps(dict(modules=modules)).encode())
        (out / (stem + "-pair.v")).write_bytes(miter(watches, relation).encode())
        print(stem, {k: len(v) for k, v in watches.items()}, flush=True)
        yosys(out, stem, solve_script(stem, relation))
    require(verify() == production and qualify.design(folder, variant=experiment)[2] == design
            and cell_sha == digest(cells)
            and digest(out / "mutant.v") == mutant_sha == digest(models / "mutant.v")
            and digest(out / "gate-pair.v") == digest(out / "mutant-pair.v"),
            "inputs changed")
    ids = dict(engine_sha256=design["engine"], netlist_sha256=design["files"]["nl_v"],
               model_sha256=cell_sha, mutant_sha256=mutant_sha, production_profile=production["profile_sha256"])
    result = dict(status="PASS_RESET_LOCKSTEP", variant=key, **ids, relation=relation,
                  miter_sha256=digest(out / "gate-pair.v"),
                  scripts={k: digest(out / (k+".ys")) for k in ("gate", "mutant")},
                  jobs={name: receipt(out / (name+".txt"), name, relation) for name in obligations(relation)})
    print(validate(result, key, **ids), flush=True)
    (out / "lockstep.json").write_bytes(json_bytes(result))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--models", type=Path, help="directory containing cells.v and mutant.v")
    cli.add_argument("--trimmed", action="store_true", help="use the G36 engine and check every reset value")
    args = cli.parse_args()
    run(args.folder, args.out, args.models, trimmed=args.trimmed)
