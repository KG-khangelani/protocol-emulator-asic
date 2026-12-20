# SPDX-License-Identifier: Apache-2.0
"""Test a two-sample STOP in a finite window and a parallel three-copy bank."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.arrival import run as original
from experiments.arrival.stimulus import Trial, boot_rows, model_lane, pack, predict
from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.build import write_examples
from experiments.resident_io.traces import check
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import certificate, decode, firmware

HERE = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence/E0107-interleaved-arrival/result.json"


def sources():
    paths = [ROOT / "docs/specs/interleaved.md"]
    paths += [HERE / name for name in ("firmware.py", "decode.py", "certificate.py", "run.py")]
    return {**original.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in paths}}


def cases(tables):
    def bank(name, onset, *, width=2, small=False, skew=0):
        first = "short" if small else "second"
        lanes = tuple(predict(tables, p, onset+skew*(p == "phase63"), width)
                      for p in (first, *decode.THREE))
        return Trial(name, lanes)
    return dict(short=[
        bank("zero", 0), bank("skew", 17, skew=1), bank("prior", 43, small=True),
        bank("one-miss", 44, width=1, small=True), bank("scan", 44, small=True),
        bank("update", 46, small=True), bank("old-count", 3198, small=True),
        bank("medium-miss", 1760, width=1), bank("medium-capture", 1760),
        bank("next-count", 1762), bank("wrap", 56506), bank("after", 56508)],
        long=[bank("actual-scan", 781244), bank("actual-set", 781246),
              bank("slow-carry", 1806240), bank("final", decode.HORIZON-1)])


def interpret(trial, readings, tables):
    check(len(readings) == 4, "missing copy")
    codes, window = {}, None
    for d, (pc, gpio, oe) in zip(trial.lanes, readings):
        check(pc == d.pc and d.mask == oe and not gpio & ~oe, "wrong direction or status")
        if pc == -1:
            check(d.program == "medium" and trial.name == "medium-miss", "unexpected nontermination")
            continue
        check(gpio == d.count << 2, "incorrect count")
        interval = tables[d.program].pins(pc, gpio, oe)
        if d.program in decode.THREE:
            check(interval is not None, "unexpected bank overflow")
            codes[d.program] = interval.code
        elif not interval:
            check(trial.name == "one-miss", "unexpected finite overflow")
        else:
            check(interval.lo <= d.onset <= interval.hi, "single-engine interval missed STOP")
            window = [interval.lo, interval.hi]
    tick = decode.decode_three(codes) if len(codes) == 3 else None
    wanted = trial.lanes[0].onset
    check(tick == (18 if trial.name == "skew" else None if trial.name == "medium-miss" else wanted),
          "wrong measurement")
    return dict(inclusive=window, three=tick)


def prepare(out, images):
    layouts = {k: decode.layout(p) for k, p in images.items()}
    batches, boots = cases(layouts), boot_rows(images)
    model = {name: pack(out / (name+".txt"), group, layouts, boots, interpret)
             for name, group in batches.items()}
    for trial in batches["short"]:
        pins = [model_lane(images[d.program].image, d, trial.idle, trial.last) for d in trial.lanes]
        check(interpret(trial, pins, layouts) == model["short"]["cases"][trial.name]["expected"],
              "unexpected model decoding")
    return model, batches, layouts


def run(directory, *, pdk=None, compare=False):
    production, bound = verify(), sources()
    out = fresh_output(directory)
    images = dict(second=firmware.second(), short=firmware.short(), **firmware.programs())
    write_examples(out / "firmware", images)
    schedules = {name: certificate.certify(p) for name, p in images.items()}
    mutations = {name: certificate.mutations(p) for name, p in images.items()}
    model, trials, tables = prepare(out, images)
    result = dict(schema="interleaved-v1", production=production, inputs=bound,
                  programs={k: p.summary() for k, p in images.items()}, schedules=schedules,
                  mutations=mutations, model=model, exhaustive=certificate.short_sweep(),
                  uniqueness=certificate.exact())
    print(result["exhaustive"], result["uniqueness"], flush=True)
    if pdk:
        result["digital"] = original.hardware(out, production, pdk, "arrival_four",
                                               model, trials, tables, interpret)
    result["status"] = "PASS_INTERLEAVED_DIGITAL" if pdk else "PASS_INTERLEAVED_MODEL"
    check(production == verify() and bound == sources(), "input drift")
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        for key, row in result.items():
            if key != "status" or pdk:
                check(json_bytes(row) == json_bytes(expected[key]), "E0107 mismatch in "+key)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, pdk=args.pdk_root, compare=args.compare)
