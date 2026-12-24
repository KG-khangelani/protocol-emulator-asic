# SPDX-License-Identifier: Apache-2.0
"""Replay public 0x22 experiments from the standalone Python ZIP."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
from typing import NamedTuple
from zipfile import ZipFile

from tools.assembler import artifacts, assemble, load_plan
from tools.od128_sim import Od128Chip


class Trial(NamedTuple):
    receipt: str
    stream: str
    image: str
    first: int
    stop: int
    clip: int
    length: int


# Bounds refer to original public test rows. No private state or transitions
# from the reference implementation enter the independent model.
TRIALS = {
    "detector": Trial("E0091", "events", "detector", 95032, 102384, 95184, 72),
    "serial": Trial("E0091", "uart", "parity", 0, 90599, 456, 709),
    "spi": Trial("E0103", "tight", "tight", 0, 244798, 207598, 535),
    "bridge": Trial("E0104", "continuous", "parity", 0, 538659, 66593, 910),
    "text": Trial("E0104", "continuous", "printable", 538659, 653645, 539725, 890),
    "retry": Trial("E0104", "retry", "parity", 0, 71792, 35869, 552),
}

RECEIPTS = {
    "E0091": "6699ab924c1b2e95169ff68ac744a85200cd2dd210c630b932f4614eda338c1c",
    "E0103": "512b15b095e51fb20879cea7f3809117f4e2390985c351b8a97ac112469d8514",
    "E0104": "adff182a43b9e708442d25e4b9758a6489e7454639ba41274c5e518644c13ba6",
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validated(read, trial):
    receipt = read(f"records/{trial.receipt}.json")
    check(sha256(receipt).hexdigest() == RECEIPTS[trial.receipt], "different digital receipt")
    record = json.loads(receipt)
    model = record["model"]
    trace = model.get("vectors", model.get("traces"))[trial.stream]
    raw = read(f"records/{trial.receipt}-{trial.stream}.pins")
    check(sha256(raw).hexdigest() == trace["vectors_sha256"] and len(raw) == 6*trace["edges"],
          "different pin stream")
    check(0 <= trial.first <= trial.clip < trial.clip+trial.length <= trial.stop <= trace["edges"],
          "bad trace interval")
    raw = raw[6*trial.first:6*trial.stop]
    directory = f"firmware/{trial.receipt}-{trial.image}/"
    source = read(directory+"program.asm")
    program = assemble(source.decode("utf-8"))
    cost = record.get("programs", model.get("images"))[trial.image]
    check(sha256(source).hexdigest() == cost["source_sha256"] and
          program["binary_sha256"] == cost["binary_sha256"] and len(program["words"]) == cost["words"],
          "program identity mismatch")
    for name, data in artifacts(program).items():
        check(read(directory+name) == data, "different "+directory+name)
    steps = load_plan(program)["steps"]
    check(len(steps) == cost["load_edges"], "load length mismatch")
    for i, step in enumerate(steps):
        controls = (2*step["rst_n"]+step["ena"], step["ui_in"], step["uio_in"])
        check(tuple(raw[6*i:6*i+3]) == controls, f"incorrect loader step {i}")
        check(not (step["host_drives_uio"] and raw[6*i+5]), "driver conflict")
    return raw, cost


def simulate(raw, start):
    machine = Od128Chip()
    for i, (cmd, ui, pins, status, value, oe) in enumerate(struct.iter_unpack("6B", raw)):
        check(cmd < 4, "invalid reset/enable")
        actual = machine.tick(rst_n=cmd >> 1, ena=cmd & 1, ui_in=ui, uio_in=pins)
        seen = (actual["uo_out"], actual["uio_out"], actual["uio_oe"])
        if seen != (status, value, oe):
            raise ValueError(f"mismatch at original edge {start+i}, got {seen}, expected {(status, value, oe)}")


def transitions(data, mask, high=True):
    return [i for i, v in enumerate(data) if bool(v & mask) == high and (i == 0 or (v ^ data[i-1]) & mask)]


def exchange(pins, output, enable, start, stop, late=False):
    """Read MISO on rising SCK, MOSI at the demonstrated valid sample."""
    rises = [i for i in range(start, stop) if pins[i] & 1 and not pins[i-1] & 1]
    check(len(rises) == 8, "missing clock")
    tx = rx = 0
    for i in rises:
        check(enable[i] & 8, "undriven MISO")
        tx = tx*2 + (output[i] >> 3 & 1)
        rx = rx*2 + (pins[i+(14 if late else 2)] >> 1 & 1)
    return tx, rx


def measure(name, raw, load):
    data = raw[6*load:]
    cmd, ui, pins, status, out, oe = [data[n::6] for n in range(6)]
    if name in ("detector", "serial"):
        counts = tuple(len(transitions(out, m)) for m in (16, 32, 64))
        if name == "detector":
            requests = transitions(pins, 1)
            check(len(requests) == 300 and counts == (300, 200, 100), "wrong detector pulse counts")
            for edge in requests:
                check(out[edge+3:edge+10] == bytes([16])*7, "wrong exposure")
                ack = next((t for t in range(edge+9, edge+15) if pins[t] & 2), None)
                step, mask, width = (ack+3, 32, 2) if ack else (edge+17, 64, 3)
                check(out[step:step+width] == bytes([mask])*width, "wrong detector response")
            check(out == oe and out.count(16) == 2100 and out.count(32) == 400 and out.count(64) == 300,
                  "extra detector output")
            return dict(exposures=counts[0], acknowledged=counts[1], alarms=counts[2])
        symbols = set()
        for first in range(5, 5+512*176, 176):
            check(pins[first+8] == 0 and pins[first+168] == 2, "invalid framing")
            word = sum((pins[first+24+16*j] >> 1 & 1) << j for j in range(9))
            check(out[first+171] == (32 if word.bit_count() & 1 else 16), "incorrect parity")
            symbols.add(word)
        check(counts == (256, 256, 0) and out == oe and len(symbols) == 512 and
              out.count(0) == len(out)-512, "wrong parity pulse counts")
        return dict(even=counts[0], odd=counts[1], framing_errors=counts[2])

    if name == "spi":
        # A single public TX0 write starts the 244-cut campaign in E0103.
        prefix, = [i for i, b in enumerate(ui) if b == 0xe1 and pins[i] == 0x59]
        end = ui.index(0x62, prefix)
        start = prefix+3
        tx, rx = exchange(pins, out, oe, end-275, end-11, late=True)
        check(tx == 0x59 and rx == status[end] == 0xef and status[end-1] == 1, "bad final exchange")
        check(set(cmd[start:end]) == {3}, "disabled during retry")
        pins, oe = pins[start:end], oe[start:end]
        selected = transitions(pins, 4, False)
        released = [i for i in transitions(pins, 4) if i > 0]
        check(len(selected) == len(released) == 245 and
              [b-a for a, b in zip(selected, released)] == [*range(5, 249), 264], "lost interruption")
        worst = max(max([j+2 for j in range(8) if oe[i+j] & 8] or [1]) for i in released[:-1])
        check(worst == 6, "wrong release time")
        return dict(interruptions=len(selected)-1, worst_release_clocks=worst, final_tx=tx, final_rx=rx)

    check(set(cmd) == {3} and set(ui) <= {0, 0x62, 0x63}, "host service during acquisition")
    selected = transitions(pins, 4, False)
    released = [i for i in transitions(pins, 4) if i > 0]
    done = transitions(out, 32)
    reads = [i for i, code in enumerate(ui) if code == 0x62]
    check(len(selected) == len(released) and len(done) == len(reads), "incomplete exchange")
    if name == "retry":
        check(len(selected) == 506 and len(done) == 2, "missing interrupted request")
        check([b-a for a, b in zip(selected, released)] == [*range(5, 257), 272]*2, "wrong abort cuts")
        for pos, (a, b) in enumerate(zip(selected, released)):
            if b-a == 272:
                continue
            byte = (0x3c, 0xa5)[pos//253]
            for edge in range(a+4, b):
                bit = 7-(edge-a-4)//32
                check(oe[edge] == 24 and out[edge] == 16+8*(byte >> bit & 1), "changed retry prefix")
            check(out[b+5:b+8] == oe[b+5:b+8] == bytes([16])*3, "lost decision during release")
        completed = [(a, b) for a, b in zip(selected, released) if b-a == 272]
        pairs = [exchange(pins, out, oe, a, b) for a, b in completed]
        check(pairs == [(0x3c, 0x69), (0xa5, 0x69)] and all(status[i] == 0x69 for i in reads),
              "lost previous choice")
        return dict(interruptions=len(selected)-len(done), completed=len(done), replies=[t for t, _ in pairs])

    width = 9 if name == "bridge" else 8
    check(len(done) == len(selected) == (1024 if width == 9 else 256), "missing services")
    replies, symbols, pairs = Counter(), set(), set()
    for a, b, marker, read in zip(selected, released, done, reads):
        first = a-6-16*(width+2)
        check(first >= 0 and not (pins[first+8] & 128) and pins[a-14] & 128, "serial framing")
        symbol = sum(((pins[first+24+16*j] >> 7) & 1) << j for j in range(width))
        expected = ((0xa5, 0x3c)[symbol.bit_count() & 1] if width == 9
                    else 0x96 if 32 <= symbol <= 126 else 0x69)
        tx, rx = exchange(pins, out, oe, a, b)
        check(tx == expected and marker == b+3 and marker < read and
              status[read] == rx and ui[read-1] == 0x63 and status[read-1] == 1, "wrong reply or RX")
        symbols.add(symbol)
        replies[f"0x{tx:02x}"] += 1
        pairs.add((tx, rx))
    check(len(symbols) == (1 << width), "incomplete serial alphabet")
    return dict(services=len(done), symbols=len(symbols), replies=dict(replies), reply_request_pairs=len(pairs))


def waveform(path, name, raw, trial):
    """Write a small public-only VCD at a nominal 20 ns period, without overwriting."""
    first = trial.clip-trial.first
    rows = raw[6*first:6*(first+trial.length)]
    header = ["$timescale 1ns $end", "$scope module public $end", "$var wire 1 ! clk $end"]
    for tag, field, width in zip("ABCDEF", ("rst_n_ena", "ui_in", "uio_in", "uo_out", "uio_out", "uio_oe"),
                                 (2, 8, 8, 8, 8, 8)):
        header.append(f"$var wire {width} {tag} {field} $end")
    if name == "detector":
        aliases = {"ready": (2, 0), "ack": (2, 1), "expose": (4, 4), "latch": (4, 5), "alarm": (4, 6)}
    elif name == "serial":
        aliases = {"data": (2, 1), "even": (4, 4), "odd": (4, 5), "framing_error": (4, 6)}
    else:
        aliases = {"sck": (2, 0), "mosi": (2, 1), "cs_n": (2, 2), "miso": (4, 3), "drive": (5, 3)}
        if name == "spi":
            aliases.update(done=(4, 4), stall=(4, 5))
        else:
            aliases.update(serial=(2, 7), ready=(4, 4), done=(4, 5), error=(4, 6))
    for key in aliases:
        header.append(f"$var wire 1 s_{key} {key} $end")
    header.extend(["$upscope $end", "$enddefinitions $end", f"$comment Original edge {trial.clip} $end"])
    with path.open("x", encoding="ascii", newline="\n") as f:
        print(*header, sep="\n", file=f)
        for i, r in enumerate(struct.iter_unpack("6B", rows)):
            print(f"#{20*i}\n0!\nb{r[0]:02b} A\nb{r[1]:08b} B\nb{r[2]:08b} C", file=f)
            for key, (index, bit) in aliases.items():
                if index < 3:
                    print(f"{r[index] >> bit & 1}s_{key}", file=f)
            print(f"#{20*i+10}\n1!\nb{r[3]:08b} D\nb{r[4]:08b} E\nb{r[5]:08b} F", file=f)
            for key, (index, bit) in aliases.items():
                if index >= 3:
                    print(f"{r[index] >> bit & 1}s_{key}", file=f)
        print(f"#{20*trial.length}\n0!", file=f)


def replay(read, name, vcd=None):
    trial = TRIALS[name]
    raw, cost = validated(read, trial)
    simulate(raw, trial.first)
    observed = measure(name, raw, cost["load_edges"])
    if vcd is not None:
        waveform(vcd, name, raw, trial)
    return dict(case=name, evidence=trial.receipt, words=cost["words"], edges=len(raw)//6, **observed)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--case", choices=tuple(TRIALS), help="default runs all six cases")
    cli.add_argument("--vcd", type=Path, help="save a short waveform for a single --case")
    args = cli.parse_args(argv)
    if args.vcd and not args.case:
        cli.error("--vcd requires --case")
    with ZipFile(sys.argv[0]) as bundle:
        cases = [args.case] if args.case else TRIALS
        for name in cases:
            print(json.dumps(replay(bundle.read, name, args.vcd)), flush=True)
    print("PASS_PUBLIC_MODEL", len(cases), "cases")


if __name__ == "__main__":
    main()
