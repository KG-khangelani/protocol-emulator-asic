# SPDX-License-Identifier: Apache-2.0
"""Load the programs and judge the entire pin waveform from independent cell positions."""
from __future__ import annotations

from hashlib import sha256
import json

from experiments.resident_io.traces import Trace, check
from experiments.spi_deadline import run as deadline
from experiments.spi_deadline.firmware import compile_tight
from experiments.spi_deadline.workloads import run_comparison, boundaries, retries, aperture, counterexample
from tools.assembler import assemble
from .firmware import P


def frame_bits(value):
    return [0, *map(int, f"{value:08b}"[::-1]), 1]


def levels(training, a, b):
    return [1] + frame_bits(0x55)*training + frame_bits(a) + frame_bits(b)


def first_disagreement(rows, bits):
    stop = P*len(bits)
    for t, r in enumerate(rows):
        if (r.value, r.oe, r.halted) != (bits[t//P] if t < stop else 1, 1, t >= stop):
            return t
    return None


def exercise(out, name, program):
    params = program.params
    n = params["training"]
    bits = levels(n, params["tx0"], params["tx1"])
    stop = P*len(bits)
    trace = Trace()
    load = trace.load("public", program.image)
    rows = trace.run([0]*(stop+4))
    check(first_disagreement(rows, bits) is None and rows[-1].status == 0xa0+(len(program.image["words"])-1)%32,
          "bad waveform or terminal address "+name)
    # Reconstruct start-to-stop frames using the middle of each observed
    # cell. The tick comparison above also checks its full width.
    received = []
    for i in range(n+2):
        centers = [rows[P*(1+10*i+j)+P//2].value for j in range(10)]
        check(centers[0] == 0 and centers[9] == 1, "bad framing")
        received.append(sum(centers[j+1] << j for j in range(8)))
    check(received == [0x55]*n + [params["tx0"], params["tx1"]], "byte order")
    trace.write(out / (name+".hex"))
    return trace.summary(), dict(load=load, cells=len(bits), halt_edge=stop+1, bytes=received,
                                 terminal=rows[-1].status, wire_sha256=sha256(bytes(r.value for r in rows)).hexdigest())


def altered(source, before, after):
    check(source.count(before) == 1, "control moved")
    return assemble(source.replace(before, after))


def controls(out, programs):
    pin, split = programs["pin"], programs["split"]
    early = altered(split.source, "WAIT cycles=431\nLOOP count=80", "WAIT cycles=430\nLOOP count=80")
    swapped = altered(split.source, "payload=TX1", "payload=TX0")
    trace, verdicts = Trace(), {}
    # A raw high at step 0 reaches the pending pin test at step 2.
    for key, image, length, level, expected in (("pin_high", pin.image, 10, 128, 3),
                                              ("early", early, P+1, 0, P-1),
                                              ("duplicate", swapped, P*181+4, 0, 172*P)):
        trace.load(key, image)
        rows = trace.run([level]*length)
        actual = first_disagreement(rows, levels(5 if key == "pin_high" else 16, 0xa5, 0x3c))
        check(expected == actual, ("missed control", key, actual))
        verdicts[key] = dict(first_mismatch=actual, binary_sha256=image["binary_sha256"])
    trace.write(out / "controls.hex")
    return trace.summary(), verdicts


def tight(out):
    """Regenerate the precise G31 workload used for both gate netlists."""
    trace = Trace()
    trace.load("entry", compile_tight().image)
    run_comparison(trace)
    boundaries(trace)
    retries(trace)
    aperture(trace, "last")
    counterexample(trace, "last")
    trace.write(out / "tight.hex")
    reference = json.loads(deadline.EVIDENCE.read_bytes())["model"]["traces"]["tight"]
    check(trace.summary() == reference, "G31 trace mismatch")
    return reference


def model(out, programs):
    traces, results = {}, {}
    for name, program in programs.items():
        traces[name], results[name] = exercise(out, name, program)
        print(name, results[name]["halt_edge"], traces[name]["edges"], flush=True)
    traces["controls"], wrong = controls(out, programs)
    traces["tight"] = tight(out)
    return dict(traces=traces, observations=results, controls=wrong)
