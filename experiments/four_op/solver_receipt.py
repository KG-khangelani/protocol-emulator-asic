# SPDX-License-Identifier: Apache-2.0
"""Retain the executed SBY verdict and top-level VCD values for a projection."""
from __future__ import annotations

import re

from experiments.resident_io.traces import check


def commands(path):
    return [" ".join(s.split()) for s in path.read_bytes().decode().splitlines() if s.strip()]


def check_yosys(job, script):
    ran = [s for s in commands(job / "check/model/design.ys") if not s.startswith("#")]
    check(ran == script + ["hierarchy -smtcheck", "rename -witness",
                           "write_jny -no-connections ../model/design.json",
                           "write_rtlil ../model/design.il"], "wrong projection script")


def summary(job, result):
    status = (job / "check/status").read_bytes().decode().split()
    check(status[:2] == [result["status"], "2" if result["status"] == "FAIL" else "0"],
          "wrong projection status")
    raw = (job / "run.log").read_bytes()
    check(raw == (job / "check/logfile.txt").read_bytes(), "inconsistent projection logs")
    lines = [s.partition("[check] ")[2] for s in raw.decode().splitlines()]
    rows = [re.sub(r"pair\.\S+ at pair\.sv:(\d+)\.\d+-\d+\.\d+ step ", r"pair.sv:\1 step ",
                   s.removeprefix("summary: ").strip()) for s in lines
            if s.startswith(("summary: ", "DONE ")) and not s.startswith("summary: Elapsed ")]
    check(rows and lines[-1] == rows[-1], "unfinished projection log")
    return rows


def witness(path, step, signals):
    """Sample the predicate immediately before the registered assertion or cover."""
    text = path.read_bytes().decode()
    stamps = [int(t) for t in re.findall(r"(?m)^#(\d+)\r?$", text)]
    header, *samples = re.split(r"(?m)^#\d+\r?$", text)
    # This Yosys backend writes two half-cycles per step and a terminal timestamp.
    check(stamps == list(range(0, 10*(step+1)+1, 5)) and not samples[-1].strip(), "wrong witness length")
    scopes = header.split("$scope module ")
    check(len(scopes) >= 2 and scopes[1].startswith("pair $end"), "wrong witness top")
    wires = {name: code for code, name in re.findall(r"\$var \w+ \d+ (\S+) (\S+) ", scopes[1])}
    state = {code: bits for bits, code in re.findall(r"(?m)^b(\S+) (\S+)", "".join(samples[:2*step]))}
    check(all(s in wires and re.fullmatch("[01]+", state.get(wires[s], "")) for s in signals),
          "missing or unknown witness signal")
    return {s: int(state[wires[s]], 2) for s in signals}
