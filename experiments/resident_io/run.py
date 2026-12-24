# SPDX-License-Identifier: Apache-2.0
"""Rebuild resident I/O experiments under build/. Supply --pdk-root for RTL, gates and proofs."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import platform
import subprocess

from experiments.protocol_pack.run import ROOT, digest, fresh_output
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import formal, replay
from .build import examples, write_examples
from .certificates import survey, verify_cost
from .compare import comparison, council_image
from .events import run_events
from .firmware import HERE
from .serial import layout, serial_program
from .spi import run_spi
from .traces import Trace, check
from .uart import run_uart

EVIDENCE = ROOT / "evidence/E0091-resident-io/result.json"
SUITES = {"events": run_events, "spi": run_spi, "uart": run_uart}


def sources():
    paths = [
        "docs/specs/resident-io.md", "tools/assembler.py", "tools/production_sram.py",
        "tools/event_program.py", "tools/od128_sim.py", "tools/m1_contract_model.py",
        "experiments/event_program/detector.json", "experiments/event_program/feed_fixture.json",
        "experiments/isa_pareto/run_pareto.py", "experiments/protocol_pack/run.py",
        "test/test_pareto_spi_ext_public.py", "test/test.py",
        "evidence/E0049-review-council/panel-c/selector_orders.py",
        "evidence/E0072-isa-pareto-ablation/pareto_report.json",
        "evidence/E0075-routed-cmos5l-pareto/gl_verification.json",
    ]
    paths.extend(p.relative_to(ROOT).as_posix() for p in HERE.iterdir()
                 if p.suffix in (".py", ".sv", ".svh") and p.name != "route.py")
    return {p: digest(ROOT / p) for p in sorted(paths)}


def boundaries():
    # Fixed Random(1729).choices([0, 1], k=256) in increasing symbol order.
    value = "c8aa78ffbd017631cfeb1438d1fbfdcdfedeacbf3e2e2747a3bafdcd0318eed1"
    table = tuple(map(int, f"{int(value, 16):0256b}"))
    bound = verify_cost(table, layout(table)[1])
    try:
        serial_program(table, 16)
    except ValueError as error:
        check(bound == 406 and str(error) == "serial layout needs 308 words, capacity is 128", error)
        return dict(rejected_table_msb_first=value, direct_bound=bound, rejection=str(error))
    raise ValueError("lost capacity counterexample")


def model(programs):
    images = {k: p.image for k, p in programs.items()}
    traces = {}
    detail = {}
    for name, suite in SUITES.items():
        trace = Trace()
        detail[name] = suite(trace, images)
        traces[name] = trace
        print(name, trace.summary(), flush=True)
    survey_result = survey()
    print("Checked serial binaries", sum(x["symbols_checked"] for x in survey_result.values()), flush=True)
    return dict(images={k: p.summary() for k, p in programs.items()}, workloads=detail,
                vectors={k: t.summary() for k, t in traces.items()},
                capacity=boundaries(), survey=survey_result), traces


def hardware(pool, out, images, traces, compiled, routed):
    versions = compiled["versions"]
    for tool, flag in (("sby", "--version"), ("yosys", "-V"), ("btormc", "--version"),
                       ("bitwuzla", "--version")):
        versions[tool] = subprocess.check_output([tool, flag], text=True).splitlines()[0]
    versions["python"] = platform.python_version()
    jobs = {"exchange": pool.submit(formal.exchange, out, images["spi"])}
    pins = {name: pool.submit(replay.replay, out, name, t, routed=routed)
            for name, t in traces.items()}
    boot = Trace()
    boot.load("spi", images["spi"])
    pins["pairs"] = pool.submit(replay.replay, out, "pairs", boot, pairs=True)
    matched = {
        "min7": pool.submit(comparison, out, images["spi"], council=False, routed=routed),
        "council": pool.submit(comparison, out, council_image(out), council=True, routed=routed),
    }
    for name in ("detector", "spi", "parity", "majority"):
        for mode in ("prove", "cover"):
            jobs[f"{name}_{mode}"] = pool.submit(formal.prove, out, name, images[name], mode)
    jobs["gpio5_payload"] = pool.submit(formal.payload, out)
    controls = {
        "production_payload": pool.submit(formal.payload, out, control=True),
        "tx1_instead_of_tx0": pool.submit(formal.exchange, out, images["spi"], control=True),
        "short_exposure": pool.submit(formal.prove, out, "detector", formal.mutant(), "mutant"),
    }

    def collect(tasks):
        return {key: job.result() for key, job in tasks.items()}

    return dict(build=compiled, public_replay=collect(pins), comparison=collect(matched),
                proofs=collect(jobs), expected_counterexamples=collect(controls))


def audit(result, reference):
    """Compare only tiers that were actually run. Never credit an omitted backend."""
    for key in ("inputs", "production", "model"):
        check(result[key] == reference[key], f"{key} differs from reference")
    if "hardware" not in result:
        return
    expected = json.loads(json.dumps(reference["hardware"]))
    if not result["routed_comparison"]:
        for variant in expected["build"]["variants"].values():
            variant.pop("routed_sha256", None)
        for key in ("public_replay", "comparison"):
            for report in expected[key].values():
                report["backends"] = [x for x in report["backends"] if not x.endswith("_gates")]
    for key in expected:
        check(result["hardware"][key] == expected[key], f"{key} differs from reference")


def run(out: Path, pdk: Path | None, routed: Path | None, compare=False):
    if routed and not pdk:
        raise ValueError("--routed requires --pdk-root")
    inputs = sources()
    production = verify(ROOT)
    check(len(production["files_sha256"]) == 20, "unexpected physical profile")
    out = fresh_output(out)
    programs = examples()
    write_examples(out / "firmware", programs)
    images = {k: p.image for k, p in programs.items()}
    check(all("backward timeout branch" in warning
              for image in images.values() for warning in image["warnings"]), "assembler warning")
    result = dict(schema="resident-io-v1", inputs=inputs, production=production,
                  routed_comparison=bool(routed))
    with ThreadPoolExecutor(max_workers=4) as pool:
        if pdk:
            compiled = pool.submit(replay.build, out, production, pdk, routed)
        result["model"], traces = model(programs)
        (out / "model.json").write_bytes(json_bytes(result["model"]))
        if pdk:
            result["hardware"] = hardware(pool, out, images, traces, compiled.result(), bool(routed))
        else:
            for name, trace in traces.items():
                trace.write(out / f"{name}.hex")
    check(verify(ROOT) == production and inputs == sources(), "research inputs changed during run")
    if compare:
        audit(result, json.loads(EVIDENCE.read_bytes()))
    result["status"] = "PASS_RESIDENT_IO_DIGITAL" if pdk else "PASS_RESIDENT_IO_MODEL"
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], out / "result.json")


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True, help="fresh path under build/")
    cli.add_argument("--pdk-root", type=Path, help="directory containing ihp-sg13cmos5l")
    cli.add_argument("--routed", type=Path, help="additional E0075 netlists named <variant>.v")
    cli.add_argument("--compare", action="store_true", help="require matching E0091 results for executed tiers")
    args = cli.parse_args(argv)
    run(args.out, args.pdk_root, args.routed, args.compare)


if __name__ == "__main__":
    main()
