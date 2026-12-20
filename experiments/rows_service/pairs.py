# SPDX-License-Identifier: Apache-2.0
"""Replay one distinct schedule per byte pair through the complete B1 public interface."""
from __future__ import annotations

from experiments.dense_store import hdl
from experiments.protocol_pack.run import digest, prepare_models, run_cmd
from experiments.resident_io.traces import check
from experiments.timed_rows import model, rtl
from tools.production_sram import verify
from .verification import HERE

BENCH = HERE / "pairs.sv"


def run(program, out=None):
    data = rtl.sources()
    tr = model.Trace()
    tr.load("pairs", program.image)
    row = tr.summary()
    schedules = {(v*25773+12987) % 65536 for v in range(65536)}
    check(len(schedules) == 65536, "width permutation")
    total = sum(5 + 240 + v.bit_count() + 26 for v in schedules)
    if out:
        path = out / "pairs"
        path.mkdir()
        load = path / "load.hex"
        tr.save(load)
        hdl.inspect(load, row)
        lock = verify()
        for name, raw in data.items():
            (path / name).write_bytes(raw)
        lib = prepare_models(path, lock)
        exe = path / "sweep"
        command = ["verilator", "--binary", "--timing", "-j", "2", "--top-module", "pairs",
                   "--Mdir", str(path / "obj"), "-o", str(exe), "-Wno-TIMESCALEMOD", "-Wno-WIDTHEXPAND",
                   "-Wno-WIDTHTRUNC", "-DFUNCTIONAL", "-DSYNTHESIS", f"-I{path}",
                   *(str(lib / n) for n in sorted(lock["model_sha256"])), *(str(path / n) for n in sorted(data)),
                   str(BENCH)]
        run_cmd(command, path, "build", 480)
        run_cmd([str(exe), f"+load={load}", "+count="+str(row["edges"])], path, "pairs", 1200)
        lines = (path / "pairs.log").read_text(encoding="ascii").splitlines()
        check([s for s in lines if s.startswith("B1 PAIRS")] == [f"B1 PAIRS 65536 clocks={total}"], "lost pair")
        hdl.inspect(load, row)
        check(lock == verify() and all(digest(path / n) == h for n, h in rtl.identities().items()), "drift")
    return dict(backend="verilator", load=row, pairs=65536, widths=len(schedules), waveform_edges=total,
                host_and_flush_edges=5*65536, first_valid_mosi=29)
