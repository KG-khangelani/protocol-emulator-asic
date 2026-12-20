# SPDX-License-Identifier: Apache-2.0
"""Requalify the compact witnesses and enumerate admission at full memory capacity."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.four_op.workloads import comparison
from experiments.protocol_pack.run import fresh_output
from experiments.resident_io.build import write_examples
from experiments.resident_io.spi import check_transfer, frame
from experiments.resident_io.traces import Trace, check
from experiments.spi_aperture import run as previous
from experiments.spi_aperture.workloads import matched, perturb
from experiments.subset_frontier.workloads import start
from experiments.token_stream.hdl import compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import catalog, proof
from .select import configure


def boundary(trace, k):
    """Break individual bits on purpose by moving validity one tick too late."""
    cases, errors = 0, 0
    # Mix both widths and both replies. Preserve a single load and change
    # only TX0 between requests. Test the interior jitter threshold too.
    for pattern in (0, 1, 0x55, 0x5a, 0xa5, 0x80, 0xfe, 0xff):
        widths = tuple(x for i in range(8) for x in
                       (15+(pattern >> (7-i) & 1), 15+(pattern >> i & 1)))
        for prefix in (k, k+1):
            expected = 0 if prefix == k else 255 if k == 2 else pattern ^ 255
            tx, byte = pattern ^ 0xb3, pattern ^ 0x69
            start(trace, tx)
            check_transfer(trace.run(perturb(byte, widths, prefix)), tx, widths)
            received = trace.edge(4, ui=0x62).status
            check(received == byte ^ expected and trace.edge(4, ui=0x63).status == 1,
                  ("boundary changed", k, pattern, prefix))
            cases += 1
            errors += expected.bit_count()
    return dict(threshold_probes=cases, intentionally_wrong_bits=errors)


def mutant(out, program):
    """Omit a single CS check, then send a legal parked interruption."""
    from tools.assembler import assemble
    from .loop import BLANK, GUARD
    # Omit the second guard. The first legal
    # interruption in the requester is five clocks after selection.
    prefix, first, suffix = program.source.partition(GUARD)
    text = prefix + first + suffix.replace(GUARD, BLANK, 1)
    image = assemble(text)
    t = Trace()
    t.load("missing-cs", image)
    for cut in range(5, 32):
        start(t, 0xa5)
        pins = frame(0x69)
        t.run(pins[:cut])
        rows = t.run([pins[cut-1] | 4]*4 + [4]*8)
        off = next((i+1 for i, r in enumerate(rows) if r.oe == 48), None)
        if off and off > 6:
            t.write(out / "missing_guard.hex")
            return dict(binary_sha256=image["binary_sha256"], cut=cut, release=off), t.summary()
    raise ValueError("no violating interruption on missing guard")


def model(out, programs):
    traces, tests = {}, {}
    for name, p in programs.items():
        k = p.params["first_valid"]
        t = Trace()
        if k == 28:
            t.load("matched", p.image)
            score = matched(t, "guarded")
        else:
            score = comparison(t, p.image)
        tests[name] = dict(matched=score, boundary=boundary(t, k))
        traces[name] = t.summary()
        t.write(out / (name+".hex"))
        print(name, score["worst_abort_ticks"], score["worst_stall_ticks"], traces[name]["edges"], flush=True)
    invalid, traces["missing_guard"] = mutant(out, programs["loop17_wait"])
    return dict(traces=traces, tests=tests, missing_guard=invalid)


def hardware(out, programs, traces, production, pdk):
    jobs = {}
    for name, p in programs.items():
        jobs[name] = {label + ("_cover" if cover else ""): proof.run(out, name, p, kind, cover=cover)
                      for kind, label in (("stream", "stream"), ("recovery", "safety"))
                      for cover in (False, True)}
    build = compile_system(out, production, pdk, None, previous.BENCH, "resident_pins")
    replays = {name: previous.replay(out, name, traces) for name in ("verilated", "icarus", "gates")}
    return dict(build=build, witnesses=jobs, backends=replays)


def run(directory, pdk=None, *, compare=False):
    bound, production = catalog.sources(), verify()
    profiles = catalog.portfolio()
    earlier = json.loads(previous.EVIDENCE.read_bytes())
    catalog.verify_catalogue(profiles, earlier, production)
    out = fresh_output(directory)
    programs = {k: p.program for k, p in profiles.items() if k not in catalog.PROFILES}
    write_examples(out / "firmware", programs)
    for p in profiles.values():
        for reply in (0, 1, 0x69, 0xa5, 255):
            configure(p, reply)
    result = dict(schema="spi-profiles-v1", production=production, inputs=bound,
                  catalogue={k: p.record() for k, p in profiles.items()},
                  selection=catalog.exhaustive(profiles), model=model(out, programs))
    result["status"] = catalog.STATUS if pdk else "PASS_SPI_PROFILES_MODEL"
    if pdk:
        result["digital"] = hardware(out, programs, result["model"]["traces"], production, pdk)
        catalog.verify_catalogue(profiles, earlier, production, record=result)
    check(verify() == production and catalog.sources() == bound, "changed inputs")
    if compare:
        expected = json.loads(catalog.EVIDENCE.read_bytes())
        for name, row in result.items():
            if name != "status" or pdk:
                check(json_bytes(row) == json_bytes(expected[name]), "E0101 mismatch in " + name)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], result["selection"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path, help="include proofs, production RTL and gates")
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, args.pdk_root, compare=args.compare)
