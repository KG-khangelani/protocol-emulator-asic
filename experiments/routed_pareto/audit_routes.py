# SPDX-License-Identifier: Apache-2.0
"""Recompute the E0092 audit from a small capture or collect the original routes."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import zipfile

from experiments.protocol_pack.run import ROOT, digest, fresh_output
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import run_routed_pareto as flow
from .quality import CORNERS, metric, quality, violations

E47 = ROOT / "evidence/E0047-g4-submission-candidate/ci-43543626249/14094913228.zip"
ZIP_DIGEST = "75f774cc87c3c535a9eb8e360d3a514c27ca95c3051f7c6fd1a155c81c5d61e2"
E72 = ROOT / "evidence/E0072-isa-pareto-ablation/pareto_report.json"
E75 = ROOT / "evidence/E0075-routed-cmos5l-pareto/result.json"
E91 = ROOT / "evidence/E0091-resident-io/result.json"
E92 = ROOT / "evidence/E0092-routed-controls"
TOP = "tt_um_khangelani_protocol_emulator"
FINAL = {"nl_v": f"nl/{TOP}.nl.v", "spef": f"spef/nom/{TOP}.nom.spef",
         "sdc": f"sdc/{TOP}.sdc", "def": f"def/{TOP}.def", "gds": f"gds/{TOP}.gds"}
REFERENCE = "v0.1.0-submitted"
GPIO = "gpio_only_5op_floor"
FIVE = ("original", "resizer", "six", "buffered")
ARCHIVED = flow.DEFAULT_ROUTED_VARIANTS
EXPERIMENTS = (*ARCHIVED, *FIVE)


def require(test, message):
    if not test:
        raise ValueError(message)


def load(file):
    return json.loads(file.read_bytes())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def submitted():
    require(digest(E47) == ZIP_DIGEST, "unknown G4 package")
    with zipfile.ZipFile(E47) as archive:
        def read(name):
            return archive.read("runs/wokwi/" + name)

        return {
            "metrics": read("final/metrics.json").decode(),
            "reports": {k: read(f"60-openroad-stapostpnr/{k}/checks.rpt").decode() for k in CORNERS},
            "files": {k: sha(read("final/" + name)) for k, name in FINAL.items()},
        }


def read_wires(spef):
    """Reported wire capacitance excludes pin loads and differs from the STA rule check."""
    require("*C_UNIT 1 PF" in spef.upper(), "unexpected SPEF units")
    totals = dict(re.findall(r"\*D_NET \*(\d+) (\S+)", spef))
    indices = re.findall(r"^\*(\d+) store\\\.memory_data\\\[(\d+)\\\]", spef, re.M)
    caps = {idx: float(totals[net]) for net, idx in indices}
    require(set(caps) == set(map(str, range(32))), "incomplete SRAM read nets")
    return caps


def fanout_components(netlist, report):
    """Keep diode loads in the limit and identify them for the route comparison."""
    drivers = re.findall(r"^(\w+)/X\s+8\s+9\s+\(VIOLATED\)", report, re.M)
    components = {}
    for driver in drivers:
        pattern = rf"sg13cmos5l_\S+ {driver} \([^;]*?\.X\(([^)]+)\)"
        nets = re.findall(pattern, netlist)
        require(len(nets) == 1, "ambiguous fanout driver")
        endpoints = re.findall(r"sg13cmos5l_(\S+) (\S+) \([^;]*?\(" + re.escape(nets[0]) + r"\)", netlist)
        loads = {name: cell for cell, name in endpoints if name != driver}
        require(len(loads) == 9, "fanout and netlist disagree")
        components[driver] = dict(net=nets[0].strip(), loads=loads)
    return components


def capture(folder: Path, proof=None, replay=None):
    """Read a completed, local route. Do not stage an engine or execute its files."""
    src = folder / "src"
    run = src / "runs/routed"
    for name in flow.STATIC_SRC_FILES:
        require(digest(src / name) == digest(ROOT / "src" / name), f"changed source {name}")
    for name in flow.PLUGIN_FILES:
        require(digest(folder / name) == digest(ROOT / name), f"changed plugin {name}")

    def one(pattern):
        files = list(run.glob(pattern))
        require(len(files) == 1, f"expected one {pattern} in {run}")
        return files[0].read_bytes().decode()

    cfg = load(src / "config_routed.json")
    require(cfg["CLOCK_PERIOD"] == 20 and cfg["DIE_AREA"] == "0 0 1724.16 710.64", "geometry")
    data = dict(
        engine=digest(src / "m1_engine.v"),
        files={k: digest(run / "final" / name) for k, name in FINAL.items()},
        metrics=one("final/metrics.json"),
        reports={k: one(f"*-openroad-stapostpnr/{k}/checks.rpt") for k in CORNERS},
        config=cfg, power={})
    for step in ("openroad-generatepdn", "project-checksrampower", "openroad-irdropreport"):
        log = one(f"*-{step}/{step}.log")
        data["power"][step] = [line for line in log.splitlines()
                               if "PSM-0040]" in line or "[ERROR PSM-0069]" in line]
    if (folder / "pin_buffers.tcl").exists():
        from .repair import pin_script, pin_plugin
        log = one("*-experiment-pinbuffers/experiment-pinbuffers.log")
        data["buffers"] = [line for line in log.splitlines() if line.startswith("INSERTED_RESIDENT_BUFFER ")]
        require((folder / "pin_repair.py").read_text() == pin_plugin(wide=len(data["buffers"]) == 11),
                "changed buffer step")
        require((folder / "pin_buffers.tcl").read_text() == pin_script(wide=len(data["buffers"]) == 11),
                "changed pin script")
    if folder.name == GPIO:
        data["read_wire_pf"] = read_wires(one("final/" + FINAL["spef"]))
    elif folder.name in ARCHIVED:
        data["fanout"] = fanout_components(one("final/" + FINAL["nl_v"]), data["reports"][CORNERS[0]])
    if proof and replay:
        data.update(equivalence=load(proof / "equivalence.json"), replay=load(replay / "replay.json"))
    return data


def verify_logic(data, stimulus):
    identity = data["files"]["nl_v"]
    eq, gate = data["equivalence"], data["replay"]
    success, control = eq["actual"], eq["control"]
    require(eq["engine_sha256"] == data["engine"] and
            success["netlist_sha256"] == identity == gate["netlist_sha256"], "unmatched netlists")
    require(success["status"] == "PROVEN_EQUIVALENT" and success["rc"] == 0 and
            success["equiv_cells_total"] == success["equiv_cells_proven"] > 0 and
            success["equiv_cells_unproven"] == 0, "incomplete equivalence")
    require(control["status"] == "MUTANT_CAUGHT_UNPROVEN" and
            control["netlist_sha256"] != identity and control["rc"] != 0 and
            control["equiv_cells_total"] == control["equiv_cells_proven"] +
            control["equiv_cells_unproven"] and control["equiv_cells_unproven"] > 0,
            "no mutation sensitivity")
    expected = {k: stimulus[k] for k in ("events", "uart")}
    require(gate["status"] == "PASS_ROUTED_RESIDENT_REPLAY" and gate["vectors"] == expected,
            "resident replay mismatch")
    return dict(proven=success["equiv_cells_proven"], mutant_unproven=control["equiv_cells_unproven"],
                edges=sum(v["edges"] for v in expected.values()))


def assess(label, data, original, variants, stimulus):
    is_reference = label == REFERENCE
    files = data["files"]
    require(set(files) == set(FINAL) and files["sdc"] == original[REFERENCE]["inputs_sha256"]["sdc"],
            "inconsistent route inputs")
    if not is_reference:
        engine = variants[GPIO if label in FIVE else label]["m1_engine_sha256"]
        require(data["engine"] == engine, "engine outside E0072")
        for rail in ("VPWR", "VGND"):
            for step in ("project-checksrampower", "openroad-irdropreport"):
                require(any(f"All shapes on net {rail} are connected." in line for line in data["power"][step]),
                        "missing power connectivity")
    raw = json.loads(data["metrics"])
    status = quality(raw, drc="magic" if is_reference else "klayout")
    pins = {}
    for k, row in status["corners"].items():
        report = data["reports"][k]
        require(f" {k} Corner " in report, f"wrong corner for {k}")
        pins[k] = violations(report, row)
    result = dict(files=files, metrics_sha256=sha(data["metrics"].encode()), quality=status,
                  pin_violations=pins,
                  ff=metric(raw, "design__instance__count__class:sequential_cell"),
                  cells_um2=metric(raw, "design__instance__area__stdcell", count=False),
                  macro_um2=metric(raw, "design__instance__area__macros", count=False),
                  die_um2=metric(raw, "design__die__area", count=False),
                  wire_um=metric(raw, "route__wirelength", count=False),
                  unannotated_before_filter=metric(raw, "timing__unannotated_net__count"))
    if label in original:
        reference = original[label]
        for kind, value in reference["inputs_sha256"].items():
            require(files[kind] == value, f"{kind} outside E0075")
        if not is_reference:
            require(files["gds"] == reference["gds_sha256"], "GDS outside E0075")
        require(result["cells_um2"] == reference["flow_metrics"]["stdcell_area_um2"] and
                result["wire_um"] == reference["flow_metrics"]["routed_wirelength_um"], "area or wire mismatch")
        for key, row in status["corners"].items():
            timing = reference["corners"][key]["baseline_20ns"]
            for kind in ("setup", "hold"):
                require(abs(timing[kind + "_worst_slack_ns"] - row[kind + "_ns"]) <= 0.000051,
                        "STA mismatch with E0075")
    if label in ("original", "buffered"):
        result["logic"] = verify_logic(data, stimulus)
    if label in ("six", "buffered"):
        result["added_buffers"] = len(set(data["buffers"]))
        require(result["added_buffers"] == (6 if label == "six" else 11), "wrong buffer count")
    if label in ARCHIVED:
        counts = {k: list(v["loads"].values()).count("antennanp") for k, v in data["fanout"].items()}
        require(len(counts) == status["worst"]["fanout"], "missing fanout component list")
        result["diodes_in_fanout"] = counts
    return result


def collect(out, archives, work, verification):
    out = fresh_output(out)
    for label in EXPERIMENTS:
        if label in ARCHIVED:
            data = capture(archives / label)
        else:
            route = {"original": "resident", "resizer": "repair-gpio",
                     "six": "pin-gpio", "buffered": "wide-gpio"}[label]
            suffix = {"original": "floor", "buffered": "clean"}.get(label)
            folders = [verification / (p + suffix) for p in ("equiv-", "replay-")] if suffix else []
            data = capture(work / route / GPIO, *folders)
        (out / f"{label}.json.gz").write_bytes(gzip.compress(json_bytes(data), mtime=0))
    return out


def replay_audit(directory):
    lock = verify()
    original = load(E75)
    variants = load(E72)["variants"]
    stimulus = load(E91)["model"]["vectors"]
    inputs = {REFERENCE: submitted()}
    for label in EXPERIMENTS:
        with gzip.open(directory / f"{label}.json.gz", "rb") as handle:
            raw = handle.read(512 * 1024 + 1)
        require(len(raw) <= 512 * 1024, "capture too large")
        inputs[label] = json.loads(raw)
    from .repair import OPTIONS
    require(inputs["buffered"]["config"] == inputs["six"]["config"] == inputs["original"]["config"] and
            inputs["resizer"]["config"] == {**inputs["original"]["config"], **OPTIONS},
            "unmatched repair settings")
    selected = {f"A_DOUT[{k}]" for k, v in inputs["original"]["read_wire_pf"].items() if v > .040}
    require({line.split()[2] for line in inputs["buffered"]["buffers"]} == selected | {"A_DIN[23]"},
            "wrong high-capacitance read net selection")
    results = {}
    for label, data in inputs.items():
        row = assess(label, data, original, variants, stimulus)
        row["capture_sha256"] = sha(json_bytes(data))
        results[label] = row
    submitted_nl = results[REFERENCE]["files"]["nl_v"]
    require(submitted_nl == lock["qualified_netlist_sha256"], "unrecognized submission")
    for name in ("die_um2", "macro_um2"):
        require(len({row[name] for row in results.values()}) == 1, f"different {name}")
    sources = [E72, E75, E91, ROOT / "tools/production-profile.json",
               ROOT / "experiments/formal_eqy/run_eqy.py", ROOT / "experiments/silicon_characterization/analyze_v010.py",
               ROOT / "experiments/isa_pareto/run_pareto.py", flow.TEMPLATE_DEF_GZ]
    sources.extend(ROOT / name for name in flow.PLUGIN_FILES)
    sources.extend(Path(__file__).resolve().with_name(name) for name in (
        "audit_routes.py", "quality.py", "run_routed_pareto.py", "repair.py", "pin_repair.py",
        "pin_buffers.tcl", "equivalence.py", "replay_resident.py"))
    return dict(schema="routed-controls-v1", production_profile=lock["profile_sha256"],
                g4_zip=ZIP_DIGEST, librelane=flow.LIBRELANE_IMAGE, pdk=flow.PDK_BASE,
                inputs={p.relative_to(ROOT).as_posix(): digest(p) for p in sources}, routes=results)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, help="capture original measurements to a fresh build directory")
    cli.add_argument("--archives", type=Path, default=flow.ROUTED_WORK_ROOT)
    cli.add_argument("--work", type=Path, default=flow.ROUTED_WORK_ROOT)
    cli.add_argument("--verification", type=Path, default=ROOT / "build")
    args = cli.parse_args()
    directory = collect(args.out, args.archives, args.work, args.verification) if args.out else E92
    result = replay_audit(directory)
    for label, row in result["routes"].items():
        print(label, row["quality"]["status"], row["quality"]["worst"])
    if args.out:
        (directory / "result.json").write_bytes(json_bytes(result))
        print("Captured measurements", directory)
    else:
        require(json_bytes(result) == (directory / "result.json").read_bytes(), "E0092 drift")
        print("Reproduced E0092 including failing routes.")


if __name__ == "__main__":
    main()
