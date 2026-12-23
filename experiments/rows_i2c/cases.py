# SPDX-License-Identifier: Apache-2.0
"""The frozen G2 matrix, G43 receive challenge and B1-specific controls."""
from __future__ import annotations

from functools import cache

from experiments.resident_io.traces import check
from experiments.seven_i2c.cases import Case, FIELDS, cases as previous
from experiments.timed_rows import assembler
from tools.i2c_oracle import Transaction
from . import firmware

SEAM = (199667, 199671, 199672)


def cases(smoke=False):
    yield from previous(smoke)
    for kind, releases in zip(firmware.KINDS, (19, 19, 38), strict=True):
        t = Transaction(kind=kind)
        for delay in SEAM:
            for n in ((1, releases) if smoke else range(1, releases+1)):
                yield Case(f"{kind}-seam-{n}-{delay}", t, stretches={n: delay})
        yield Case(f"{kind}-short-0", t)
        for phase in (1, 2, 3):
            yield Case(f"{kind}-hidden-{phase}", t, stretches={1: phase})
            yield Case(f"{kind}-short-{phase}", t, stretches={1: phase}, errors=("clock_frequency",))
    yield Case("no-commit", Transaction(), errors=("received_byte",))
    yield Case("wrong-repeat", Transaction(), errors=(
        "clock_release_count", "sda_ownership", "segment_length", "wire_bit"))
    yield Case("mark-only", Transaction(timeout_release=4), stretches={4: None}, errors=("marker_direction",))


def key(case):
    name = case.name.removeprefix("negative-")
    mutation = "short-cycle" if "-short-" in name else name if name in firmware.MUTATIONS else ""
    # Match the fast and slow post-fall challenges used by the E0115 controls.
    return case.intent.kind, mutation, 1+case.sample_delay if case.sample_delay else -1


def payloads(case):
    t = case.intent
    tx = firmware.payloads(t.kind, t.address, t.tx)
    if case.name == "negative-wrong-address":
        tx["TX0"] ^= 2
    return tx


@cache
def _steps(kind, mutation, offset, warm):
    # The only warm patch is a longer image replacing the short read.
    # Write every lane because a previously loaded row can be nonzero.
    plan = assembler.load_plan(firmware.image(kind, mutation, offset), compact=not warm)
    steps = plan["steps"]
    if warm:
        check(steps[0]["action"] == "reset" and steps[1]["action"] == "identify", "loader changed")
        steps = steps[1:]
        steps[0]["expected"]["uio_oe"] = 28  # halted old OK before the first loader write
    return steps


def loader(case):
    tx = payloads(case)
    for s in _steps(*key(case), case.warm):
        action = s["action"]
        if action.startswith("write_TX"):
            yield dict(s, uio_in=tx[action[-3:]])
        elif action.startswith("read_TX"):
            yield dict(s, expected=dict(s["expected"], uio_out=tx[action[-3:]]))
        else:
            yield s


def pack(case, rows):
    tx = payloads(case)
    h = firmware.image(*key(case))["binary_sha256"]
    return [case.name, h, tx["TX0"], tx["TX1"], [[r[f] for f in FIELDS] for r in rows]]
