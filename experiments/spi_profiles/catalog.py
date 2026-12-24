# SPDX-License-Identifier: Apache-2.0
"""Admit only the controller classes, clocks and images supported by a proof."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from experiments.four_op.programs import ALLOWED
from experiments.four_op.subset import census
from experiments.protocol_pack.run import ROOT, digest
from experiments.resident_io.build import Program
from experiments.resident_io.traces import check
from experiments.spi_aperture import run as prior
from experiments.spi_aperture.programs import examples as anchors
from experiments.subset_frontier.program import SPLIT
from tools.assembler import assemble
from .loop import candidates

HERE = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence/E0101-spi-profiles/result.json"
OPS = tuple(census()["operations"])
REQUIRED = {"step": 2, "split": 17, "guarded": 28, "last": 29}
PROFILES = frozenset(REQUIRED)
PRIOR = "PASS_SPI_APERTURE_DIGITAL"
STATUS = "PASS_SPI_PROFILES_DIGITAL"


def sources():
    extra = [ROOT / "docs/specs/spi-profiles.md", prior.EVIDENCE]
    extra += [HERE / file for file in ("loop.py", "proof.py", "catalog.py", "run.py", "select.py")]
    return {**prior.sources(), **{p.relative_to(ROOT).as_posix(): digest(p) for p in extra}}


@dataclass(frozen=True)
class Profile:
    name: str
    program: Program
    k: int
    operations: frozenset[str]
    words: int
    stationary: int

    def record(self):
        return dict(**self.program.summary(), operations=sorted(self.operations), first_valid_by=self.k,
                    sample_phase="low" if self.k == 2 else "high", phase_tick=self.k if self.k == 2 else self.k-15,
                    stationary=self.stationary, evidence="E0100" if self.name in PROFILES else "E0101")


def portfolio():
    programs = {k: p for k, p in anchors().items() if k in PROFILES}
    programs.update(candidates())
    profiles = {}
    for name, p in programs.items():
        k = REQUIRED[name] if name in PROFILES else p.params["first_valid"]
        ops = frozenset(i["opcode"] for i in p.image["instructions"])
        check((ALLOWED if k == 2 else SPLIT) <= ops and ops <= set(OPS), "wrong profile alphabet")
        profiles[name] = Profile(name, p, k, ops, len(p.image["words"]), 33 if k == 29 else 20)
    return profiles


def verify_catalogue(profiles, previous, production, *, record=None):
    check(previous["status"] == PRIOR and previous["production"] == production
          and previous["inputs"] == prior.sources(), "G27 evidence or production drift")
    for name in REQUIRED:
        check(profiles[name].program.summary() == previous["programs"][name], "G27 image mismatch")
    if record is not None:
        check(record["status"] == STATUS and record["production"] == production and
              record["inputs"] == sources(), "G29 evidence or production drift")
        check(record["catalogue"] == {name: p.record() for name, p in profiles.items()}, "profile drift")
    for name, profile in profiles.items():
        anchor = name in PROFILES
        if not anchor and record is None:
            continue
        r = previous if anchor else record
        check(profile.program.image == assemble(profile.program.source), "source and image disagree")
        d = r["digital"]
        edges = r["model"]["traces"][name]["edges"]
        check(edges > 0 and all(d["backends"][k][name] == edges for k in ("gates", "icarus", "verilated")),
              "missing complete pin replay")
        jobs = d["witnesses"][name]
        for key in ("stream", "stream_cover", "safety", "safety_cover"):
            if name in ("step", "split") and key.startswith("safety"):
                continue  # checked in the original G24 and G26 records
            job = jobs[key]
            check(job["status"] == "PASS" and job["binary_sha256"] == profile.program.image["binary_sha256"]
                  and job["mode"] == ("cover" if key.endswith("_cover") else "prove"),
                  "missing timing certificate")


def choose(profiles, *, k=0, allowed=OPS, words=128, stationary=20, minimize="classes"):
    """Separate impossibility under the model from an unavailable implementation."""
    check(type(k) is int and k >= 0, "first valid tick must be a nonnegative integer")
    check(type(words) is int and 1 <= words <= 128, "memory budget must be 1..128 words")
    check(type(stationary) is int and 20 <= stationary <= 33, "stationary bound must be 20..33 samples")
    check(minimize in ("classes", "words"), "unknown objective")
    allowed = frozenset(allowed)
    check(allowed <= set(OPS), "unknown instruction class")
    if k >= 30:
        return "indistinguishable_requests", None
    if k == 29 and stationary == 20:
        return "strict_timing_conflict", None
    if not (SPLIT <= allowed or (k <= 2 and ALLOWED <= allowed)):
        return "insufficient_classes", None
    valid = [p for p in profiles.values() if p.operations <= allowed and p.words <= words
             and k <= p.k and stationary >= p.stationary]
    if not valid:
        return "no_tested_fit", None

    def cost(p):
        pair = (len(p.operations), p.words)
        return (pair if minimize == "classes" else pair[::-1]) + (p.stationary, p.k, p.name)
    return "selected", min(valid, key=cost)


def exhaustive(profiles):
    """Every subset and K for each protection tier. Verify both objectives."""
    counts = Counter()
    choices = Counter()
    n = 0
    for mask in range(1 << len(OPS)):
        allowed = {op for i, op in enumerate(OPS) if mask >> i & 1}
        for k in range(31):
            for stationary in (20, 33):
                for objective in ("classes", "words"):
                    why, picked = choose(profiles, k=k, allowed=allowed, stationary=stationary, minimize=objective)
                    n += 1
                    counts[why] += 1
                    if picked:
                        choices[picked.name] += 1
                        check(picked.operations <= allowed and picked.k >= k and picked.stationary <= stationary,
                              "ineligible selection")
                        if objective == "classes":
                            check(len(picked.operations) == (4 if k <= 2 and ALLOWED <= allowed else 5),
                                  "missed a minimal subset")
    # At full capacity, every eligible alphabet has a certified image.
    recognized = 2*(3*40 + 26*16) + 16
    check(counts["selected"] == 2*recognized and not counts["no_tested_fit"], "wrong selection census")
    return dict(checked=n, outcomes=dict(counts), selected=dict(choices))
