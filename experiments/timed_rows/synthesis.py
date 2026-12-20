# SPDX-License-Identifier: Apache-2.0
"""Same isolated engine boundary for all three generic synthesis controls."""
from __future__ import annotations

from hashlib import sha256
import json
import re
import subprocess

from experiments.dense_store.run import LOCK
from experiments.resident_io.traces import check
from experiments.timed_choice import rtl as choice
from . import rtl

SCRIPT = "read_verilog m1_engine.v; hierarchy -check -top m1_engine; synth -top m1_engine; stat; check -assert"
FIRST = "90a251280bfa887f9898a5488adacd01be172c46db9a5926e703d42fff7a5a7f"
COUNTS = {"a3": (1752, 112), "rejected": (558, 50), "b1": (601, 50)}


def first():
    data = rtl.ENGINE.read_bytes()
    data = data.replace(b"Port = 3'd7", b"Invalid = 3'd7")
    data = data.replace(b"(action == Port && instruction[15:13] != 3'd0)", b"action == Invalid")
    data = data.replace(b"(action == Port || a)", b"a")
    data = rtl.splice(data, b"                        Port: begin", b"                        default:", b"")
    check(sha256(data).hexdigest() == FIRST, "lost first design")
    return data


def measure(out, source, version, lint):
    out.mkdir()
    code = out / "m1_engine.v"
    code.write_bytes(source)
    if lint:
        subprocess.run(["verilator", "--lint-only", "--Wall", "--top-module", "m1_engine", code.name],
                       cwd=out, timeout=120, check=True)
    subprocess.run(["yosys", "-q", "-l", "stat.log", "-p", SCRIPT], cwd=out, timeout=180, check=True)
    log = (out / "stat.log").read_text(encoding="utf-8")
    check(version in log and "Found and reported 0 problems." in log and code.read_bytes() == source,
          "tool, source or check mismatch")
    stats = log.rsplit("=== m1_engine ===", 1)[1]
    histogram = re.findall(r"^ +([0-9]+) +(\$_\w+_)\s*$", stats, re.MULTILINE)
    count = int(re.search(r"^ +([0-9]+) cells$", stats, re.MULTILINE)[1])
    check(sum(int(n) for n, _ in histogram) == count, "unaccounted cells")
    return count, sum(int(n) for n, key in histogram if "DFF" in key)


def run(out=None):
    version = json.loads(LOCK.read_bytes())["developer_workbench"]["tools"]["yosys"]["expected_output"]
    data = {"a3": choice.sources()["m1_engine.v"], "rejected": first(), "b1": rtl.ENGINE.read_bytes()}
    measurements = {}
    for name, source in data.items():
        want = COUNTS[name]
        if out:
            seen = measure(out / name, source, version, name == "b1")
            check(seen == want, ("different generic synthesis", name, seen))
        measurements[name] = dict(sha256=sha256(source).hexdigest(), cells=want[0], flop_bits=want[1])
    return dict(yosys=version, command=SCRIPT, engine_only=measurements)
