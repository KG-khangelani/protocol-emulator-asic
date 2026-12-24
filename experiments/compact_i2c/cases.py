# SPDX-License-Identifier: Apache-2.0
"""The fixed 128-row image, original combined intents and targeted controls."""
from __future__ import annotations

from functools import cache
from pathlib import Path

from experiments.resident_io.traces import check
from experiments.rows_i2c import cases as prior, reference
from experiments.seven_i2c.cases import Case, FIELDS
from experiments.timed_choice.assembler import bind
from experiments.timed_rows import assembler
from tools.i2c_oracle import Transaction

PROGRAM = Path(__file__).with_name("combined.asm")
HASH = "a306ce7e604d027b7e41bfcafa06515d18dcd62836f080eb33810e9b4d457786"
MUTATIONS = {
    "active-high": ("bit=7 slot=0 od=1", "bit=7 slot=0 od=0"),
    "wrong-order": ("take5: TAKE rx=1 bit=5", "take5: TAKE rx=1 bit=4"),
    "late-input-accepted": ("clocks=80 no=timeout", "clocks=81 no=timeout"),
    "early-timeout": ("clocks=80 no=timeout", "clocks=79 no=timeout"),
    "cleanup-holds-sda": ("PORT oe=28 value=12", "PORT oe=30 value=12"),
    "mark-only": ("PORT oe=28 value=12", "MARK mask=12"),
    "no-commit": ("bit=0 commit=1", "bit=0 commit=0"),
    "short-cycle": ("high: AT clocks=238", "high: AT clocks=237"),
    "wrong-seed": ("first_d: LITERAL value=230", "first_d: LITERAL value=231"),
    "lost-prefix": ("rx6hi: LITERAL value=128", "rx6hi: LITERAL value=0"),
    "no-echo": ("low pin=0 yes=fall3", "low"),
    "wrong-pin": ("prepare: PIN out=1 mode=low pin=0", "prepare: PIN out=1 mode=low pin=1"),
}


@cache
def image(mutation=""):
    text = PROGRAM.read_text(encoding="ascii")
    if mutation:
        old, new = MUTATIONS[mutation]
        check(text.count(old) == 1, "changed control site")
        text = text.replace(old, new)
        if mutation == "wrong-order":
            text = text.replace("take4: TAKE rx=1 bit=4", "take4: TAKE rx=1 bit=5")
    result = assembler.assemble(text)
    check(len(result["words"]) == 128 and not result["warnings"], "bad compact image")
    check((result["binary_sha256"] == HASH) == (not mutation), "unexpected image identity")
    return result


def key(case):
    name = case.name.removeprefix("negative-")
    return ("short-cycle" if "-short-" in name else name if name in MUTATIONS else "",)


def old(name):
    return Case(name, Transaction(address=0x55, tx=0x3c, rx=0x5a))


def cases(smoke=False):
    for case in prior.cases(smoke):
        if case.intent.kind != "write_read" or case.sample_delay or case.name == "wrong-repeat":
            continue
        if case.warm:
            yield old("before")
        yield case
    for taken in range(9):
        yield old(f"before-{taken}")
        n = 29+taken
        yield Case(f"partial-{taken}", Transaction(rx=0xa5, timeout_release=n),
                   stretches={n: None}, warm=True)
    yield old("before-reject")
    yield Case("warm-reject", Transaction(nack="data"), warm=True)
    yield Case("all-final", Transaction(address=0x77, tx=0xff, rx=0x81), response=690,
               stretches={n: 199991 for n in range(1, 39)})
    yield Case("lost-prefix", Transaction(rx=0xaa), errors=("received_byte",))
    yield Case("no-echo", Transaction(), errors=("clock_frequency",))
    yield Case("wrong-pin", Transaction(), errors=("outcome_marker", "terminal_outcome_or_release"))
    yield Case("wrong-seed", Transaction(), errors=(
        "clock_release_count", "received_byte", "sda_ownership", "segment_length", "wire_bit"))


@cache
def steps(mutation, warm):
    plan = assembler.load_plan(image(mutation), compact=not warm)["steps"]
    if warm:
        check(plan[0]["action"] == "reset" and plan[1]["action"] == "identify", "changed loader")
        plan = plan[1:]
        plan[0]["expected"]["uio_oe"] = 28
    return plan


loader = bind(prior.loader, key=key, _steps=steps)
simulate = bind(reference.simulate, key=key, image=image)


def pack(case, rows):
    tx = prior.payloads(case)
    return [case.name, image(*key(case))["binary_sha256"], tx["TX0"], tx["TX1"],
            [[r[f] for f in FIELDS] for r in rows]]
