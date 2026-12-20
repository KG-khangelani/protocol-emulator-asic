# SPDX-License-Identifier: Apache-2.0
"""Serial images and negative controls for the isolated E0072 seven-op engine."""
from __future__ import annotations

import ast
from functools import cache
from math import comb

from experiments.protocol_pack.run import ROOT, require
from tools.assembler import TARGET, assemble

EXAMPLES = ROOT / "programs/od128-sram-v1"
LEGACY = ROOT / "test/test_pareto_min7_public.py"
CLASSES = ("SET", "WAIT", "LOOP", "WAIT_PIN", "DRIVE", "SAMPLE", "HALT")
DRIVE = "DRIVE tx=0 rx=1 order=lsb mask=0 value=0"
SAMPLE = "SAMPLE tx=0 rx=1 order=lsb delay="
IDLE = "SET mask=1 value=1 oe=1"
START = "SET mask=1 value=0 oe=1"


def header(idle, first=255, second=255):
    return [f".target {TARGET}", f".idle {idle}", f".data TX0 {first}", f".data TX1 {second}"]


def original_tx():
    """Read the historical string without importing the original cocotb module."""
    tree = ast.parse(LEGACY.read_bytes())
    assignments = [n.value for n in tree.body if isinstance(n, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "UART_TX_7OP" for t in n.targets)]
    require(len(assignments) == 1, "lost E0072 transmitter")
    return ast.literal_eval(assignments[0])


def transmit(period):
    """Hold all 20 wire cells exactly. Sample bit seven on its first available tick."""
    require(period in (2, 434), "unsupported TX witness")
    # Layout the two frame bodies so the host sees terminal PC 7 modulo 32.
    # At P=2 all instructions cost one tick. Skip one word at the idle edge.
    lines = header(0, 0x55, 0xaa) + [IDLE]
    lines += ["LOOP count=0 end=idle_end", "WAIT cycles=0", "idle_end:"] if period == 2 else ["WAIT cycles=0"]
    for frame in range(2):
        lines.append(START)
        drive = DRIVE + f" payload=TX{frame}"
        pair = [drive, SAMPLE + str(period-2)]
        if frame == 0:
            repeated = 3 if period == 2 else 4
            if period > 2:
                lines.append(f"WAIT cycles={period-3}")
            lines += [f"LOOP count={repeated} end=tail", *pair, "tail:"]
            lines += pair * (7-repeated)
        else:
            lines += [f"WAIT cycles={period-2}"] + pair * 7
        lines += [drive, SAMPLE + "0"]
        if period > 2:
            lines.append(f"WAIT cycles={period-3}")
        lines += [IDLE, f"WAIT cycles={period-2}"]
    return lines + ["HALT"]


def receive(period, *, center=False):
    """Keep the original host HALT status and both eighth-sample commit edges."""
    require(4 <= period <= 32766 and period % 2 == 0, "invalid RX period")
    preamble = [f"WAIT_PIN pin=1 level=0 timeout={2*period}", f"WAIT cycles={period//2-2}",
                "WAIT_PIN pin=1 level=0 timeout=0"]
    trailer = [f"WAIT cycles={period-2}", "WAIT_PIN pin=1 level=1 timeout=0"]
    regular = [DRIVE, SAMPLE + str(period-2)]
    # At the first center either enable the dummy output, or take the sample.
    # Shorten the interval to sample two by the same tick in the former case.
    first = [f"WAIT cycles={period-2-int(center)}", DRIVE, SAMPLE+"0",
             DRIVE, SAMPLE+str(period-3+int(center))] + regular * 6
    # TX is already high on the second frame. Prepare each sample one tick
    # before its center for the first five bits, then use delayed captures.
    second = [f"WAIT cycles={period-4}", "LOOP count=5 end=last_three",
              DRIVE, SAMPLE+"0", f"WAIT cycles={period-3}", "last_three:",
              DRIVE, SAMPLE+"0"] + regular * 2
    return header(2) + ["WAIT cycles=0", *preamble, *first, *trailer,
                         *preamble, *second, *trailer, "HALT"]


def images():
    sources = {"legacy": original_tx()}
    for period in (2, 434):
        sources[f"tx{period}"] = "\n".join(transmit(period)) + "\n"
    for period in (4, 434):
        for kind in ("pin", "center"):
            sources[f"{kind}{period}"] = "\n".join(receive(period, center=kind == "center")) + "\n"
    for mode in range(4):
        for order in ("lsb", "msb"):
            name = f"spi_mode{mode}_{order}"
            sources[name] = (EXAMPLES / (name+".asm")).read_text(encoding="ascii")
    for name, n in (("early", -1), ("late", 1)):
        # Shift the first clock transition of each cell. Compensate the delay
        # so the next launch and the byte commit stay put.
        sources[name] = sources["spi_mode0_msb"].replace(
            "cycles=HALF-2", f"cycles={23+n}").replace("delay=HALF-2", f"delay={23-n}")
    prefix = header(0, 0xa5, 0)
    for name, word in (("step", "SHIFT_STEP tx=0 rx=1 order=lsb"),
                       ("burst", "SHIFT_BURST tx=0 rx=1 order=lsb period=434"),
                       ("orphan", "SHIFT_BURST tx=0 rx=1 order=lsb period=32768"),
                       ("overlap", "SHIFT_BURST tx=0 rx=1 order=lsb period=16448")):
        sources[name] = "\n".join([*prefix, word, "HALT"])+"\n"
    for kind, pair in (("drive_trap", ["SHIFT_BURST tx=0 rx=1 order=lsb period=16384", SAMPLE+"0"]),
                       ("sample_trap", [DRIVE, "SHIFT_BURST tx=0 rx=1 order=lsb period=32768"]),
                       ("plain", [DRIVE, SAMPLE+"0"])):
        sources[kind] = "\n".join([*prefix, "LOOP count=8 end=finished", *pair, "finished:", "HALT"])+"\n"
    return sources


@cache
def catalog():
    programs = {name: assemble(source) for name, source in images().items()}
    for name, image in programs.items():
        if name not in ("step", "burst", "orphan", "overlap", "drive_trap", "sample_trap"):
            require(not {i["opcode"] for i in image["instructions"]}.difference(CLASSES), name)
        if name.startswith(("tx", "pin", "center")):
            require(len(image["words"]) == 40, "host status layout "+name)
    return programs


def decoder():
    """How many legal bursts would collide if phase decode ignored bit 21?"""
    # The real RTL tests the raw bit. The two mutants differ from the
    # executable reference only by that bit in one instruction each.
    programs = catalog()
    for key, where in (("drive_trap", 1), ("sample_trap", 2)):
        changes = [int(a, 16) ^ int(b, 16) for a, b in zip(
            programs["plain"]["words"], programs[key]["words"], strict=True)]
        require(changes == [int(i == where) << 21 for i in range(4)], "wrong bit-21 control")
    pin_orders = 2 * comb(8, 2) * 2
    probes = [p for p in range(2, 65536) if p >> 14 == 1 and not (p >> 6 & 3)]
    require(len(probes) == 64 * 64, "wrong mask enumeration")
    return dict(orders_and_pin_pairs=pin_orders, legal_bursts=pin_orders * 65534,
                if_bit21_ignored=dict(drive=pin_orders * len(probes),
                                      prepared_sample=pin_orders * 16384))
