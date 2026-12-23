# SPDX-License-Identifier: Apache-2.0
"""Compare registered data movement on the final B1 and B2 netlists."""
from __future__ import annotations

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from experiments.protocol_pack.run import ROOT, digest
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import sha
from experiments.rows_route import feedback
from . import route

SOURCE = Path(__file__).with_suffix(".sv")
PROGRAM = """set -eu
iverilog -g2012 -s transfer -o /tmp/run cells.v gate.v ram.sv transfer.sv
vvp -n /tmp/run"""


def inputs(kind):
    check(kind in (route.b1.KEY, route.KEY), "unknown payload test target")
    ram, marker, _ = feedback.SOURCE.read_bytes().partition(b"module observed(")
    check(marker and ram.count(b"endmodule") == 1, "expected E0126 masked-memory model")
    script = PROGRAM+(" +b2" if kind == route.KEY else "")+"\n"
    return script, ram


def run(net, cells, kind):
    script, ram = inputs(kind)
    rtl, models = net.read_bytes(), cells.read_bytes()
    with TemporaryDirectory(dir=ROOT / "build") as tmp:
        for name, body in (("gate.v", rtl), ("cells.v", models), ("ram.sv", ram), ("transfer.sv", SOURCE.read_bytes())):
            (Path(tmp) / name).write_bytes(body)
        cmd = ["docker", "run", "--rm", "--pull", "never", "--network", "none", "--cpus", "1",
               "--memory", "1024m", "--mount", f"type=bind,source={tmp},target=/job,readonly",
               "--env", "HOME=/tmp", "-w", "/job", route.dense.BENCH, "sh", "-c", script]
        result = subprocess.run(cmd, capture_output=True, timeout=300)
        log = result.stdout.decode().splitlines()
        check(result.returncode == 0 and not result.stderr,
              "payload test failed "+str(log)+result.stderr.decode())
    return dict(netlist=sha(rtl), models=sha(models), script=sha(script.encode()),
                memory=sha(ram), bench=digest(SOURCE), transcript=log)


def assess(record, data):
    kind = data["variant"]
    script, ram = inputs(kind)
    b2 = int(kind == route.KEY)
    transcript = []
    bits = 0
    for mode in range(4):
        stage, commit = mode & 1, mode >> 1
        sent = 256 if b2 or not stage else 0
        transcript.append(f"b2={b2} stage={stage} commit={commit} sent={sent} bits={8*sent} faults={256-sent}")
        bits += 8*sent
    expected = dict(netlist=data["files"]["nl_v"], models=data["proof"]["equivalence"]["model_sha256"],
                    script=sha(script.encode()), memory=sha(ram), bench=digest(SOURCE), transcript=transcript)
    check(record == expected, "missing data path control or workload")
    return dict(programs=4, active_cases=1024, serial_bits=bits, expected_faults=1024-bits//8,
                status="PASS_REGISTER_TRANSFER")


def check_feedback(record, data, control):
    """Rerun E0126's memory witness without assuming critical path identities stayed unchanged."""
    baseline = control["feedback"]
    instances = sorted(data["paths"]["q"])
    expected = dict(netlist=data["files"]["nl_v"], models=data["proof"]["equivalence"]["model_sha256"],
                    instances=instances, bench=sha(feedback.bench(instances)), script=baseline["script"],
                    transcript=baseline["transcript"])
    check(record == expected, "E0126 read/branch witness changed")
    return dict(program_words=255, address_xor=255, matched_state_bits=len(instances),
                equal_program_control=True, disabled_control=True)
