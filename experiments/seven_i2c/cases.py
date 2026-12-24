# SPDX-License-Identifier: Apache-2.0
"""The public G2 matrix and the exact E0072 receive substitution."""
from __future__ import annotations

import ast
from dataclasses import dataclass
from functools import cache
import gzip
from hashlib import sha256
import json
from pathlib import Path

from experiments.resident_io.traces import check
from tools.assembler import assemble
from tools.i2c_oracle import Transaction

ROOT = Path(__file__).resolve().parents[2]
LEGACY = ROOT / "test/test_pareto_min7_public.py"
BASE = ROOT / "evidence/E0049-review-council/powered-netlist/i2c-matrix"
ARCHIVE = BASE / "cases.jsonl.gz"
TEMPLATES = {k: ROOT / f"programs/od128-sram-v1/i2c_{k}.asm"
             for k in ("write", "read", "write_read")}
CLASSES = {"WAIT_PIN", "SET", "WAIT", "LOOP", "DRIVE", "SAMPLE", "HALT"}


@cache
def images():
    # Read the two literals directly from the E0072 assignment without
    # importing its cocotb test into a host-only audit.
    tree = ast.parse(LEGACY.read_text(encoding="utf-8"))
    node, = (s.value for s in tree.body if isinstance(s, ast.Assign) and
             any(isinstance(t, ast.Name) and t.id == "I2C_WR_7OP" for t in s.targets))
    check(node.func.attr == "replace" and "i2c_write_read.asm" in ast.unparse(node.func),
          "changed E0072 assignment")
    old, new = map(ast.literal_eval, node.args)
    result = {}
    for k, path in TEMPLATES.items():
        src = path.read_text(encoding="utf-8")
        check(src.count(old) == int(k != "write"), "wrong substitution count")
        obj = assemble(src.replace(old, new))
        check(not obj["warnings"] and {i["opcode"] for i in obj["instructions"]} == CLASSES,
              "unexpected instruction forms")
        check(len(obj["words"]) == (97 if k == "write_read" else 54), "changed image length")
        result[k] = obj
    return result


@dataclass(frozen=True)
class Case:
    name: str
    intent: Transaction
    response: int = 4
    stretches: dict | None = None
    errors: tuple[str, ...] = ()
    sample_delay: int = 0
    warm: bool = False

    def load(self):
        """Lift each original control to the replacement instruction pair."""
        t = self.intent
        tx0 = 2*t.address + int(t.kind == "read")
        if self.name == "negative-wrong-address":
            tx0 ^= 2
        program = []
        for i in images()[t.kind]["instructions"]:
            word = int(i["word"], 16)
            op, fields = i["opcode"], i["operands"]
            if op == "DRIVE" and i["pc"] == 6 and self.name == "negative-active-high":
                word &= ~1
            if op in ("DRIVE", "SAMPLE") and fields["tx"] == 0:
                if self.name == "negative-wrong-order":
                    word &= ~(1 << 28)
                if op == "SAMPLE":
                    word |= self.sample_delay << 3
            if op == "SET" and fields["value"] == 12 and self.name == "negative-cleanup-holds-sda":
                word |= 2 << 8
            if op == "WAIT_PIN" and fields["pin"] == 0:
                if self.name == "negative-late-input-accepted":
                    word += 1
                if self.name == "early-timeout":
                    word -= 1
            program.append(word)
        return program, {1: tx0, 4: t.tx}


@cache
def historical():
    """The pinned G4 records supply inputs, never predicted bus events."""
    blob = gzip.decompress(ARCHIVE.read_bytes())
    check(sha256(blob).hexdigest() == json.loads((BASE/"result.json").read_bytes())["retained_records_sha256"],
          "G2 matrix drift")
    rows = list(map(json.loads, blob.splitlines()))
    check(len(rows) == len({r["name"] for r in rows}) == 1160, "incomplete matrix")
    return rows


def matrix():
    for r in historical():
        case = Transaction(**{k: r[k] for k in Transaction.__dataclass_fields__})
        check(r["outcome"] == case.outcome and r["accepted"] == r["expected_acceptance"] ==
              (not r["errors"]), "unexpected historical verdict")
        yield Case(r["name"], case, r["response"],
                   {int(k): v for k, v in r["stretches"].items()}, tuple(r["errors"]))


def extra():
    # Both TX0 polarities occur in each alternating address. A zero
    # advances the SCL fall to DRIVE. A one leaves it to the later SET.
    for kind in ("read", "write_read"):
        t = Transaction(kind=kind, address=0x55, rx=0xaa)
        for phase in (1, 2, 3, 4, 690, 691):
            yield Case(f"{kind}-edge-{phase}", t, phase,
                       errors=("data_valid_delay",) if phase == 691 else ())
        for delay, phase in ((1, 1), (2, 1), (2, 3), (2, 4)):
            errors = ("received_byte",) if delay == 2 and phase < 4 else ()
            yield Case(f"{kind}-delay-{delay}-{phase}", t, phase,
                       errors=errors, sample_delay=delay)
    yield Case("old", Transaction(kind="read", rx=0x5a))
    yield Case("warm", Transaction(rx=0xa5), warm=True)
    yield Case("early-timeout", Transaction(), stretches={4: 199991}, errors=(
        "bus_free_before_halt", "clock_release_count", "early_outcome", "outcome_marker",
        "received_byte", "segment_length", "stop_setup", "terminal_outcome_or_release"))


def cases(smoke=False):
    for case in matrix():
        if (not smoke or case.name.endswith(("-96", "-4")) or case.errors
                or case.intent.nack):
            yield case
    yield from extra()


def removed():
    """Both are valid v1 transfers. The smaller decoder must fault at PC zero."""
    return {name: [int(w, 16) for w in assemble(f".target od128-sram-v1\n{op}\nHALT\n")["words"]]
            for name, op in (("step", "SHIFT_STEP tx=0 rx=1 order=msb"),
                             ("burst", "SHIFT_BURST tx=0 rx=1 order=msb period=8"))}


FIELDS = ("t", "out", "oe", "state", "pc", "rx", "rx_valid", "target_out", "target_oe", "bus")


def pack(case, events):
    program, data = case.load()
    digest = sha256(b"".join(w.to_bytes(4, "little") for w in program)).hexdigest()
    return [case.name, digest, data[1], data[4], [[r[f] for f in FIELDS] for r in events]]
