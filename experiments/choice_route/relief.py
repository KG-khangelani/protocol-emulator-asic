# SPDX-License-Identifier: Apache-2.0
"""Choose and check buffers using the original, unmodified A3 placement and route."""
from __future__ import annotations

from decimal import Decimal
from itertools import combinations
import re
from statistics import median
import subprocess

from experiments.dense_route import interconnect
from experiments.protocol_pack.run import ROOT, digest
from experiments.resident_io.traces import check
from experiments.routed_pareto import closures, run_routed_pareto as flow
from experiments.routed_pareto.audit_routes import TOP, sha
from tools.assembler import json_bytes

# These fixtures fix the retry before its route starts. Capture recomputes them.
BRANCHES = {
    "_0296_": (449.16, 507.465, 4, "_3825_/A _3829_/A1 _3835_/A _5315_/A"),
    "_0408_": (189.96, 567.0, 4, "_4709_/A _4713_/B1 _4745_/C1 _5090_/A1"),
    "_0630_": (170.64, 618.03, 4, "_4372_/A _5465_/A _5498_/A _6050_/B1"),
    "_0707_": (261.84, 566.055, 4, "_4232_/C _4261_/B1 _4317_/A1 _4319_/A _4347_/A _4914_/A"),
    "_1251_": (266.4, 653.94, 4, "_4810_/A _5194_/A0 _5272_/A _5300_/A _6230_/A"),
    "_1535_": (419.52, 534.87, 4, "_5143_/A _5168_/A _5193_/A"),
    "_1707_": (278.64, 582.12, 4, "_5824_/A _5827_/A _5830_/A"),
    "_1719_": (207.72, 569.835, 4, "_6073_/A2 _6112_/B"),
    "_1721_": (222.72, 575.505, 4, "_5602_/A _6115_/B"),
    "_2277_": (277.8, 614.25, 4, "_6069_/A _6090_/A _6120_/A _6180_/A _6186_/A _6206_/A"),
    "_2556_": (257.52, 494.235, 4, "_3331_/A _3340_/A_N _3341_/B _3347_/C _3348_/A _3542_/A"),
    "_2590_": (254.88, 522.585, 4, "_3331_/C _3340_/B _3341_/A_N _3347_/D _3348_/B _3929_/A"),
    "_2700_": (264.48, 466.83, 4, "_3441_/A _3455_/C _3496_/A1 _3541_/A1 _4125_/A1 _4336_/B"),
    "_2909_": (250.92, 548.1, 4, "_3652_/A _3654_/A1 _3676_/A1 _3677_/A1 _3931_/A1 _4547_/A"),
}
READ = {
    0: "_3484_/D _3886_/B _4964_/A0 _5424_/A1",
    1: "_3483_/D _3886_/C _5003_/A0 _5454_/A1",
    2: "_3484_/C _3886_/A _4070_/A1 _5014_/A0",
    3: "_3483_/C _3853_/D _5024_/A0 _5431_/A",
    4: "_3483_/A _3854_/A _5033_/A0 _5457_/A1",
    5: "_3484_/B _3853_/B _5042_/A0 _5470_/A1",
    6: "_3483_/B _3853_/C _5052_/A0 _5480_/A1",
    7: "_3484_/A _3853_/A _5062_/A0 _5490_/A1",
    8: "_3488_/D _4964_/A2 _5499_/B2 _5919_/A1",
    9: "_3488_/B _5003_/A2 _5510_/A1",
    11: "_3490_/D _4095_/B2 _5024_/A1 _5749_/A1",
    12: "_3490_/B _4046_/B2 _5033_/A1 _5536_/A1",
    25: "_3424_/A _3556_/B1",
}
GROUPS = list(BRANCHES.values())
for bit, pins in READ.items():
    x = (3091+1124*bit if bit < 16 else 35861)/100
    GROUPS.append((x, 436.05, 8, pins))
GROUPS.extend([(223.28, 436.05, 4, "store.program_memory/A_MEN"),
               (228.72, 449.82, 4, "store.program_memory/A_DIN[9]")])
# Byte lane 1 already has two distinct drivers in the original placement.
for i, x in ((0, 48.28), (4, 93.24), (16, 273.8), (20, 318.76), (24, 363.72), (28, 408.68)):
    GROUPS.append((x, 436.05, 8, " ".join(f"store.program_memory/A_BM[{i+j}]" for j in range(4))))


def split(points):
    """Minimize the larger new half-perimeter at a candidate location per sink group."""
    driver, = [p for p in points if p.endswith(("/X", "/Y", "/Q"))]
    sinks = sorted(set(points)-{driver})
    check(len(sinks) == 8, "expected eight sinks")

    def span(coords):
        return sum(max(values)-min(values) for values in zip(*coords))

    choices = []
    for size in range(2, 7):
        for group in combinations(sinks, size):
            branch = [points[p] for p in group]
            rest = [points[p] for p in points if p not in group]
            center = tuple(median(v) for v in zip(*branch))
            site = tuple(round((a+b)/2) for a, b in zip(points[driver], center))
            first, second = span([*rest, site]), span([*branch, site])
            choices.append(((max(first, second), first+second, abs(4-size), group), site))
    score, (x, y) = min(choices)
    return x/1000, y/1000, 4, " ".join(score[-1])


