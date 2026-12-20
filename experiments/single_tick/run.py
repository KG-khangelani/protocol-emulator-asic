# SPDX-License-Identifier: Apache-2.0
"""Capture an isolated single-clock pulse through three simultaneously running v1 tops."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.interleaved import certificate as raw
from experiments.interleaved import run as prior
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import bound, campaign, certificate, decode
from .campaign import Trial

EVIDENCE = ROOT / "evidence/E0109-single-tick/result.json"


def sources():
    files = [ROOT / "docs/specs/single-tick.md"]
    files += [bound.HERE / n for n in ("campaign.py", "decode.py", "certificate.py", "run.py", "bound.py",
                                       "successors.sv", "bank.sv")]
    return {**prior.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in files}}


CASES = dict(
    short=[Trial("first", 0), Trial("skew", 17, skew=1), Trial("one", 2223), Trial("two", 2223, 2),
           Trial("repeat", 2223, second=2286), Trial("late-only", 2286),
           Trial("last-gap", 17826), Trial("held", 17826, 9), Trial("wrap", 17828)],
    long=[Trial("last", 49_999_999, deadline=decode.READ_TICK), Trial("medium-gap", 49_998_624, deadline=decode.READ_TICK),
          Trial("slow-gap", 49_999_998, deadline=decode.READ_TICK), Trial("absent", 0, 0, deadline=decode.READ_TICK)])


def run(directory, *, pdk=None, compare=False):
    production, inputs = verify(), sources()
    out = fresh_output(directory)
    images = decode.programs()
    write_examples(out / "firmware", images)
    schedules = {k: raw.certify(p) for k, p in images.items()}
    result = dict(schema="single-tick-v1", production=production, inputs=inputs, schedules=schedules,
                  mutations={k: raw.mutations(p) for k, p in images.items()}, model=campaign.model(out, images, CASES, decode),
                  certificate=certificate.certify())
    print(result["certificate"]["status"], result["certificate"]["restricted_bound"], flush=True)
    if pdk:
        result["digital"] = campaign.hardware(out, production, pdk, result["model"], CASES, decode)
    result["status"] = "PASS_SINGLE_TICK_DIGITAL" if pdk else "PASS_SINGLE_TICK_MODEL"
    check(production == verify() and inputs == sources(), "input drift")
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        for key, row in result.items():
            if key != "status" or pdk:
                check(json_bytes(row) == json_bytes(expected[key]), "E0109 mismatch in "+key)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, pdk=args.pdk_root, compare=args.compare)
