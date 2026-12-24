# SPDX-License-Identifier: Apache-2.0
"""Prove continuous service and independent arbitrary-pin safety for the P16 image."""
from __future__ import annotations

from pathlib import Path

from experiments.resident_io.serial import parity_table
from experiments.resident_io.traces import check
from experiments.subset_frontier.proof import task
from tools.assembler import assemble, program_bytes

HERE = Path(__file__).resolve().parent


def _image(program):
    image = program.image
    check(program.params["period"] == 16 and tuple(program.params["table"]) == parity_table()
          and len(program_bytes(image)) == 4*126
          and [image["labels"][f"arm{i}_select_idle"] for i in range(2)] == [24, 82],
          "expected the 126-word nine-bit parity image at P16")
    return image


def stream(out, program, *, cover=False, mutant=False):
    """One free symbol per service, one free request per attempt, two fixed free slots."""
    image = _image(program)
    check(not (cover and mutant), "two distinct controls")
    if mutant:
        # Both arms would send TX1. Only an observable assertion may reject it.
        check(program.source.count("payload=TX0") == 1, "missing true arm")
        image = assemble(program.source.replace("payload=TX0", "payload=TX1"))
        check([i for i, (a, b) in enumerate(zip(image["words"], program.image["words"]))
               if a != b] == [85], "changed more than the true DRIVE")
    mode = "cover" if cover else "bmc" if mutant else "prove"
    return task(out, "stream-" + mode, top="bridge", files=[HERE / "bridge.sv"],
                modules=[HERE.parents[1] / "src/m1_data_store.v"], image=image,
                mode=mode, depth={"prove": 12, "cover": 1200, "bmc": 200}[mode],
                flag="-DINDUCTION" if mode == "prove" else "-DDIRECTED",
                covers=3, failure=("bridge", 193) if mutant else None)


def safety(out, program, *, cover=False):
    """Independent of serial framing, chip select discipline, and clock widths."""
    return task(out, "safety-cover" if cover else "safety", top="bridge",
                files=[HERE / "bridge.sv"], image=_image(program),
                mode="cover" if cover else "prove", depth=250 if cover else 25,
                flag="-DSAFETY " + ("-DDIRECTED" if cover else "-DINDUCTION"), covers=2)


def run(out, program):
    return dict(stream=stream(out, program), safety=safety(out, program),
                stream_cover=stream(out, program, cover=True),
                safety_cover=safety(out, program, cover=True),
                wrong_slot=stream(out, program, mutant=True))
