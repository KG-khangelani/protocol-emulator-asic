# SPDX-License-Identifier: Apache-2.0
"""Check the Yosys replay of a BTOR witness against the public stimulus."""
from __future__ import annotations

from experiments.protocol_pack.run import require

from .reach import MUTANTS, schedule

PUBLIC = ("tick", "rst_n", "ena", "ui_in", "uio_in", "uio_oe", "uio_out", "uo_out",
          "item", "matched", "observed", "expected")
INTERNAL = ("pc", "state", "instruction", "instruction_valid", "initialized_count",
            "program_length", "program_bank", "program_ready", "load_error")


def frames(path):
    """Yield one pre-edge sample per step from the locked Yosys sim VCD format."""
    scope = []
    keys = {}
    values = {}
    now = None
    with path.open(encoding="ascii") as stream:
        for line in stream:
            if line.startswith("$scope "):
                scope.append(line.split()[2])
            elif line.startswith("$upscope "):
                scope.pop()
            elif line.startswith("$var "):
                _, _, _, symbol, name, *_ = line.split()
                if ((scope == ["public_reach"] and name in PUBLIC) or
                        (scope == ["public_reach", "dut"] and name in INTERNAL)):
                    require(symbol not in keys and name not in keys.values(), "duplicate VCD signal")
                    keys[symbol] = name
            elif line.startswith("#"):
                stamp = int(line[1:])
                if now is not None and now % 10 == 0:
                    require(values.keys() == set(PUBLIC + INTERNAL), "missing VCD signals")
                    yield dict(values)
                require(stamp == (0 if now is None else now + 5), "VCD sample spacing")
                now = stamp
            elif line.startswith("b"):
                bits, ident = line[1:].split()
                if ident in keys:
                    values[keys[ident]] = int(bits, 2) if set(bits) <= set("01") else None
    # Yosys emits a final timestamp with no values.
    require(now is not None and now % 10 == 0, "truncated VCD")


def execution(mutant):
    # Ordered fields are PC, state, raw instruction, valid. The branch tests
    # both the zero shadow and the high bit of the requested SRAM address.
    tail = [254, 0, 0x006A0000, 1]
    if mutant == "prefetch":
        tail = [254, 0, 0, 0]
    return {
        "entry": [0, 0, 0xC5FE0000, 1],
        "branch": tail,
        "resume": tail,
        "fallthrough": [254, 3, 0, 0] if mutant == "prefetch" else [255, 0, 0, 0],
        "fault": [255, 3, 0, 0],
        "guard-pc": [255, 3, 0, 0],
    }


def probe(mutant="", rows=None):
    """Reconstruct expected checks offline or compare every cycle to replay."""
    seq = schedule(mutant)
    if rows is not None:
        rows = tuple(rows)
        require(len(rows) == len(seq), "wrong VCD depth")
    pc_trace = execution(mutant)
    checks, executed = [], []
    for tick, sample in enumerate(seq):
        bad = bool(mutant) and tick == len(seq) - 1
        actual = MUTANTS[mutant][4] if bad else sample.want
        if sample.check:
            checks.append([tick, sample.check, sample.want, actual])
            if sample.check in pc_trace:
                executed.append([tick, *pc_trace[sample.check]])
        if rows is None:
            continue
        row = rows[tick]
        require([row[k] for k in ("tick", "rst_n", "ena", "ui_in", "uio_in", "item", "expected")] ==
                [tick, sample.rst, sample.ena, sample.ui, sample.data, sample.pack(), sample.want],
                f"stimulus mismatch at {tick}")
        require(row["matched"] == int(not bad), f"unexpected match flag at {tick}")
        if sample.ui & 128:
            require(row["uio_oe"] == (0 if sample.ui & 64 else 255), f"ownership at {tick}")
        if sample.check:
            pin = "uio_out" if sample.ui & 128 else "uo_out"
            require(row[pin] == row["observed"] == actual, f"response at {tick}")
        if sample.check in pc_trace:
            require([row[k] for k in INTERNAL[:4]] == pc_trace[sample.check], f"engine at {tick}")
            require([row[k] for k in INTERNAL[4:]] == [255, 255, 0, 1, 0], f"commit at {tick}")
    return {"checks": checks, "execution": executed}
