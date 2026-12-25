# SPDX-License-Identifier: Apache-2.0
"""Exercise generated images at the public pins on both RTL tools and the submitted netlist."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.protocol_pack.run import DEFAULT_G4_ZIP, NETLIST_MEMBER, prepare_models, run_cmd
from tools.event_program import build
from tools.production_sram import verify


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main(out):
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    production = verify(ROOT)
    models = prepare_models(out, production)
    costs = {name: build(Path(__file__).with_name(name + ".json"), out / name)
             for name in ("detector", "feed_fixture")}
    with zipfile.ZipFile(DEFAULT_G4_ZIP) as zf:
        raw = zf.read(NETLIST_MEMBER)
    if digest(raw) != production["qualified_netlist_sha256"]:
        raise ValueError("submitted netlist digest mismatch")
    netlist = out / "submitted.v"
    netlist.write_bytes(raw)
    pdk = out / "pdk"
    cell_dir = pdk / "ihp-sg13cmos5l/libs.ref"
    subprocess.run([sys.executable, str(ROOT / "evidence/E0049-review-council/panel-c/fetch_pdk_models.py"),
                    "--out", str(cell_dir)], check=True)
    receipts = {}
    reference = None
    for label, sim in (("icarus_rtl", "icarus"), ("verilator_rtl", "verilator"), ("submitted_netlist", "icarus")):
        stage = out / label
        stage.mkdir()
        trace = stage / "trace.json"
        command = ["make", "-C", "test", "GENERAL_IO=yes", "G2_CURRENT=yes", "G2_SRAM=yes",
                   f"SRAM_MODEL_DIR={models}", f"SIM={sim}", f"SIM_BUILD={stage / 'sim'}",
                   "COCOTB_TEST_MODULES=test_event_program_public", f"COCOTB_RESULTS_FILE={stage / 'results.xml'}",
                   "FST=", "COCOTB_PLUSARGS=+NO_DUMP"]
        if label == "submitted_netlist":
            command += ["GATES=yes", f"GATE_LEVEL_NETLIST={netlist}", f"PDK_ROOT={pdk}"]
        run_cmd(command, stage, "pins", 600, dict(os.environ, EVENT_TRACE=str(trace), COCOTB_RANDOM_SEED="20261203"))
        cases = ET.parse(stage / "results.xml").findall(".//testcase")
        if len(cases) != 1 or cases[0].get("name") != "event_programs_reload" or len(cases[0]):
            raise ValueError(f"missing, skipped or failed public-pin test on {label}")
        restart = out / (label + "-restart")
        restart.mkdir()
        command[command.index("COCOTB_TEST_MODULES=test_event_program_public")] = "COCOTB_TEST_MODULES=test_host_restart_public"
        command[command.index(f"COCOTB_RESULTS_FILE={stage / 'results.xml'}")] = f"COCOTB_RESULTS_FILE={restart / 'results.xml'}"
        run_cmd(command, restart, "pins", 600, dict(os.environ, COCOTB_RANDOM_SEED="20261203"))
        cases = ET.parse(restart / "results.xml").findall(".//testcase")
        if len(cases) != 1 or cases[0].get("name") != "resident_restart_at_public_pins" or len(cases[0]):
            raise ValueError(f"missing, skipped or failed restart test on {label}")
        data = trace.read_bytes()
        rows = json.loads(data)
        if len({r["case"] for r in rows}) != 10 or len(rows) != 10:
            raise ValueError("incomplete fixture coverage")
        if reference is not None and data != reference:
            raise ValueError(f"public traces differ on {label}")
        reference = data
        receipts[label] = digest(data)
    report = {"profile_sha256": production["profile_sha256"], "netlist_sha256": digest(raw),
              "programs": costs, "public_trace_sha256": receipts,
              "cases": [{k: v for k, v in r.items() if k != "trace"} for r in rows]}
    (out / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"PASS: {len(rows)} cases on each of {len(receipts)} backends")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    main(parser.parse_args().out)
