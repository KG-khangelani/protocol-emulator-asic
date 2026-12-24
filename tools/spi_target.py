# SPDX-License-Identifier: Apache-2.0
"""Choose, export and test one frozen v1 SPI target. No device is contacted."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from experiments.protocol_pack.run import fresh_output
from experiments.resident_io.spi import check_transfer, registers
from experiments.resident_io.traces import Trace, check
from experiments.spi_aperture import run as aperture
from experiments.spi_aperture.workloads import perturb
from experiments.spi_deadline import run as deadline
from experiments.spi_profiles import catalog
from experiments.spi_profiles.select import REASONS, configure
from experiments.subset_frontier.program import SPLIT
from tools.assembler import artifacts, assemble, json_bytes, load_plan
from tools.production_sram import verify

# Cover simulator, proof, control and trace fields outside the selector's
# decision inputs. Use the same immutable bytes for the checks and export.
QUALIFICATIONS = {
    "E0100-spi-aperture": "65cd028836ae5a816bd5a3b28916bf428464478c054bcacc7c9014ee7cb45c6e",
    "E0101-spi-profiles": "16d5e22b015022c2d619d628c63ec14cafebfb817fc8c107a5a417cee4f3e567",
    "E0103-spi-deadline": "512b15b095e51fb20879cea7f3809117f4e2390985c351b8a97ac112469d8514",
}


def library():
    """Combine the three measured campaigns only after checking their actual inputs."""
    production = verify()
    profiles = catalog.portfolio()
    records = (aperture.EVIDENCE, catalog.EVIDENCE, deadline.EVIDENCE)
    data = {p.parent.name: p.read_bytes() for p in records}
    first, loops, extra = (json.loads(data[p.parent.name]) for p in records)
    catalog.verify_catalogue(profiles, first, production, record=loops)
    program = deadline.compile_tight()
    check(program.image == assemble(program.source) and extra["status"] == "PASS_SPI_DEADLINE_DIGITAL"
          and extra["inputs"] == deadline.sources()
          and extra["production"] == production and extra["programs"]["tight"] == program.summary()
          and extra["lower"] == deadline.exclude.certificate(), "E0103 source or lower bound changed")
    proof = extra["digital"]
    for record in (first, loops, extra):
        for name, jobs in record["digital"]["witnesses"].items():
            check(jobs.get("stream_cover", {}).get("reached_steps") == [21, 249, 281], "incomplete stream cover")
            if name not in ("step", "split"):
                steps = {"guarded": [8, 22], "last": [8, 35], "tight": [8, 24]}.get(name, [7, 22])
                check(jobs.get("safety_cover", {}).get("reached_steps") == steps, "incomplete release cover")
    for name, job in proof["witnesses"]["tight"].items():
        check(job["binary_sha256"] == program.image["binary_sha256"] and job["status"] == "PASS"
              and job["mode"] == ("cover" if name.endswith("_cover") else "prove"), "missing deadline proof")
    rules, control = proof["rules"], proof["control"]
    check(set(proof["witnesses"]["tight"]) == {"stream", "stream_cover", "safety", "safety_cover"}
          and rules["local"]["status"] == "PASS" and rules["local"]["mode"] == "prove"
          and rules["examples"]["status"] == "PASS" and rules["examples"]["mode"] == "cover"
          and rules["examples"]["reached_steps"] == [4, 4, 5, 5]
          and all(rules[k]["mode"] == "bmc" and rules[k]["status"] == "FAIL"
                  and rules[k]["counterexample_step"] == 3 for k in ("increment", "payload"))
          and control["binary_sha256"] == program.image["binary_sha256"]
          and control["status"] == "FAIL" and control["mode"] == "bmc" and control["counterexample_step"] == 30,
          "incomplete deadline comparison")
    edges = extra["model"]["traces"]["tight"]["edges"]
    check(edges > 0 and all(proof["backends"][b]["tight"] == edges for b in ("gates", "icarus", "verilated")),
          "incomplete deadline pin replay")
    profiles["tight"] = catalog.Profile("tight", program, 29, SPLIT, 128, 22)
    receipts = {name: sha256(raw).hexdigest() for name, raw in data.items()}
    check(receipts == QUALIFICATIONS, "changed qualification receipt")
    return profiles, receipts


def select(profiles, **query):
    reason, profile = catalog.choose(profiles, **query)
    if query.get("k") == 29 and query.get("stationary", 20) <= 21:
        return "deadline_conflict", None
    return reason, profile


def exercise(plan, k, reply):
    """Read the public plan in order, then run an interruption and a fresh exchange."""
    t = Trace()
    for step in plan["steps"]:
        row = t.edge(step["uio_in"], ui=step["ui_in"], reset=not step["rst_n"], enable=step["ena"])
        values = dict(zip(("uo_out", "uio_out", "uio_oe"), row))
        check(all(values[key] == expected for key, expected in step["expected"].items()),
              "load or readback mismatch")
        check(not (step["host_drives_uio"] and row.oe), "loader contention")
    check(all(row.oe == 48 and row.value == 0 and not row.halted for row in t.run([4]*5)), "not ready")
    widths = (15, 16, 16, 15)*4
    prefix = perturb(0x36, widths, k)[:29]
    check_transfer(t.run(prefix), reply, widths, prefix=True)
    idle = t.run([prefix[-1] | 4]*4 + [4]*4)
    off = next(i+1 for i, row in enumerate(idle) if row.oe == 48)
    check(off <= 6 and all(row.oe == 48 and row.value == 0 for row in idle[off-1:])
          and not any(row.halted for row in idle), "failed abort")
    response = t.run(perturb(0x69, widths, k))
    check_transfer(response, reply, widths)
    registers(t, 0x69, reply)
    return dict(status="PASS_PUBLIC_MODEL", replay_edges=t.summary()["edges"], cut=29,
                release_ticks=off, rx=0x69, tx0=reply, half_ticks=list(widths),
                late_prefix=k, same_image_retry=True)


def prepare(query, reply):
    check(type(reply) is int and 0 <= reply < 256, "TX0 must be a byte")
    profiles, certificates = library()
    why, choice = select(profiles, **query)
    if choice is None:
        reasons = dict(REASONS, deadline_conflict="The final tick requires at least 22 stationary samples.")
        return dict(status=why, reason=reasons[why]), {}
    program = configure(choice, reply)
    plan = load_plan(program.image)
    test = exercise(plan, query["k"], reply)
    record = choice.record()
    if choice.name == "tight":
        record["evidence"] = "E0103"
    record["source_sha256"] = program.image["source_sha256"]
    files = dict(artifacts(program.image), **{
        "program.asm": program.source.encode(), "parameters.json": json_bytes(program.params),
        "cost.json": json_bytes(program.summary()),
    })
    result = dict(status="selected", name=choice.name, query=query, tx0=reply, program=record,
                  interface_id="0x22", peer=dict(half_widths=[15, 16], idle=5, trailer=16,
                  abort_park=4, abort_idle=4, first_valid_tick=query["k"]),
                  public_bounds=dict(cs_release=6, selected_stationary_release=choice.stationary+2,
                                     selected_stationary_halt=38 if choice.name == "tight" else 95),
                  pins=dict(sck=0, mosi=1, cs_n=2, miso=3, done=4, stall=5),
                  accept="Require DONE and HALT before consuming RX-valid and RX.",
                  scope="Synchronous digital fixture. Physical timing and electrical behavior are unmeasured.",
                  model=test, evidence=certificates,
                  files={name: sha256(data).hexdigest() for name, data in files.items()})
    return result, files


def validate(folder):
    """Recompute the choice, each exported byte, and the public exchange from scratch."""
    data = (folder / "selection.json").read_bytes()
    request = json.loads(data)
    query = request["query"]
    check(set(query) == {"k", "words", "allowed", "stationary", "minimize"} and
          isinstance(query["allowed"], list) and query["allowed"] == sorted(set(query["allowed"])),
          "invalid query")
    expected, files = prepare(query, request["tx0"])
    check(files and json_bytes(expected) == data, "selection mismatch")
    for name, content in files.items():
        check((folder / name).read_bytes() == content, "changed " + name)
    return expected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    task = parser.add_subparsers(dest="action", required=True)
    task.add_parser("check", help="rebuild and check an export").add_argument("folder", type=Path)
    build = task.add_parser("build", help="choose and test a program")
    build.add_argument("--out", type=Path, required=True, help="new directory beneath build/")
    build.add_argument("--first-valid", type=int, default=0, help="first reliable raw MOSI tick, starting at 0")
    build.add_argument("--stationary", type=int, default=20, help="release bound in synchronized SCK samples, 20..33")
    build.add_argument("--max-words", type=int, default=128)
    build.add_argument("--available", nargs="+", choices=catalog.OPS, default=catalog.OPS)
    build.add_argument("--minimize", choices=("classes", "words"), default="classes")
    build.add_argument("--tx0", type=lambda s: int(s, 0), default=0xa5)
    args = parser.parse_args(argv)
    try:
        if args.action == "build":
            query = dict(k=args.first_valid, words=args.max_words, allowed=sorted(set(args.available)),
                         stationary=args.stationary, minimize=args.minimize)
            result, files = prepare(query, args.tx0)
            if not files:
                print(json.dumps(result))
                return 2
            folder = fresh_output(args.out)
            for name, content in files.items():
                with (folder / name).open("xb") as f:
                    f.write(content)
            (folder / "selection.json").write_bytes(json_bytes(result))
        else:
            folder = args.folder
        result = validate(folder)
        print(result["model"]["status"], result["name"], result["program"]["words"], "words",
              result["program"]["evidence"], folder)
        return 0
    except (KeyError, OSError, TypeError, ValueError) as exc:
        print(f"Cannot verify SPI target. {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
