# SPDX-License-Identifier: Apache-2.0
"""Matched black-box clock sweep against the original 88-word E0072 extension."""
from __future__ import annotations

from collections import Counter
import hashlib
from itertools import accumulate
import json
import os
from pathlib import Path
import subprocess
import sys

from experiments.protocol_pack.run import ROOT, run_cmd
from tools.assembler import SCHEMA, TARGET, load_plan
from .spi import frame, NORMAL
from .traces import Pins, check

TX, RX = 0xa5, 0x69
UNEVEN = (12, 50, 13, 25) * 4


def council_image(out: Path):
    # Import the historical cocotb generator in its own test environment.
    # These reserved words are never emitted as production firmware.
    code = ("import json, test_pareto_spi_ext_public as p; "
            "print(json.dumps(p.build_dynamic_spi_target()))")
    raw = subprocess.check_output([sys.executable, "-B", "-c", code], cwd=ROOT / "test",
                                  env=dict(os.environ, PARETO_FUNC_OUT=str(out)))
    words = json.loads(raw)
    digest = hashlib.sha256(b"".join(w.to_bytes(4, "little") for w in words)).hexdigest()
    check(digest == "7557fa5c31f003a72d243e5bc3dcde7d3fd44e3af50f6ad651a368b4b1eebfe4",
          "the E0072 comparison changed")
    return dict(schema=SCHEMA, target=TARGET, interface_id=0x22, idle_inputs=4,
                words=[f"{w:08x}" for w in words], binary_sha256=digest,
                payloads={"TX0": TX, "TX1": 0})


def requests():
    for width in range(7, 69):
        widths = (width,) * 16
        yield f"fixed-{width}", widths, frame(RX, widths)
    yield "uneven", UNEVEN, frame(RX, UNEVEN)
    # Same full-duplex response and phase convention on both chips.
    base = frame(RX)
    for half in range(16):
        start = half * 16
        yield f"stall-{half}", NORMAL, base[:start] + [base[start]] * 120
        for offset in range(5 if not half else 1, 17):
            cut = start + offset
            pins = base[:cut] + [base[cut-1] | 4]*4 + [4]*4 + frame(RX ^ 255)
            yield f"abort-{cut}", NORMAL, pins


def judge(rows, widths, request, data, valid):
    """Common requester aperture. No assumptions about target PC or latency."""
    end = sum(widths)
    if rows[-1].value == 32 and rows[-1].oe == 48 and rows[-1].halted:
        return "stall"
    if (not rows[-1].halted or rows[-1].value != 16 or rows[-1].oe != 48
            or any(r.halted or r.value & 48 for r in rows[:end+16])):
        return "bad_completion"
    if (data, valid) != (request, 1):
        return "wrong_rx"
    for bit, rise in enumerate(list(accumulate(widths))[::2]):
        expected = (TX >> (7-bit) & 1) << 3
        if any(r.oe != 56 or r.value != expected for r in rows[rise-3:rise+3]):
            return "miso_aperture"
    if any(r.oe & 8 for r in rows[end+7:]):
        return "late_release"
    return "delivered"


