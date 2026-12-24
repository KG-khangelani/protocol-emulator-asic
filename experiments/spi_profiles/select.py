# SPDX-License-Identifier: Apache-2.0
"""Emit a measured v1 SPI program and readback plan under a fresh build/ directory."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from experiments.protocol_pack.run import digest, fresh_output
from experiments.resident_io.build import Program
from experiments.resident_io.traces import check
from experiments.spi_aperture import run as aperture
from tools.assembler import assemble, json_bytes, load_plan, program_bytes
from tools.production_sram import verify
from .catalog import OPS, EVIDENCE, choose, portfolio, verify_catalogue

REASONS = {
    "indistinguishable_requests": "At 30 ticks the shortest bit can carry no guaranteed data.",
    "strict_timing_conflict": "Tick 29 conflicts with the 20-sample stall protection and CS release deadline.",
    "insufficient_classes": "No allowed instruction subset can meet these timing and data requirements.",
    "no_tested_fit": "The tested images do not fit this request. A different program might fit.",
}


def configure(profile, reply):
    check(type(reply) is int and 0 <= reply <= 255, "TX0 must be a byte")
    program = profile.program
    text, count = re.subn(r"^\.data TX0 \S+$", f".data TX0 0x{reply:02x}", program.source, flags=re.M)
    check(count == 1, "ambiguous TX0 initializer")
    image = assemble(text)
    check(program_bytes(image) == program_bytes(program.image) and
          load_plan(image) == load_plan(program.image, payloads={"TX0": reply}), "reply changes code or load plan")
    return Program(text, image, dict(program.params, tx0=reply))


def choose_verified(out, *, reply, **query):
    profiles, production = portfolio(), verify()
    previous = json.loads(aperture.EVIDENCE.read_bytes())
    record = json.loads(EVIDENCE.read_bytes())
    verify_catalogue(profiles, previous, production, record=record)
    reason, profile = choose(profiles, **query)
    if not profile:
        return dict(status=reason, reason=REASONS[reason])
    program = configure(profile, reply)
    plan = load_plan(program.image)
    selection = dict(status="selected", query=dict(query, allowed=sorted(query.get("allowed", OPS))),
                     name=profile.name, program=profile.record(), tx0=reply,
                     selected_source_sha256=program.image["source_sha256"],
                     load_plan_sha256=hashlib.sha256(json_bytes(plan)).hexdigest(),
                     catalogue_sha256=digest(EVIDENCE), interface_id="0x22",
                     half_widths=[15, 16], idle_before_select=5, trailer=16, retry_idle=8,
                     cs_high_release_public=6, maximum_selected_stationary_to_halt_public=95,
                     acceptance="Require DONE and HALT before consuming RX-valid and RX.",
                     scope="Synchronous digital fixture. Pad timing and electrical operation are unmeasured.")
    destination = fresh_output(out)
    program.write(destination / "firmware")
    check(digest(destination / "firmware/load-plan.json") == selection["load_plan_sha256"]
          and digest(destination / "firmware/program.bin") == program.image["binary_sha256"],
          "exported image or plan changed")
    (destination / "selection.json").write_bytes(json_bytes(selection))
    return selection


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--first-valid", type=int, default=0, help="first reliable raw MOSI tick in each bit")
    parser.add_argument("--stationary", type=int, default=20, help="20..33 synchronized SCK samples to release")
    parser.add_argument("--max-words", type=int, default=128)
    parser.add_argument("--available", nargs="+", choices=OPS, default=OPS)
    parser.add_argument("--minimize", choices=("classes", "words"), default="classes")
    parser.add_argument("--tx0", type=lambda x: int(x, 0), default=0xa5, help="reply byte, decimal or 0x-prefixed")
    opts = parser.parse_args(argv)
    try:
        result = choose_verified(opts.out, reply=opts.tx0, k=opts.first_valid, allowed=opts.available,
                                 words=opts.max_words, stationary=opts.stationary, minimize=opts.minimize)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Cannot verify or export the selection. {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "selected" else 2


if __name__ == "__main__":
    raise SystemExit(main())
