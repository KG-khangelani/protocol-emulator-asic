# SPDX-License-Identifier: Apache-2.0
"""Probe every scratch-to-payload register pair on the two final layouts."""
from __future__ import annotations

import re
import subprocess

from experiments.choice_route import timing
from experiments.protocol_pack.run import digest
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import CORNERS, FINAL, sha
from . import route

CELL = "sg13cmos5l_dfrbpq_1"
MODES = {"setup": "max", "hold": "min"}
INPUTS = ("nl_v", "sdc", "spef")


def aliases(text):
    matches = re.findall(r"^ +sg13cmos5l_dfrbpq_1 (\w+) \([^;]+?\.Q\(([^)]+)\)", text, re.M)
    check(len(matches) == 157, "wrong B-series flip-flop count")
    return {k: name.strip().removeprefix("\\") for k, name in matches}


def queries(kind, names):
    variant = route if kind == route.KEY else route.b1
    check(sorted(names.values()) == variant.inventory(kind)["paired"] and
          all(re.fullmatch(r"_\d+_", n) for n in names), "unexpected register identities")
    scratch = "data_store.stage_byte" if kind == route.KEY else "engine.scratch"
    by_q = {v: k for k, v in names.items()}
    banks = [[by_q[f"{signal}[{i}]"] for i in range(8)]
             for signal in (scratch, "data_store.tx_payload", "data_store.tx_payload_alt")]
    for side, mode in MODES.items():
        # Exercise each named launch and destination pin, even if the
        # requested cross-bank paths are all absent.
        for bank in banks:
            for cell in bank:
                yield side, mode, cell, cell, "control"
        for i, cell in enumerate(banks[0]):
            for slot, bank in enumerate(banks[1:]):
                for j, target in enumerate(bank):
                    name = str(i) if slot == 0 and i == j else "off"
                    yield side, mode, cell, target, name


def script(corner, kind, names):
    setup, marker, _ = timing.script(corner).partition("report_worst_slack")
    check(marker and f"read_spef /final/{FINAL['spef']}\n" in setup, "wrong STA inputs")
    lines = [setup]
    for _, mode, cell, target, _ in queries(kind, names):
        lines.append(f'puts "PAIR {mode} {cell}/Q {target}/D"')
        lines.append(f"report_checks -from [get_pins {cell}/Q] -to [get_pins {target}/D] "
                     f"-digits 6 -path_delay {mode} -format summary")
    return "\n".join(lines)+"\n"


def collect(folder, row):
    final = folder / "src/runs/routed/final"
    inputs = {k: row["files"][k] for k in INPUTS}
    check(inputs == {k: digest(final / FINAL[k]) for k in INPUTS}, "unmatched timing views")
    names = aliases((final / FINAL["nl_v"]).read_text(encoding="utf-8"))
    flow = route.dense.flow
    cmd = ["docker", "run", "--rm", "-i", "--pull", "never", "--network", "none", "--cpus", "1",
           "--memory", "1250m", "--mount", f"type=volume,source={flow.PDK_VOLUME},target=/pdk,readonly",
           "--mount", f"type=bind,source={final},target=/final,readonly", flow.LIBRELANE_IMAGE,
           "sta", "-no_splash", "-exit", "/dev/stdin"]
    reports = {}
    for corner in CORNERS:
        body = script(corner, row["variant"], names).encode()
        run = subprocess.run(cmd, input=body, capture_output=True, check=True, timeout=180)
        check(not run.stderr, "standalone path diagnostic "+run.stderr.decode())
        reports[corner] = dict(script=sha(body), text=run.stdout.decode())
    check(inputs == {k: digest(final / FINAL[k]) for k in INPUTS}, "timing inputs changed")
    return dict(inputs=inputs, q=names, reports=reports)


def assess(data, row):
    kind = row["variant"]
    names, reports = data["q"], data["reports"]
    check(data["inputs"] == {k: row["files"][k] for k in INPUTS} and set(reports) == set(CORNERS),
          "wrong timing comparison")
    result = {}
    for corner, job in reports.items():
        check(job["script"] == sha(script(corner, kind, names).encode()), "different endpoint query")
        lines = [" ".join(s.split()) for s in job["text"].splitlines() if s.strip()]
        controls, absent, paths = 0, 0, {side: {} for side in MODES}
        for i, (side, mode, cell, target, signal) in enumerate(queries(kind, names)):
            heading = [f"PAIR {mode} {cell}/Q {target}/D", "Startpoint Endpoint Slack", "-"*84]
            check(lines[4*i:4*i+3] == heading and len(lines) > 4*i+3, "missing or changed path request")
            text = lines[4*i+3]
            if signal == "off" or (kind == route.b1.KEY and signal != "control"):
                check(text == "No paths found.", "unexpected payload path "+text)
                absent += 1
                continue
            prefix = f"{cell}/Q ({CELL}) {target}/D ({CELL}) "
            check(text.startswith(prefix) and re.fullmatch(r"\d+\.\d{6}", text[len(prefix):]),
                  "missing or failing register path "+text)
            slack = float(text[len(prefix):])
            check(slack >= row["quality"]["corners"][corner][side+"_ns"]-1e-6, "inconsistent register slack")
            if signal == "control":
                controls += 1
            else:
                paths[side][signal] = slack
        found = 8 if kind == route.KEY else 0
        check(len(lines) == 4*304 and controls == 48 and absent == 256-2*found and
              all(set(v) == set(map(str, range(found))) for v in paths.values()), "incomplete endpoint grid")
        result[corner] = dict(self_checks=controls, missing_by_design=absent, tx0_slack_ns=paths)
    return result
