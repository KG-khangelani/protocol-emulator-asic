# SPDX-License-Identifier: Apache-2.0
"""Enumerate every possible low half-word, input polarity and branch outcome on both engines."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import struct

from experiments.protocol_pack.run import digest, run_cmd
from experiments.resident_io.traces import check
from . import assembler, model, rtl

BENCH = rtl.HERE / "all_codes.sv"
TIMERS = rtl.HERE / "durations.sv"
ROW = struct.Struct(">BI6BH3B")


def vectors(out=None):
    data, tally = bytearray(), Counter()
    state = model.State()

    def edge(word, pins=0, reset=False):
        nonlocal state
        tx = (0x96, 0x69)
        state, value = model.transition(state, word, pins, tx, reset=reset)
        flags = (6 if reset else 14) | int(value is not None)
        data.extend(ROW.pack(flags, word, pins, *tx, value or 0, *state))
        return state.mode, state.pc, value

    valid = 0
    for low in range(65536):
        word = 0x59a70000 | low
        a, b = low >> 13, low >> 7 & 7
        pins = [0, 255]
        if low >> 11 & 3 == 2 and a != b:
            pins.extend((1 << a, 1 << b))
        legal = assembler.valid(low)
        valid += int(legal)
        repeat = low >> 8 & 31 == 28
        for i, levels in enumerate(pins):
            edge(0, reset=True)
            initial = ((low & 255) ^ (i & 1)) if repeat else 0xb3
            edge(0x08081d00 | initial)  # LITERAL
            edge(0x0d771f26)  # PORT. Set nonzero value and enables.
            mode, pc, write = edge(word, levels)
            check(legal == (mode != 3), ("encoding disagreement", low))
            if mode == 0:
                if low & 0xff00 == 0x1f00:
                    check(pc == 0x59 and state.oe == 0xa7, "wrong port next row")
                check(pc in (0x59, 0xa7), "implicit successor")
                tally["yes" if pc == 0x59 else "no"] += 1
            else:
                tally[("run", "wait", "halt", "fault")[mode]] += 1
            if write is not None:
                tally["commits"] += 1
    check(valid == 50632 and ROW.size == 16, "encoding coverage")
    if out:
        with (out / "fields.hex").open("wb") as stream:
            for i in range(0, len(data), 16):
                stream.write(data[i:i+16].hex().encode("ascii")+b"\n")
    return dict(low_words=65536, valid=valid, reserved=65536-valid, edges=len(data)//16,
                trials=len(data)//64, final=dict(tally), raw_sha256=sha256(data).hexdigest())


def simulate(out, row):
    """Require a full matching run from the exact generated engine."""
    engine = out / "m1_engine.v"
    check(digest(engine) == rtl.identities()[engine.name], "changed field test RTL")
    vectors_path = out / "fields.hex"

    def verify():
        stages = vectors_path.read_bytes()
        check(len(stages) == 33*row["edges"] and
              sha256(bytes.fromhex(stages.decode("ascii"))).hexdigest() == row["raw_sha256"], "vectors changed")

    verify()
    for name, compiler in (("icarus", ["iverilog", "-g2012", "-s", "all_codes"]),
                           ("verilator", ["verilator", "--binary", "--timing", "-j", "2", "--top-module",
                                          "all_codes", "--Mdir", str(out / "codes-obj"), "-Wno-TIMESCALEMOD"])):
        exe = out / (name+"-codes")
        run_cmd(compiler+["-o", str(exe), str(engine), str(BENCH)], out, "build-"+exe.name, 480)
        call = (["vvp"] if name == "icarus" else []) + [str(exe), "+vectors="+str(vectors_path),
                                                       "+expected="+str(row["edges"])]
        run_cmd(call, out, exe.name, 600)
        lines = (out / (exe.name+".log")).read_text(encoding="ascii").splitlines()
        check([s for s in lines if s.startswith("B1 CODES")] == [f"B1 CODES edges={row['edges']}"], "field tests")
        verify()
        print(name, row["edges"], "B1 field test edges", flush=True)
    check(digest(engine) == rtl.identities()[engine.name], "changed field test RTL")
    return {name: row["edges"] for name in ("icarus", "verilator")}


def timers(out=None):
    time = [n*scale for n in range(1, 513) for scale in (1, 128)]
    short = [n*scale for n in range(1, 17) for scale in (1, 8)]
    check(all(assembler.duration(c) in range(1024) for c in time) and
          all(assembler.duration(c, True) in range(32) for c in short), "timer encoding")
    samples = 4*sum(time)+6*sum(short)
    trials = 4*len(time)+6*len(short)
    if out:
        exe = out / "durations"
        engine = out / "m1_engine.v"
        check(digest(engine) == rtl.identities()[engine.name], "unexpected timer engine")
        run_cmd(["verilator", "--binary", "--timing", "-j", "2", "--top-module", "durations",
                 "--Mdir", str(out / "timer-obj"), "-Wno-TIMESCALEMOD", "-Wno-WIDTHEXPAND",
                 "-o", str(exe), str(engine), str(TIMERS)], out, "build-times", 360)
        run_cmd([str(exe)], out, "times", 600)
        lines = (out / "times.log").read_text(encoding="ascii").splitlines()
        check([s for s in lines if s.startswith("B1 TIMES")] ==
              [f"B1 TIMES trials={trials} edges={samples}"], "timer coverage")
    return dict(long_codes=len(time), long_lengths=len(set(time)), watch_codes=len(short),
                watch_lengths=len(set(short)), trials=trials, active_edges=samples)
