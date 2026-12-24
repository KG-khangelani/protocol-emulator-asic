# SPDX-License-Identifier: Apache-2.0
"""A subtractive engine copy under build/ and the finite operation census."""
from __future__ import annotations

from collections import Counter
import hashlib
from itertools import combinations
import json
from pathlib import Path

from experiments.isa_pareto.run_pareto import make_variant_engine, replace_once
from experiments.protocol_pack.run import ROOT
from experiments.resident_io.traces import check
from tools.production_sram import verify
from .programs import ALLOWED

HERE = Path(__file__).resolve().parent
ISA = ROOT / "docs/specs/od128-isa-reference-v1.json"
GROUPS = {
    "NO_HALT": {"HALT"},
    "NO_WAIT_PIN": {"WAIT_PIN"},
    "NO_SET_DRIVE": {"SET", "DRIVE"},
    "NO_RECEIVE": {"SHIFT_STEP", "SHIFT_BURST", "SAMPLE"},
}


def census():
    """A hitting set is necessary, not sufficient for an implementation."""
    names = sorted(i["mnemonic"] for i in json.loads(ISA.read_bytes())["instructions"])
    seen = set()
    for group in GROUPS.values():
        check(group and not seen.intersection(group), "overlapping requirements")
        seen.update(group)
    check(len(names) == 9 and set(names) == seen | {"WAIT", "LOOP"}, "unexpected v1 instruction set")
    excluded = Counter()
    candidates = {}
    for size in range(10):
        rows = []
        for ops in combinations(names, size):
            if any(group.isdisjoint(ops) for group in GROUPS.values()):
                excluded[size] += 1
            else:
                rows.append(list(ops))
        candidates[size] = rows
    sizes = {str(k): len(v) for k, v in candidates.items()}
    lower = min(k for k, v in candidates.items() if v)
    check(sum(sizes.values()) + sum(excluded.values()) == 512, "incomplete census")
    check(lower == 4 and sorted(ALLOWED) in candidates[lower], "construction outside candidates")
    return dict(operations=names, exclusions={k: sorted(v) for k, v in GROUPS.items()},
                lower_bound=lower, surviving_by_size=sizes, smallest=candidates[lower],
                tested=512, smaller_subsets_excluded=sum(excluded[i] for i in range(lower)))


def reduced(*, alias=False):
    """Disable loop, immediate wait, burst and both phase instructions.

    A forced-zero internal burst flag alone would alias a reserved period-zero
    encoding to a manual step. Retain the original direction bit check.
    """
    verify()
    s = (ROOT / "src/m1_engine.v").read_text(encoding="utf-8")
    for op in ("no_loop", "no_phase", "no_burst"):
        s = make_variant_engine(s, op)
    s = replace_once(s, "wire wait_valid = (instruction[29:16] == 14'b0);",
                     "wire wait_valid = 1'b0;", "no immediate wait")
    if not alias:
        s = replace_once(s, "wire shift_manual_valid = !instruction_shift_burst &&",
                         "wire shift_manual_valid = !instruction[21] &&", "reject burst aliases")
    return s.encode("utf-8")


def identity():
    return hashlib.sha256(reduced()).hexdigest()
