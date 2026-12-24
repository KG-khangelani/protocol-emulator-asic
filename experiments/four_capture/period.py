# SPDX-License-Identifier: Apache-2.0
"""Verify periodic reuse on actual loaded RTL and enumerate both terminal code spaces."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from experiments.arrival.decode import layout
from experiments.arrival.stimulus import boot_rows
from experiments.eight_pins import forks
from experiments.protocol_pack.run import ROOT, digest, fresh_output, prepare_models, run_cmd
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import certificate, firmware, run

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "period.cpp"
RECORD = run.EVIDENCE.with_name("period.json")
WARM = 8


def sources():
    extra = (SOURCE, HERE / "period.py", forks.HERE / "device.hpp", forks.HERE / "forks.py")
    return {**run.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in extra}}


def stimulus():
    images = dict(run.programs(), shortened=firmware.medium(first=1085))
    loads = boot_rows(images)
    lines = []
    for name in (*run.LANES, "shortened"):
        data = loads[name]
        check(0 < len(data) <= 1066 and data[0] == "000000000000", "invalid boot")
        lines.extend([data[0]]*(1066-len(data))+data)
        if name != "shortened":
            table = layout(images[name])
            lines.append(f"{table.period} {len(table.bins)}")
            lines.extend(f"{b.lo} {b.first} {b.hi} {b.pc} {b.count}" for b in table.bins)
    return ("\n".join(lines)+"\n").encode("ascii")


def expected(cert):
    """Count simulated edges, including each extra quiet suffix on a miss."""
    lines, representatives = [], 0
    for name, p in zip(run.LANES, (63, 62, 61, 239398, 59, 5)):
        gaps = 14 if name == "medium" else 0
        lines.append(f"CYCLE {name} {p} {p+WARM} {gaps}")
        representatives += p+WARM
    # Quiet representatives + complete shortened control through tick 240479.
    edges = 7*(1066+7)+representatives+240480+2*5
    branches, rejoins = 2, 0
    for d in range(1, 6):
        probes = representatives if d == 1 else 14
        misses = sum(max(0, width+1-d) for width in (3, 4, 3, 4))
        branches += probes
        rejoins += misses
        edges += probes*(d+4)+misses*(d+2)
    values = [r["medium_missed"] for r in cert["durations"]]
    check(values == [2922, 2087, 1252, 417, 0] and cert["distinct_ticks"] == 50_000_000
          and cert["five"]["distinct_codes_including_absence"] == 50_000_001
          and cert["distinct_nonempty_codes"] == 50_002_922
          and cert["controls"]["shortened"]["alias"] == [2213, 240479], "unexpected certificate")
    lines.extend(["ALIAS 2213 240479 14", "MISSES 2922 2087 1252 417 0",
                  "FOUR 50000000 50002922", "FIVE 50000000 50000000",
                  f"CHECKED {branches} {rejoins} {edges}"])
    return dict(lines=lines, quiet_prefix=WARM, representatives=representatives,
                forks=branches, rejoins=rejoins, rising_edges=edges,
                stimulus_sha256=sha256(stimulus()).hexdigest())


def audit(record, production):
    anchor = json.loads(run.EVIDENCE.read_bytes())
    check(anchor["status"] == "PASS_FOUR_CAPTURE_DIGITAL" and anchor["inputs"] == run.sources()
          and anchor["production"] == production, "unverified G39")
    check(record["schema"] == "g39-period-v1" and record["status"] == "PASS_PERIODS_RTL"
          and record["production"] == production and record["inputs"] == sources()
          and record["options"] == forks.OPTIONS
          and record["verilator"] == anchor["digital"]["build"]["versions"]["verilator"],
          "different inputs or simulator")
    check(json_bytes(record["cycles"]) == json_bytes(expected(anchor["certificate"])),
          "incomplete period receipt")


def capture(out, compare=False):
    production, inputs = verify(), sources()
    path = fresh_output(out)
    models = prepare_models(path, production)
    rtl = [str(ROOT / "src" / n) for n in sorted(production["source_sha256"])]
    memory = [str(models / n) for n in sorted(production["model_sha256"])]
    binary = path / "measure"
    version = subprocess.check_output(["verilator", "--version"], text=True).splitlines()[0]
    run_cmd(["verilator", *forks.OPTIONS, "--Mdir", str(path / "obj"), "-o", str(binary),
             f"-I{ROOT/'src'}", *memory, *rtl, str(SOURCE)], path, "compile", 600)
    data = path / "boot.txt"
    result = expected(certificate.certify())
    data.write_bytes(stimulus())
    check(digest(data) == result["stimulus_sha256"], "different stimulus")
    run_cmd([str(binary), str(data)], path, "cycles", 600)
    lines = (path / "cycles.log").read_text(encoding="ascii").splitlines()
    check(digest(data) == result["stimulus_sha256"] and lines == result["lines"], "different observations")
    print(*lines, sep="\n")
    record = dict(schema="g39-period-v1", production=production, inputs=inputs, options=forks.OPTIONS,
                  verilator=version, cycles=result, status="PASS_PERIODS_RTL")
    check(verify() == production and sources() == inputs, "input drift")
    payload = json_bytes(record)
    if compare:
        audit(record, production)
        check(payload == RECORD.read_bytes(), "different period receipt")
    (path / "period.json").write_bytes(payload)
    print(record["status"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    if args.out:
        capture(args.out, args.compare)
    else:
        audit(json.loads(RECORD.read_bytes()), verify())
        print("PASS_PERIOD_RECEIPT")
