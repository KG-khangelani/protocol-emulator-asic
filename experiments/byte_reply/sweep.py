# SPDX-License-Identifier: Apache-2.0
"""Predict and independently observe every isolated one-tick error in the eight data cells."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from pathlib import Path

from experiments.dense_store import rtl
from experiments.dense_store.model import Trace
from experiments.protocol_pack.run import prepare_models, run_cmd
from experiments.resident_io.traces import check
from tools.production_sram import verify
from . import paths

BENCH = Path(__file__).with_name("sweep.sv")


def predict(program):
    """Binary rows hold input, flipped offset, READY offset big-endian and actual SPI byte."""
    check(program.period == 16, "only P16 in the full error sweep")
    rom = paths.words(program)
    ready = paths.handlers(rom, 16)["ready"]
    answer = (program.image["payloads"]["TX1"], program.image["payloads"]["TX0"])
    seen = bytearray()
    for v, bit in enumerate(program.table):
        for j in range(128):
            (arm, t), _ = paths.walk(rom, v, 16, ready, bit, flip=16+j)
            check(arm in ready and 154 <= t <= 274, ("missing offer", v, j, arm, t))
            seen.extend((v, j, (t+2)//256, (t+2)%256, answer[ready.index(arm)]))
    return bytes(seen)


def analyze(program, raw):
    check(len(raw) == 5*32768, "wrong glitch count")
    off, center, by_phase, worst = Counter(), Counter(), [Counter() for _ in range(16)], 0
    tx = (program.image["payloads"]["TX1"], program.image["payloads"]["TX0"])
    for k in range(32768):
        v, j, hi, lo, observed = raw[5*k:5*k+5]
        age = 256*hi+lo
        check((v, j) == divmod(k, 128) and 156 <= age <= 276 and observed in tx, "malformed reply")
        wrong = observed != tx[program.table[v]]
        name = ("late" if age > 156 else "on_time")+("_changed" if wrong else "_same")
        (center if j%16 == 8 else off)[name] += 1
        by_phase[j%16][name] += 1
        worst = max(worst, age-156)
    check(sum(off.values()) == 30720 and sum(center.values()) == 2048, "lost errors")
    return dict(rows=32768, sha256=sha256(raw).hexdigest(), off_center=dict(off), center=dict(center),
                by_phase=list(map(dict, by_phase)), maximum_ready_delay=worst)


def run(out, kind, program, *, predicted=None):
    tr = Trace(kind)
    tr.load("sweep", program.image)
    row = tr.save(out / "load.hex")
    lock = verify()
    data = rtl.sources(kind)
    for name, code in data.items():
        (out / name).write_bytes(code)
    memory = prepare_models(out, lock)
    exe = out / "sweep"
    libs = [str(memory / n) for n in sorted(lock["model_sha256"])]
    command = ["verilator", "--binary", "--timing", "-j", "2", "--top-module", "byte_sweep",
               "--Mdir", str(out / "obj"), "-o", str(exe), "-Wno-TIMESCALEMOD",
               "-Wno-WIDTHEXPAND", "-Wno-WIDTHTRUNC", "-DFUNCTIONAL", "-DSYNTHESIS",
               f"-I{out}", *libs, *(str(out / n) for n in sorted(data)), str(BENCH)]
    run_cmd(command, out, "build-sweep", 480)
    trace = out / "results.hex"
    run_cmd([str(exe), "+load="+str(out / "load.hex"), "+count="+str(row["edges"]),
             "+observations="+str(trace)], out, "sweep", 1800)
    raw = bytes.fromhex(trace.read_text(encoding="ascii"))
    expected = predict(program) if predicted is None else predicted
    check(raw == expected and "PASS_BYTE_SWEEP 32768" in (out / "sweep.log").read_text(encoding="ascii"),
          "error sweep mismatch")
    check(all((out / n).read_bytes() == data[n] for n in data) and lock == verify(), "changed sweep")
    result = dict(load=row, measurements=analyze(program, raw))
    (out / "results.bin").write_bytes(raw)
    return result
