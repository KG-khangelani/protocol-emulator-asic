# SPDX-License-Identifier: Apache-2.0
"""Capture an isolated single-clock pulse through three simultaneously running v1 tops."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.interleaved import run as prior
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify
from experiments.single_tick import bound, campaign
from experiments.single_tick.campaign import Trial
from . import certificate, decode

EVIDENCE = ROOT / "evidence/E0110-eight-pins/result.json"


def sources():
    here = Path(__file__).resolve().parent
    files = [ROOT / "docs/specs/single-tick.md", ROOT / "docs/specs/eight-pins.md"]
    files += [bound.HERE / n for n in ("campaign.py", "bound.py", "successors.sv", "bank.sv")]
    files += [here / n for n in ("firmware.py", "decode.py", "certificate.py", "run.py")]
    return {**prior.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in files}}


CASES = dict(
    short=[Trial("first-gap", 0), Trial("first-held", 0, 2), Trial("skew", 17, skew=1),
           Trial("one", 3705), Trial("three", 3705, 3), Trial("four", 3705, 4),
           Trial("repeat", 3705, second=3768), Trial("late-only", 3768),
           Trial("carry", 7412, 5), Trial("last-gap", 14827),
           Trial("wrap", 14827, 4), Trial("wrap-zero", 14829), Trial("wrap-first", 14830)],
    long=[Trial("last", 49_999_999, deadline=decode.READ_TICK),
          Trial("first-gap", 0, deadline=decode.READ_TICK),
          Trial("medium-gap", 49_999_681, deadline=decode.READ_TICK),
          Trial("slow-gap", 49_218_753, deadline=decode.READ_TICK),
          Trial("slow-miss-eight", 24_999_996, 8, deadline=decode.READ_TICK),
          Trial("slow-hit-nine", 24_999_996, 9, deadline=decode.READ_TICK),
          Trial("absent", 0, 0, deadline=decode.READ_TICK)])


def run(directory, *, pdk=None, compare=False):
    production, inputs = verify(), sources()
    out = fresh_output(directory)
    images = decode.programs()
    write_examples(out / "firmware", images)
    schedules = {k: certificate.schedule(p) for k, p in images.items()}
    result = dict(schema="eight-pins-v1", production=production, inputs=inputs, schedules=schedules,
                  mutations={k: certificate.mutations(p) for k, p in images.items()}, model=campaign.model(out, images, CASES, decode),
                  certificate=certificate.certify())
    print(result["certificate"]["status"], result["certificate"]["bounds"], flush=True)
    if pdk:
        result["digital"] = campaign.hardware(out, production, pdk, result["model"], CASES, decode)
    result["status"] = "PASS_EIGHT_PINS_DIGITAL" if pdk else "PASS_EIGHT_PINS_MODEL"
    check(production == verify() and inputs == sources(), "input drift")
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        for key, row in result.items():
            if key != "status" or pdk:
                check(json_bytes(row) == json_bytes(expected[key]), "E0110 mismatch in "+key)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, pdk=args.pdk_root, compare=args.compare)
