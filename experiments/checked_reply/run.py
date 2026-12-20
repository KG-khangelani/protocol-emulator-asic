# SPDX-License-Identifier: Apache-2.0
"""Rerun the IN comparison and independently exercise the malformed line cases."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.protocol_pack.run import ROOT, digest, fresh_output
from experiments.resident_io.traces import check
from experiments.spi_aperture.run import BENCH, replay
from experiments.token_reply import run as prior, stimulus
from experiments.token_stream.hdl import check_gpio, compile_system
from tools.assembler import json_bytes
from tools.production_sram import verify
from . import certificate, firmware, limits, proof

EVIDENCE = ROOT / "evidence/E0102-checked-reply/result.json"


def sources():
    names = [ROOT / "docs/specs/checked-reply.md", prior.EVIDENCE, BENCH]
    names += [ROOT / "experiments" / name for name in ("spi_aperture/run.py", "four_op/run.py")]
    names += [proof.HERE / name for name in ("certificate.py", "firmware.py", "limits.py", "proof.py",
                                            "monitor.sv", "run.py")]
    return {**prior.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in names}}


def selected():
    """Preserve the two early failing controls. Replace the other public loads."""
    mapping = {stimulus.image(i)["binary_sha256"]: i for i in (0, 42 + 2*128, 2047, stimulus.TARGET)}
    for n, (image, *rest) in enumerate(stimulus.selected()):
        if image and n >= 2:
            value = mapping[image["binary_sha256"]]
            image = firmware.compile_endpoint(value & 127, value >> 7).image
        yield image, *rest


def exhaustive():
    """The original generator adds a final fixed installation for the all-field test."""
    for n, (image, *rest) in enumerate(stimulus.exhaustive(firmware.programs())):
        if n == 20 * 2048:
            check(image == stimulus.image(stimulus.TARGET), "unexpected fixed installation")
            image = firmware.compile_endpoint(63, 10).image
        yield image, *rest


def hardware(out, production, pdk, gpio, result):
    build = compile_system(out, production, pdk, gpio, prior.HERE / "endpoint.sv", "endpoint")
    jobs = {str(n): proof.prove(out, n, "prove") for n in proof.REPRESENTATIVES}
    jobs.update(mutant=proof.prove(out, 37, "mutant"), cover=proof.prove(out, 37, "cover"))
    drivers = ["icarus", "verilated", "gates"] + (["gpio5"] if gpio else [])
    ordinary = {k: prior.simulate(out, k, "selected", result["selected"]) for k in drivers}
    ordinary["exhaustive_rtl"] = prior.simulate(out, "verilated", "exhaustive", result["exhaustive"])
    pin = out / "faults"
    check(build == compile_system(pin, production, pdk, gpio, BENCH, "resident_pins"), "different tools")
    faults = {k: replay(pin, k, {"guard": result["limits"]["trace"]})["guard"] for k in drivers}
    return dict(build=build, formal=jobs, backends=ordinary, faults=faults)


def run(directory, *, pdk=None, gpio=None, compare=False):
    check(not gpio or pdk, "GPIO comparison requires PDK models")
    production, bound = verify(), sources()
    original = json.loads(prior.EVIDENCE.read_bytes())
    check(original["production"] == production and original["inputs"] == prior.sources()
          and original["status"] == "PASS_SINGLE_ENDPOINT_DIGITAL", "G20 drift")
    out = fresh_output(directory)
    firmware.compile_endpoint(63, 10).write(out / "firmware")
    cert = certificate.certify(firmware.programs())
    check(cert["original_image_sequence_sha256"] == original["certificate"]["image_sequence_sha256"],
          "different reference programs")
    result = dict(schema="checked-reply-v1", production=production, inputs=bound, certificate=cert)
    print(cert, flush=True)
    for name, sequence in (("selected", selected()), ("exhaustive", exhaustive())):
        score = stimulus.pack(out / (name+".txt"), sequence)
        check(all(v == original[name][k] for k, v in score.items() if k not in ("edges", "stimulus_sha256")),
              "changed packet campaign")
        result[name] = score
        print(name, stimulus.marker(score), flush=True)
    pin = out / "faults"
    pin.mkdir()
    result["limits"] = limits.measure(pin)
    print("challenges", result["limits"]["trace"], flush=True)
    if pdk:
        result["digital"] = hardware(out, production, pdk, gpio, result)
        if gpio:
            result["digital"]["gpio5_netlist_sha256"] = check_gpio(gpio)
    result["status"] = "PASS_CHECKED_REPLY_DIGITAL" if pdk else "PASS_CHECKED_REPLY_MODEL"
    check(bound == sources() and verify() == production, "changed inputs")
    if compare:
        expected = json.loads(EVIDENCE.read_bytes())
        if not gpio:
            for row in ("backends", "faults"):
                expected["digital"][row].pop("gpio5", None)
            expected["digital"].pop("gpio5_netlist_sha256", None)
        for k, v in result.items():
            if k != "status" or pdk:
                check(json_bytes(v) == json_bytes(expected[k]), "E0102 mismatch in " + k)
    (out / "result.json").write_bytes(json_bytes(result))
    print(result["status"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pdk-root", type=Path)
    cli.add_argument("--gpio-netlist", type=Path)
    cli.add_argument("--compare", action="store_true")
    args = cli.parse_args()
    run(args.out, pdk=args.pdk_root, gpio=args.gpio_netlist, compare=args.compare)
