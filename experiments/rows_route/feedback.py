# SPDX-License-Identifier: Apache-2.0
"""Check a real read-to-address dependence with launched bit 12 under two legal programs."""
from __future__ import annotations

from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from experiments.protocol_pack.run import ROOT, digest
from experiments.resident_io.traces import check
from experiments.routed_pareto.audit_routes import CORNERS, sha
from experiments.routed_pareto.closures import stage
from . import route

SOURCE = Path(__file__).with_suffix(".sv")
SLOW = "nom_slow_1p08V_125C"
PROGRAM = """set -eu
iverilog -g2012 -s feedback -o /tmp/run cells.v gate.v feedback.sv
vvp -n /tmp/run
vvp -n /tmp/run +mirror
vvp -n /tmp/run +same
"""


def bench(instances):
    check(instances == sorted(set(instances)) and len(instances) == 157 and
          all(re.fullmatch(r"_\d+_", s) for s in instances), "incomplete B1 observation")
    text = SOURCE.read_bytes()
    marker = b"/* ALL_Q */ 157'bx"
    check(text.count(marker) == 1, "missing watch list")
    return text.replace(marker, ",".join("dut."+name+".Q" for name in instances).encode())


def observe(net, models):
    """Use the final netlist verbatim and compare even the hidden DFF outputs."""
    text, library = net.read_bytes(), models.read_bytes()
    flops = sorted(re.findall(r"^ +sg13cmos5l_dfrbpq_1 (\w+) ", text.decode(), re.M))
    harness = bench(flops)
    with TemporaryDirectory(dir=ROOT / "build") as tmp:
        for name, body in (("gate.v", text), ("cells.v", library), ("feedback.sv", harness)):
            (Path(tmp) / name).write_bytes(body)
        cmd = ["docker", "run", "--rm", "--pull", "never", "--network", "none", "--cpus", "1",
               "--memory", "1024m", "--mount", f"type=bind,source={tmp},target=/job,readonly",
               "--env", "HOME=/tmp", "-w", "/job", route.dense.BENCH, "sh", "-c", PROGRAM]
        result = subprocess.run(cmd, capture_output=True, timeout=120)
        log = result.stdout.decode().splitlines()
        check(result.returncode == 0 and not result.stderr,
              "feedback simulation failed "+str(log)+result.stderr.decode())
    return dict(netlist=sha(text), models=sha(library), instances=flops, bench=sha(harness),
                script=sha(PROGRAM.encode()), transcript=log)


def collect(folder, models):
    """Retain the slow setup path to each SRAM address pin and the two worst hold registers."""
    _, net, _ = route.design(folder)
    data = observe(net, models)
    report = stage(folder / "src/runs/routed", "openroad-stapostpnr") / SLOW / "max.rpt"
    body = report.read_text(encoding="utf-8")
    check(f" {SLOW} Corner " in body, "wrong SRAM path corner")
    paths = []
    for block in body.split("Startpoint: ")[1:]:
        if "store.program_memory/A_ADDR[" in block:
            pin = "store.program_memory (rising edge-triggered flip-flop clocked by clk)"
            header = " ".join(block.split("Fanout", 1)[0].split())
            check(header == f"{pin} Endpoint: {pin} Path Group: clk Path Type: max", "unexpected address path")
            paths.append([s.strip() for s in block.splitlines() if "slack (" in s or
                          any("store.program_memory/"+pin in s for pin in ("A_DOUT[", "A_ADDR["))])
    flops = dict(re.findall(r"^ +sg13cmos5l_dfrbpq_1 (\w+) \([^;]+?\.Q\(([^)]+)\)",
                            net.read_text(encoding="utf-8"), re.M))
    check(sorted(flops) == data["instances"] and digest(net) == data["netlist"], "missing DFF outputs")
    data.update(report=digest(report), paths=paths, q={k: v.strip().removeprefix("\\") for k, v in flops.items()})
    return data


def assess(data, row):
    witness = data["feedback"]
    check(witness["netlist"] == row["files"]["nl_v"] and
          witness["models"] == data["proof"]["equivalence"]["model_sha256"] and
          witness["script"] == sha(PROGRAM.encode()) and witness["bench"] == sha(bench(witness["instances"])) and
          re.fullmatch("[0-9a-f]{64}", witness["report"]), "wrong feedback proof inputs")
    expected = []
    for origin, same in ((1, False), (254, False), (1, True)):
        target = 255-origin
        at = (target << 24) + (target << 16) + 32
        other = at if same else at+(1 << 12)
        halt = 0xa0 + target % 32
        expected += [f"same={int(same)} matched=1 dout={at:08x}/{other:08x} "
                     f"address={origin:02x}/{(origin if same else target):02x}",
                     f"halt={halt:02x}/{halt:02x} enabled=33/{33 if same else 1}"]
    check(witness["transcript"] == expected, "wrong address dependence or negative control")
    check(row["critical_memory_pins"][SLOW]["setup"] == ["A_DOUT[12]", "A_WEN"], "changed setup launch")
    slacks = {}
    for launch, capture, end in witness["paths"]:
        pin = re.search(r" v store\.program_memory/A_ADDR\[([0-7])\] ", capture)
        slack = re.fullmatch(r"([0-9]+\.\d{6})\s+slack \(MET\)", end)
        check(" ^ store.program_memory/A_DOUT[12] " in launch and pin and slack and pin[1] not in slacks and
              float(slack[1]) >= row["quality"]["corners"][SLOW]["setup_ns"]-1e-6,
              "unconfirmed address endpoint")
        slacks[pin[1]] = float(slack[1])
    check(set(slacks) == set("01234567"), "missing SRAM address bit")
    q = witness["q"]
    hold = {k: [q[n] for n in row["critical_paths"][k]["hold"]] for k in CORNERS}
    check(sorted(q) == witness["instances"] and sorted(q.values()) == route.inventory(route.KEY)["paired"] and
          all(pair == ["input_sync.metastability_stage[5]", "engine.sampled_inputs[5]"] for pair in hold.values()),
          "changed hold path")
    return dict(status="PASS_B1_ADDRESS_WITNESS", matching_state_bits=len(q), source="A_DOUT[12]",
                setup_ns_by_address_bit=slacks, worst_hold_registers=hold[SLOW], program_words=255,
                starts=[1, 254], address_xor=255, same_program_xor=0, disabled_xor=0, enabled_edges=[33, 1])
