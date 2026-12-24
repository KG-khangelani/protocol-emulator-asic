# SPDX-License-Identifier: Apache-2.0
"""G51. Certify the centered layout and exercise a full 255-word A2 program."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from experiments.byte_reply import firmware as aligned, paths, run as g48, workloads
from experiments.dense_store import assembler, hdl, rtl, run as store
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.serial_spi.workloads import IDLE, exchange, serial
from experiments.timed_choice import firmware as timed
from tools.assembler import AssemblyError, json_bytes
from tools.production_sram import verify
from . import certificate, firmware

EVIDENCE = ROOT / "evidence/E0123-center-layout"
STATUS = "PASS_CENTER_LAYOUT_A2"
SLOW = (0, 1, 2, 32, 33, 127, 128, 255)


def sources():
    files = ["docs/specs/center-layout.md", "docs/specs/timed-choice.md",
             "experiments/center_layout/firmware.py", "experiments/center_layout/certificate.py",
             "experiments/center_layout/run.py", "experiments/timed_choice/assembler.py",
             "experiments/timed_choice/firmware.py", "experiments/timed_choice/rtl.py"]
    files.append((g48.EVIDENCE / "result.json").relative_to(ROOT).as_posix())
    return {**g48.sources(), **{name: digest(ROOT/name) for name in files}}


def rejection(table, period, length):
    """Submit the whole source to the real parser and check its precise capacity error."""
    text = firmware.source(table, period=period)
    lines = [i for i, line in enumerate(text.splitlines(), 1)
             if not line.startswith(".") and not line.endswith(":")]
    check(len(lines) == length > 255, "wrong oversized source length")
    try:
        assembler.assemble(text, "seven")
    except AssemblyError as error:
        check(error.line == lines[255] and str(error).startswith("program exceeds 255 words"),
              "not the expected capacity error")
        return dict(words=length, rejected_word=256, source_line=error.line,
                    source_sha256=sha256(text.encode("ascii")).hexdigest())
    raise ValueError("oversized program assembled")


def programs(table):
    costs = certificate.price(table)
    markers = costs["complete"] > 255
    cases = {}
    for period in (8, 16, 434, 512):
        p = firmware.assemble(table, period=period, markers=markers)
        record = certificate.decode(paths.words(p), table, period, markers=markers)
        if markers:
            record["capacity"] = rejection(table, period, costs["complete"])
        stable = aligned.assemble(table, period=period)
        choice = timed.assemble(table, period=period)
        check(len(choice.image["words"]) == costs["timed"] and p.image["interface_id"] == 0xa2
              and choice.image["interface_id"] == 0xa3, "changed fixed price or ISA")
        record.update(binary_sha256=p.image["binary_sha256"], aligned_words=len(stable.image["words"]),
                      a3_words=len(choice.image["words"]), warnings=len(p.image["warnings"]))
        cases[str(period)] = record
    return dict(truth_hex=f"{sum(b << i for i, b in enumerate(table)):064x}", costs=costs,
                assembled="markers" if markers else "service", periods=cases)


def challenge(tr, program, command, *, flip=False):
    """Complement every data tick except the centers. Optionally invert center zero too."""
    period = program.period
    wire = serial(command, 8, period)
    for i in range(period, 9*period):
        if i % period != period//2:
            wire[i] ^= 128
    if flip:
        wire[period+period//2] ^= 128
    rows = tr.run(wire+[IDLE]*6)
    choice = program.table[command ^ int(flip)]
    offer = 9*period+period//2+4
    for i, row in enumerate(rows):
        if program.packing == "markers":
            expected = (16 << choice) if i == offer else 0
        else:
            expected = 16 if i >= offer else 0
        check(row.oe == row.value == expected and not row.halted, ("bad timed offer", command, i))
    return choice


def marker_model():
    """Only the legal diagnostic image goes through the loader."""
    tr = workloads.Wire("seven")
    for period, values in ((16, range(256)), (434, SLOW)):
        p = firmware.assemble(firmware.worst(), period=period, markers=True)
        tr.load("markers"+str(period), p.image)
        for command in values:
            challenge(tr, p, command)
    return dict(commands=256, slow=list(SLOW), trace=tr.summary())


def vectors(out=None):
    """Public vectors for the complete A2 service, also replayable on E0119 gates."""
    p = firmware.assemble(firmware.fits())
    tr = workloads.Wire("seven")
    load = tr.load("resident", p.image)
    classes = [[v for v, b in enumerate(p.table) if b == i] for i in (0, 1)]
    seen = set()
    for request in range(256):
        for bit, group in enumerate(classes):
            command = group[request % len(group)]
            check(challenge(tr, p, command) == bit, "changed class")
            widths = tuple(15+((request >> (i % 8) ^ bit) & 1) for i in range(16))
            exchange(tr, (0x3c, 0xa5)[bit], request, widths)
            seen.add(command)
    pcs = set(tr.records[11*load+6::11])
    check(len(seen) == 256 and max(pcs) == 254 and set(tr.records[11*load::11]) == {3} and
          set(tr.records[11*load+1::11]) == {0, 0x62, 0x63}, "incomplete resident coverage")
    check(p.table[0] == 0 and challenge(tr, p, 0, flip=True) == 1, "center did not matter")
    exchange(tr, 0xa5, 0x96)
    cuts = workloads.cuts(tr, p)
    faults = workloads.faults(tr, p)
    slow = firmware.assemble(p.table, period=434, yes=0x96, no=0x69)
    tr.load("slow", slow.image)
    for v in SLOW:
        answer = challenge(tr, slow, v)
        exchange(tr, (0x69, 0x96)[answer], v ^ 255)
    return dict(commands=len(seen), class_sizes=list(map(len, classes)), class_request_pairs=512,
                loader_edges=load, highest_pc=max(pcs), center_flip=dict(command=0, reply=0xa5),
                slow=list(SLOW), slow_sha256=slow.image["binary_sha256"], cuts=cuts, faults=faults,
                trace=tr.save(out / "center.hex") if out else tr.summary())


def experiment(out=None, *, eda=False):
    lock, inputs = verify(), sources()
    base = json.loads((g48.EVIDENCE / "result.json").read_bytes())
    check(base["production"] == lock and base["inputs"] == g48.sources(), "G48 drift")
    ceiling = certificate.ceiling()
    costs = {k: programs(fn()) for k, fn in (
        ("fits", firmware.fits), ("worst", firmware.worst),
        ("pressure", aligned.pressure), ("previous", aligned.previous))}
    high = costs["worst"]["costs"]
    check([n+m for n, m in zip(high["tests"], high["delays"], strict=True)] == ceiling["by_depth"]
          and high["complete"] == ceiling["total"] == 281 and costs["fits"]["costs"]["complete"] == 255,
          "lost a tight witness")
    model = marker_model()
    resident = vectors(out)
    build = dict(versions=store.versions(), sources=rtl.identities("seven"))
    backends = {k: dict(center=resident["trace"]["edges"]) for k in hdl.RTL}
    if eda:
        check(out is not None and hdl.build(out, "seven") == build, "different simulator or sources")
        check(hdl.run(out, {"center": resident["trace"]}) == backends, "incomplete public run")
    check(verify() == lock and sources() == inputs, "inputs changed during campaign")
    return dict(schema="center-layout-v1", status=STATUS, production=lock, inputs=inputs,
                ceiling=ceiling, programs=costs, markers=model, resident=resident,
                digital=dict(build=build, backends=backends))


def replay_audit(folder=EVIDENCE):
    expected = experiment()
    check(json_bytes(expected) == (Path(folder)/"result.json").read_bytes(), "E0123 receipt mismatch")
    return expected


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--eda", action="store_true")
    args = cli.parse_args()
    if args.out is None:
        if args.eda:
            cli.error("hardware replay needs --out")
        result = replay_audit()
    else:
        folder = fresh_output(args.out)
        result = experiment(folder, eda=args.eda)
        if not args.eda:
            result.pop("digital")
            result["status"] = "PASS_CENTER_LAYOUT_MODEL"
        (folder / "result.json").write_bytes(json_bytes(result))
    print(result["status"], result["resident"]["trace"]["edges"], "edges")
