# SPDX-License-Identifier: Apache-2.0
"""Export a 3-, 4- or 5-engine bank and decode one common observation after its deadline."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from experiments.arrival import certificate as ladder
from experiments.arrival.decode import layout
from experiments.eight_pins import certificate, decode, run
from experiments.four_capture import decode as cyclic, run as cyclic_run
from experiments.protocol_pack.run import fresh_output
from experiments.resident_io.traces import check
from tools.assembler import artifacts, assemble, json_bytes, load_plan
from tools.production_sram import verify

# Bind even the first export to the reviewed qualification, including
# proof, mutation and tool records outside the public observation format.
QUALIFICATION = "d96c70be38b2d56abd3a0150acab06491238e1e23154f9ab60d1eae24d4bd986"

CYCLIC_QUALIFICATION = "e1a183403b6f94d46226512c4a5210ac655b6372856894eb85b1ace1907041e6"


def _object(items):
    result = dict(items)
    check(len(result) == len(items), "duplicate keys")
    return result


def _profile(engines):
    check(type(engines) is int and engines in (3, 4, 5), "choose 3, 4 or 5 engines")
    if engines == 3:
        return decode.THREE, decode.tables(), decode.decode_three, decode.READ_TICK
    names, decoder = ((cyclic.FOUR, cyclic.decode_four) if engines == 4 else
                      (cyclic.FIVE, cyclic.decode_five))
    images = cyclic_run.programs()
    return names, {k: layout(images[k]) for k in names}, decoder, cyclic.READ_TICK


def read_sample(sample, engines=3):
    """Accept a normalized status, direction and only a halted device's PC and output."""
    names, tables, decoder, _ = _profile(engines)
    check(isinstance(sample, dict) and set(sample) == {"elapsed", *names},
          "supply one elapsed tick and one public observation per engine")
    codes = {}
    for name in names:
        row = sample[name]
        table = tables[name]
        check(isinstance(row, dict) and type(row.get("oe")) is int and row["oe"] == table.mask,
              name+" direction mismatch")
        if row.get("status") == "running":
            check(set(row) == {"status", "oe"}, "discard active PC and GPIO")
            codes[name] = None
            continue
        check(set(row) == {"status", "pc", "gpio", "oe"}
              and all(type(v) is int and 0 <= v <= 255 for v in row.values()),
              name+" expected four bytes")
        pc, gpio = row["pc"], row["gpio"]
        check(row["status"] == (0xa0 | (pc & 31)) and pc < 128,
              name+" expected HALT and matching full PC")
        check(not gpio & ~row["oe"], name+" unexpected output")
        table.pins(pc, gpio, row["oe"])
        codes[name] = (pc, gpio >> 2)
    encoded = decoder(codes, elapsed=sample["elapsed"])
    return dict(event=encoded is not None, raw_tick=encoded)


def normalized(codes, engines=3):
    """Convert the qualified observations to adapter format. Rebuild HALT low bits."""
    names, tables, _, deadline = _profile(engines)
    sample = dict(elapsed=deadline)
    for name in names:
        code = codes[name]
        row = dict(status="running", oe=tables[name].mask)
        if code is not None:
            pc, count = code
            row.update(status=0xa0 | (pc & 31), pc=pc, gpio=count << 2)
        sample[name] = row
    return sample


def examples(record, engines=3):
    """Export only the full-deadline RTL runs. G39 uses six lanes to check two banks."""
    names, _, _, deadline = _profile(engines)
    jobs = record["digital"]["backends"]
    source, copies, load = (run, 3, 1066) if engines == 3 else (cyclic_run, 6, 1058)
    short_clocks = sum(load+t.last+16 for t in source.CASES["short"])
    for backend in ("verilated", "icarus", "gates"):
        short = jobs[backend+"-short"]
        check(short["clocks"] == short_clocks and short["engine_edges"] == copies*short_clocks
              and json_bytes(short["observations"]) == json_bytes(record["model"]["short"]["observations"]),
              "incomplete short regression")
    long = jobs["verilated-long"]
    trials = {trial.name: trial for trial in source.CASES["long"]}
    check(set(long["observations"]) == set(trials)
          and long["clocks"] == record["model"]["long"]["clocks"] ==
          sum(load+trial.last+16 for trial in trials.values())
          and long["engine_edges"] == copies*long["clocks"], "incomplete long regression")
    files = {}
    tables = {k: layout(p) for k, p in cyclic_run.programs().items()} if copies == 6 else None
    for name, trial in trials.items():
        obs = long["observations"][name]
        expected = trial.onset if trial.width else None
        if copies == 3:
            codes, halts = decode.expected(expected, trial.width or 1), decode.halts(expected, trial.width or 1)
            answer = obs["deadline_tick"]
        else:
            codes, halts = {}, {}
            for k, table in tables.items():
                seen = trial.width and table.sample(trial.onset) < trial.onset+trial.width
                tick = trial.onset if seen else None
                codes[k], halts[k] = table.lookup(tick), table.halt(tick)
            check(obs["deadline_4"] == obs["deadline_5"], "banks disagree")
            answer = obs["deadline_"+str(engines)]
        check(trial.deadline == deadline and answer == expected
              and json_bytes(obs["halt_edges"]) == json_bytes(halts)
              and json_bytes(obs["codes"]) == json_bytes(codes), "unexpected observation for "+name)
        sample = normalized({k: obs["codes"][k] for k in names}, engines)
        check(read_sample(sample, engines)["raw_tick"] == expected, "example disagrees with decoder")
        files["examples/"+name+".json"] = json_bytes(sample)
    return files