def score(observed, windows):
    fixed, aborts, stalls = {}, [], []
    outcomes = {}
    for name, (lo, hi, widths) in windows.items():
        rows = observed[lo:hi]
        data, valid = observed[hi].status, observed[hi+1].status
        check(all((r.status & 32 and r.status >> 6 != 3 and r.oe in (48, 56)
                   and not r.value & ~56) for r in rows), ("unexpected pin ownership", name))
        if name.startswith("stall-"):
            start = 16 * int(name.split("-")[1])
            stop = next((i for i, r in enumerate(rows) if r.halted), len(rows))
            ok = (start < stop < start+99 and
                  all((r.oe, r.value, r.halted) == (48, 32, True) for r in rows[stop:]))
            outcomes[name] = "stall" if ok else "bad_watchdog"
            if ok:
                stalls.append(stop+1-start)
        elif name.startswith("abort-"):
            cut = int(name.split("-")[1])
            quiet = rows[cut:cut+8]
            off = next((i for i, r in enumerate(quiet) if r.oe == 48), 8)
            fresh = judge(rows[cut+8:], widths, RX ^ 255, data, valid)
            if (rows[cut-1].oe != 56 or off >= 6 or any(r.oe & 8 for r in quiet[off:])
                    or any(r.halted or r.value & 48 for r in quiet)):
                outcomes[name] = "bad_abort"
            else:
                outcomes[name] = fresh
                if fresh == "delivered":
                    aborts.append(off+1)
        else:
            outcomes[name] = judge(rows, widths, RX, data, valid)
            if name.startswith("fixed-"):
                fixed[int(name.split("-")[1])] = outcomes[name]

    delivered = [n for n, state in fixed.items() if state == "delivered"]
    return dict(fixed_ticks_delivered=delivered, fixed_outcomes=dict(Counter(fixed.values())),
                uneven=outcomes["uneven"], aborts_passed=len(aborts),
                worst_abort_ticks=max(aborts, default=None), stalls_passed=len(stalls),
                worst_stall_ticks=max(stalls, default=None)), outcomes


def comparison(out: Path, image: dict, *, council: bool, routed: bool) -> dict:
    variant = "council" if council else "min7"
    plan = load_plan(image, payloads={"TX0": TX})["steps"]
    vectors = bytearray()
    windows = {}

    def put(pins, ui=0, rst_n=1, ena=1):
        vectors.extend((2*rst_n + ena, ui, pins, 0, 0, 0))

    for step in plan:
        put(step["uio_in"], step["ui_in"], step["rst_n"], step["ena"])
    for name, widths, stimulus in requests():
        put(TX, 0xe1)
        put(4, ena=0)
        put(4, ena=0)
        for _ in range(5):
            put(4)
        lo = len(vectors)//6
        for pins in stimulus:
            put(pins)
        windows[name] = (lo, len(vectors)//6, widths)
        put(stimulus[-1], 0x62)
        put(stimulus[-1], 0x63)
    vector_path = out / f"compare-{variant}.hex"
    vector_path.write_bytes(b"".join(vectors[i:i+6].hex().encode()+b"\n"
                                     for i in range(0, len(vectors), 6)))
    baseline = None
    backends = [variant] + ([variant + "_gates"] if routed else [])
    for backend in backends:
        path = out / f"{backend}-observation.hex"
        run_cmd(["vvp", str(out / backend), f"+vectors={vector_path}", f"+record={path}"],
                out, "record-"+backend, 1200)
        raw = bytes.fromhex(path.read_text(encoding="ascii"))
        check(len(raw)*2 == len(vectors), f"incomplete {backend} comparison")
        check(baseline is None or raw == baseline, f"{backend} differs from RTL")
        baseline = raw
    observed = [Pins(*raw[i:i+3]) for i in range(0, len(raw), 3)]
    for row, step in zip(observed, plan):
        actual = dict(zip(("uo_out", "uio_out", "uio_oe"), row))
        check(all(actual[k] == v for k, v in step["expected"].items()), "readback mismatch")
    summary, outcomes = score(observed, windows)
    check(len(windows) == 331 and summary["aborts_passed"] == 252 and summary["stalls_passed"] == 16,
          (variant, "incomplete recovery", summary))
    check(summary["fixed_ticks_delivered"] == (list(range(7, 67)) if council else [15, 16])
          and set(summary["fixed_outcomes"]) == {"delivered", "stall"}
          and summary["uneven"] == ("delivered" if council else "stall"),
          (variant, "clock envelope changed", summary))
    (out / f"compare-{variant}.json").write_text(json.dumps(outcomes, indent=2)+"\n", encoding="ascii")
    return dict(summary, cases=len(windows), edges=len(observed), backends=backends,
                binary_sha256=image["binary_sha256"], observations_sha256=hashlib.sha256(raw).hexdigest())