def ratios(text, names):
    """Maximum reported partial or cumulative ratio over its positive limit per net."""
    scores = {}
    for block in text.split("Net: ")[1:]:
        name = block.split()[0]
        if name not in names:
            continue
        terms = re.findall(r"area ratio:\s+(\d+\.\d{2})\s+Required ratio:\s+(\d+\.\d{2})\s+", block)
        check(len(terms) == block.count("Required ratio:"), "unparsed antenna test")
        for value, limit in terms:
            a, b = (int(Decimal(v)*100) for v in (value, limit))
            if b > 0 and (name not in scores or a*scores[name][1] > b*scores[name][0]):
                scores[name] = [a, b]
    check(scores.keys() == names, "incomplete antenna survey")
    return scores


def survey(folder, *, threshold_percent=40):
    """Query DRT iteration zero, before detailed antenna repair. Keep global diodes."""
    check(type(threshold_percent) is int and 0 <= threshold_percent <= 100, "invalid survey threshold")
    run = folder / "src/runs/routed"
    trial = closures.stage(run, "openroad-detailedrouting") / "drt-run-0" / (TOP+".odb")
    cmd = ["docker", "run", "--rm", "-i", "--pull", "never", "--network", "none", "--cpus", "1",
           "--memory", "1200m", "--mount",
           f"type=bind,source={folder},target=/workspace/{folder.relative_to(ROOT).as_posix()},readonly",
           flow.LIBRELANE_IMAGE, "openroad", "-threads", "1", "-no_splash", "-exit", "/dev/stdin"]
    query = (f"read_db /workspace/{trial.relative_to(ROOT).as_posix()}\n"
             "check_antennas -verbose -report_file /dev/stdout\n")
    report = subprocess.check_output(cmd, input=query.encode(), timeout=180).decode()
    _, native, _ = closures.native_stage(run)
    _, cells, nets, _ = interconnect.read(native / (TOP+".def"))
    names = {n for n, (use, pins) in nets.items() if use == "SIGNAL" and len(pins) == 9
             and not {"PIN", "store.program_memory"} & {p.split("/")[0] for p in pins}}
    scores = ratios(report, names)
    points = {n: {p: list(cells[p.split("/")[0]][1:]) for p in nets[n][1]}
              for n in sorted(scores) if 100*scores[n][0] >= threshold_percent*scores[n][1]}
    return dict(pre_diode_odb=digest(trial), maxima_x100=scores, points=points)


def collect(folder):
    """Also confirm the A3 read-wire fixtures against the unmodified native DEF."""
    _, native, _ = closures.native_stage(folder / "src/runs/routed")
    _, _, nets, _ = interconnect.read(native / (TOP+".def"))
    for i, loads in READ.items():
        pins = nets[fr"store.memory_data\[{i}\]"][1]
        check(sorted([*loads.split(), f"store.program_memory/A_DOUT[{i}]"]) == pins, "wrong read sinks")
    return survey(folder)


def analyze(plain, retry):
    data = plain["survey"]
    scores = data["maxima_x100"]
    check(len(scores) == 271 and re.fullmatch("[0-9a-f]{64}", data["pre_diode_odb"]) and
          all(type(a) is int and type(b) is int and a >= 0 and b > 0 for a, b in scores.values()),
          "wrong eight-load survey")
    check({n for n, (a, b) in scores.items() if 5*a >= 2*b} == set(BRANCHES)
          and {n: split(p) for n, p in data["points"].items()} == BRANCHES, "wrong antenna branch plan")
    failed = {v["net"] for v in plain["fanout"].values()}
    check({n for n, (a, b) in scores.items() if a > b} == failed and
          all("antennanp" in v["loads"].values() for v in plain["fanout"].values()), "unexplained extra loads")
    wires = plain["read_wire_pf"]
    check({int(i) for i, cap in wires.items() if cap > .035} == set(READ)
          and all(retry["read_wire_pf"][str(i)] < wires[str(i)] for i in READ), "wrong read-wire response")
    sources = {change["source"] for change in retry["interconnect"]["edits"].values()}
    check(set(BRANCHES) | {fr"store.memory_data\[{i}\]" for i in READ} <= sources,
          "missing original driver in retry")
    return dict(eight_load_logic_nets=len(scores), over_limit=sorted(failed), split=len(BRANCHES),
                read_bits=sorted(READ), other=len(GROUPS)-len(READ)-len(BRANCHES),
                maxima_sha256=sha(json_bytes(scores)))