def prepare(engines=3):
    names, tables, _, deadline = _profile(engines)
    if engines == 3:
        source, qualification, title = run, QUALIFICATION, "G38"
        programs, schedule = decode.programs(), certificate.schedule
        status, expected_pins = "EIGHT_PINS", 8
    else:
        source, qualification, title = cyclic_run, CYCLIC_QUALIFICATION, "G39"
        images = cyclic_run.programs()
        programs, schedule = {n: images[n] for n in names}, ladder.certify
        status, expected_pins = "FOUR_CAPTURE", 2 if engines == 4 else 0
    raw = source.EVIDENCE.read_bytes()
    check(sha256(raw).hexdigest() == qualification, "changed "+title+" qualification receipt")
    record = json.loads(raw, object_pairs_hook=_object)
    proof = record["certificate"]
    bank_cost = proof["five"] if engines == 5 else proof
    check(record["status"] == "PASS_"+status+"_DIGITAL" and record["inputs"] == source.sources()
          and record["production"] == verify() and proof["status"] == "PASS_"+status
          and bank_cost["images"] == {k: p.summary() for k, p in programs.items()}
          and bank_cost["earliest_status_tick"] == deadline
          and proof["ticks"] == [0, decode.HORIZON-1]
          and bank_cost["feedback_pins"] == expected_pins == sum(t.bits for t in tables.values()),
          "unverified "+title+" bank")
    files = examples(record, engines)
    steps = {k: load_plan(p.image)["steps"] for k, p in programs.items()}
    longest = max(map(len, steps.values()))
    lanes = {}
    for name, program in programs.items():
        check(program.image == assemble(program.source) and
              schedule(program) == record["schedules"][name], name+" program mismatch")
        plan = steps[name]
        first = plan[0]
        check(first["action"] == "reset" and not first["rst_n"] and not first["ena"]
              and not first["host_drives_uio"], name+" cannot align in reset")
        lanes[name] = dict(reset_padding=longest-len(plan), oe=tables[name].mask,
                           **program.summary())
        files[name+"/program.asm"] = program.source.encode("ascii")
        files.update({name+"/"+k: v for k, v in artifacts(program.image).items()})
    # Repeat only the harmless initial reset, to complete all loaders together.
    aligned = {k: [v[0]]*(longest-len(v))+v for k, v in steps.items()}
    files["parallel-load.json"] = json_bytes([{k: v[i] for k, v in aligned.items()} for i in range(longest)])
    bank = dict(schema=title.lower()+"-public-bank-v1", interface="0x22", lanes=lanes,
                clock_edges_to_load=longest, enabled_idle_edges=6, start_pin=0, stop_pin=1,
                raw_start_tick=-1, raw_stop_range=proof["ticks"], read_after_edge=deadline,
                full_pc_selector=0x66, evidence_sha256=qualification,
                assumptions=[
                    "One common enabled clock. Keep each output connected to its own input.",
                    "Apply START for one sample. Tick zero follows START.",
                    "All copies see the same isolated STOP or no STOP. No second pulse before readout.",
                    "Check status at ui_in=0 after the deadline. Select 0x66 only on a halted copy.",
                    "Digital model only. Timing, skew and pad behavior on hardware are unmeasured.",
                ], files={k: sha256(v).hexdigest() for k, v in files.items()})
    return bank, files


def validate(folder):
    raw = (folder / "bank.json").read_bytes()
    spec = json.loads(raw, object_pairs_hook=_object)
    check(isinstance(spec, dict) and isinstance(spec.get("lanes"), dict), "changed bank")
    bank, files = prepare(len(spec["lanes"]))
    check(raw == json_bytes(bank), "changed bank")
    for name, expected in files.items():
        check((folder / name).read_bytes() == expected, "changed "+name)
    return bank


def export(folder, engines=3):
    bank, files = prepare(engines)
    out = fresh_output(folder)
    for name, content in files.items():
        path = out / name
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as f:
            f.write(content)
    (out / "bank.json").write_bytes(json_bytes(bank))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("build")
    build.add_argument("--engines", choices=(3, 4, 5), type=int, default=3)
    build.add_argument("--out", type=Path, required=True, help="fresh folder under build/")
    commands.add_parser("check").add_argument("folder", type=Path)
    read = commands.add_parser("read", help="validate programs, then decode a normalized public observation")
    read.add_argument("folder", type=Path)
    read.add_argument("sample", type=Path, help="see examples/ in the exported folder")
    args = parser.parse_args(argv)
    try:
        folder = export(args.out, args.engines) if args.action == "build" else args.folder
        bank = validate(folder)
        if args.action == "read":
            sample = json.loads(args.sample.read_bytes(), object_pairs_hook=_object)
            print(json.dumps(read_sample(sample, len(bank["lanes"]))))
        else:
            print("PASS_TIME_CAPTURE_BANK", folder, bank["clock_edges_to_load"], "parallel load edges")
        return 0
    except (KeyError, TypeError, OSError, ValueError) as exc:
        print("Cannot verify capture.", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
