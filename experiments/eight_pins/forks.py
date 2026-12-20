# SPDX-License-Identifier: Apache-2.0
"""Replay every isolated one-clock onset as a branch of the full public RTL."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess

from experiments.arrival.stimulus import boot_rows
from experiments.protocol_pack.run import ROOT, digest, fresh_output, prepare_models, run_cmd
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import decode, firmware, run

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "forks.cpp"
RECORD = run.EVIDENCE.with_name("forks.json")
OPTIONS = ["--cc", "--exe", "--build", "--savable", "--prefix", "Vchip",
           "--top-module", "tt_um_khangelani_protocol_emulator", "-j", "1", "-CFLAGS", "-O3",
           "-Wno-TIMESCALEMOD", "-Wno-WIDTHEXPAND", "-Wno-WIDTHTRUNC", "-DFUNCTIONAL", "-DSYNTHESIS"]


def sources():
    extra = (SOURCE, HERE / "device.hpp", HERE / "forks.py", run.EVIDENCE)
    return {**run.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in extra}}


def stimulus(control):
    programs = firmware.programs()
    if control:
        programs["medium"] = firmware.medium(45)
    steps = boot_rows(programs)
    rows = []
    for name in decode.THREE:
        data = steps[name]
        check(0 < len(data) <= 1066 and data[0] == "000000000000", "bad load")
        rows.append([data[0]]*(1066-len(data))+data)
    lines = [" ".join(group) for group in zip(*rows)]
    if not control:
        # Predictions are assertions only. The C++ driver chooses extra
        # branches exclusively from observed HALTs and checks actual aliases.
        for key in decode.THREE:
            table = decode.tables()[key]
            lines.append(f"{table.period} {len(table.bins)}")
            lines.extend(f"{b.lo} {b.first} {b.hi} {b.pc} {b.count}" for b in table.bins)
    return ("\n".join(lines)+"\n").encode("ascii")


def expected(cert, control):
    """Count every rising edge, including restored quiet prefixes and public PC reads."""
    progress = [f"PROGRESS {n}" for n in range(5_000_000, decode.HORIZON+1, 5_000_000)]
    base = 3*(1066+7+decode.READ_TICK+1)+1
    if control:
        lines = ["ALIAS 781246 39062503 94 397 -1"]
        branches, joined, count = 6, 2, base+6*5+2*3
    else:
        lines = []
        branches, joined, count = 0, 0, base
        gaps = cert["exceptional_onsets"]
        check(gaps == 44090 and cert["distinct_nonempty_codes"] == decode.HORIZON+gaps and
              [r["high_ticks"] for r in cert["durations"]] == list(range(1, 10)), "wrong certificate")
        for row in cert["durations"]:
            d = row["high_ticks"]
            m, s = row["medium_missed"], row["slow_missed"]
            probes = 3*(decode.HORIZON if d == 1 else gaps)
            branches += probes
            joined += m+s
            count += probes*(d+4)+(m+s)*(d+2)
            lines.append(f"MISSES {d} {m} {s}")
        lines.append(f"ENUMERATED {decode.HORIZON} {gaps} {decode.HORIZON+gaps}")
    lines += ["ABSENT -1 -1 7 63 50000008", f"CHECKED {branches} {joined} {count}"]
    return dict(lines=progress+lines, forks=branches, rejoins=joined, rising_edges=count)


def audit(record, production):
    original = json.loads(run.EVIDENCE.read_bytes())
    check(original["status"] == "PASS_EIGHT_PINS_DIGITAL" and original["inputs"] == run.sources()
          and original["production"] == production, "unverified G38")
    check(record["schema"] == "g38-forks-v1" and record["status"] == "PASS_EVERY_ONSET_RTL"
          and record["production"] == production and record["inputs"] == sources()
          and record["options"] == OPTIONS and record["verilator"] == original["digital"]["build"]["versions"]["verilator"],
          "different inputs or simulator")
    from hashlib import sha256
    for name, control in (("onsets", False), ("collision", True)):
        report = expected(original["certificate"], control)
        report["stimulus_sha256"] = sha256(stimulus(control)).hexdigest()
        check(json_bytes(record[name]) == json_bytes(report), "incomplete "+name)


def capture(out, compare=False):
    production, inputs = verify(), sources()
    path = fresh_output(out)
    models = prepare_models(path, production)
    rtl = [str(ROOT / "src" / n) for n in sorted(production["source_sha256"])]
    memory = [str(models / n) for n in sorted(production["model_sha256"])]
    original = json.loads(run.EVIDENCE.read_bytes())
    version = subprocess.check_output(["verilator", "--version"], text=True).splitlines()[0]
    result = dict(schema="g38-forks-v1", production=production, inputs=inputs,
                  options=OPTIONS, verilator=version)
    binary = path / "probe"
    run_cmd(["verilator", *OPTIONS, "--Mdir", str(path / "obj"), "-o", str(binary),
             f"-I{ROOT/'src'}", *memory, *rtl, str(SOURCE)], path, "compile", 600)
    for name, control in (("collision", True), ("onsets", False)):
        data = path / (name+".txt")
        data.write_bytes(stimulus(control))
        initial = digest(data)
        print("Starting", name, initial, flush=True)
        run_cmd([str(binary), str(data), str(decode.HORIZON), str(int(control))], path, name, 7200)
        lines = (path / (name+".log")).read_text(encoding="ascii").splitlines()
        row = expected(original["certificate"], control)
        check(initial == digest(data) and lines == row["lines"], "different "+name+" observations")
        result[name] = dict(**row, stimulus_sha256=initial)
        print(name, *lines[-3:], flush=True)
    result["status"] = "PASS_EVERY_ONSET_RTL"
    audit(result, verify())
    payload = json_bytes(result)
    if compare:
        check(payload == RECORD.read_bytes(), "different fork receipt")
    (path / "forks.json").write_bytes(payload)
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, help="new directory below build/ for a full run in the workbench")
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    if args.out:
        capture(args.out, args.compare)
    else:
        audit(json.loads(RECORD.read_bytes()), verify())
        print("PASS_EVERY_ONSET_RECEIPT")
