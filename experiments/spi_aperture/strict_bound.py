# SPDX-License-Identifier: Apache-2.0
"""A local obstruction to K=29 with both E0091 arbitrary-pin protections.

The obligations apply only if four high CS observations force release even
when SCK keeps changing, and twenty stationary selected SCK observations
also force release. A deadline for protocol-compliant interruptions alone
would be weaker.

Times here index raw input ticks from the start of bit j-1. The engine sees
input t two clocks later. The post-step output then has public index t+2.
A WAIT_PIN can change subsequent control but cannot release or transmit on
its own step. Any response to pin control needs at least the next step.

The finite search assumes these v1 transition rules from src/m1_engine.v.

* A step can observe at most one input bit. Only WAIT_PIN, issued or
  waiting, can use an external value to select future control or outputs.
  RX sampling cannot feed back to the sequencer or the outgoing payload.
* With identical external input histories, all replies follow the same
  control path. There is no pad feedback. A live MISO bit must be the same
  coordinate of the reply across the full set of 256 replies.
* A valid WAIT_PIN match advances normally. An immediate mismatch can
  fault, skip if outside a loop, or jump and clear the active shift. A
  nonzero timeout on a mismatch stays on that input for the next step.
* After such a jump, the first serial transfer can emit only an endpoint
  of a payload register. SET and auxiliary masks emit constants or preserve
  the preceding pin value. Open drain cannot release a required output.

This is a finite enumeration of necessary observations and reachable
branch shapes under those rules. Every unexamined alternative is admitted,
including unrestricted code size and unconstrained continuation after the
local window. Surviving relaxations give no program-existence result.
"""
from __future__ import annotations

from collections import Counter
from itertools import product
from pathlib import Path

INTERIOR = range(1, 7)  # reply coordinates, 0 is MSB
SYNC = 2
RESPONSE = 4


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _wire(widths, request, k):
    """A legal single-byte stimulus with every unconstrained MOSI tick low."""
    raw = []
    for i in range(8):
        low, high = widths[2*i:2*i+2]
        require(low in (15, 16) and high in (15, 16), "unexpected half period")
        data = (request >> (7-i)) & 1
        raw.extend(int(t >= low) | (2*data if t >= k else 0) for t in range(low+high))
    return raw + [0]*16 + [4]*10


def _fixtures(j, k):
    """A and B differ at exactly one SCK tick. The next edge re-aligns.

    X differs from A only in the exposed part of request bit j-1.
    C is the identical-prefix high stall. The CS alternatives deliberately
    retain the clock and data of the selected path.
    """
    require(j in INTERIOR and k in (28, 29), "unknown frontier probe")
    a = [16]*16
    b = a.copy()
    i = 2*(j-1)
    a[i:i+3] = [15, 15, 16]
    b[i:i+3] = [15, 16, 15]
    origin = sum(a[:i])
    x = _wire(a, 1 << (8-j), k)
    first = _wire(a, 0, k)
    second = _wire(b, 0, k)
    require(len(first) == len(second) == len(x), "unaligned endpoints")
    require(first[:origin] == second[:origin] == x[:origin], "different past")
    first, second, x = (r[origin:] for r in (first, second, x))
    stalled = first[:15] + [1]*(len(first)-15)
    return dict(A=first, B=second, X=x, C=stalled,
                A_cs=[v if t < 29 else v | 4 for t, v in enumerate(first)],
                B_cs=[v if t < 29 else v | 4 for t, v in enumerate(second)])


def _differences(a, b, mask):
    require(len(a) == len(b), "fixture length")
    changes = [(i, u ^ v) for i, (u, v) in enumerate(zip(a, b)) if u != v]
    require(changes and all(d == mask for _, d in changes), "unexpected differing pin")
    return tuple(i for i, _ in changes)


def _obligations(j, k, stationary):
    """Infer the times at which observations or output changes must occur.

    A and B must distinguish themselves using SCK, even for the reply
    that is all zeros, because the same program must serve *all* replies.
    The adjacent reply coordinates differ for some replies. Control is
    independent of the payload and the active output cannot be a constant.
    """
    f = _fixtures(j, k)
    mosi = _differences(f["A"], f["X"], 2)
    clock = _differences(f["A"], f["B"], 1)
    require(mosi == tuple(range(k, 30)) and clock == (30,), "bad timing contrast")
    require(f["C"][14] == 0 and f["C"][15:15+stationary] == [1]*stationary,
            "not a selected high stall")
    deadline = 15 + stationary - 1
    stall = _differences(f["B"][:deadline], f["C"][:deadline], 1)
    cases = {}
    for name in ("A", "B"):
        raw = f[name]
        change = raw.index(0, 15) + RESPONSE - SYNC
        release = 29 + 4 - 1
        cs = _differences(raw[:release], f[name+"_cs"][:release], 4)
        require(raw[release] & 4 == 0 and f[name+"_cs"][release] & 4, "short CS")
        due = dict(mosi=mosi, clock=clock, cs=cs, transmit=(change,))
        if name == "B":
            require(change < deadline < 46, "stall deadline outside active response")
            due["stall"] = stall
        # Distinct observations are incompatible. Two SCK observations
        # here belong to disjoint time windows. The only coincident
        # read/write possibility (serial RX) is disjoint in time as well.
        schedules = []
        for ticks in product(*due.values()):
            if len(set(ticks)) == len(ticks):
                schedules.append(dict(zip(due, ticks)))
        require(schedules, "inconsistent obligations before branch analysis")
        cases[name] = schedules
    return cases


def _branch(pair, match, miss, guard_level, fresh_available):
    """Reject only forced conflicts. A None result retains the branch.

    At K=29, input 29 observes MOSI. The clock test on 30 is therefore
    a fresh WAIT_PIN, since it could not have been waiting on SCK.
    Enumerate both match polarities and the entire mismatch alphabet.
    """
    other = "B" if match == "A" else "A"
    if any(r["mosi"] != 29 or r["clock"] != 30 or r["cs"] != 31 for r in pair.values()):
        return None
    if miss == "fault":
        return "fault"
    if miss == "wait":
        return "missed_cs"
    if miss == "jump":
        # The jump clears a partial shift before input 31. The CS and
        # stall observations leave no instruction to preload another bit.
        row = pair[other]
        occupied = {row.get("stall"), row["cs"]}
        if fresh_available or any(t not in occupied for t in range(31, row["transmit"])):
            return None
        return "fresh_payload"
    require(miss == "skip", "unclassified mismatch")
    # Successful skip requires an inactive loop on both traces. The
    # next words p+1 (match) and p+2 (skip) are both CS guards. At p+1
    # one polarity must advance to p+2, regardless of the timeout action.
    if guard_level == 1:
        # CS rose at 29. A second guard at 32 cannot release at 32.
        return "high_falls_through"
    # Matched CS low reaches p+2 on input 32. This wastes the only
    # opportunity to drive on A or disambiguate the high stall on B.
    if 32 in (pair[match]["transmit"], pair[match].get("stall")):
        return "low_falls_through"
    return None


def _search(j, k=29, stationary=20, *, fresh_available=False):
    cases = _obligations(j, k, stationary)
    counts = Counter()
    for a, b, match, miss, guard_level in product(
            cases["A"], cases["B"], ("A", "B"), ("fault", "wait", "jump", "skip"), (0, 1)):
        reason = _branch({"A": a, "B": b}, match, miss, guard_level, fresh_available)
        counts[reason or "open"] += 1
    return cases, dict(counts)


def _endpoints():
    """Exhaust equality classes of the two arbitrary TX1 endpoint functions.

    A Boolean function of the reply either equals one of six interior
    coordinates on every byte, or equals none. This covers all functions,
    even unrelated choices for the two ends. At least four boundaries
    therefore require an already advanced shift, for every fixed TX1 map.
    """
    columns = [tuple((x >> (7-j)) & 1 for x in range(256)) for j in range(8)]
    require(len(set(columns)) == 8 and all(set(col) == {0, 1} for col in columns),
            "reply coordinates collapse")
    classes = [None, *INTERIOR]
    uncovered = Counter()
    for pair in product(classes, repeat=2):
        unavailable = set(INTERIOR) - set(pair)
        require(unavailable, "all boundaries have fresh endpoints")
        uncovered[len(unavailable)] += 1
    return {str(n): count for n, count in sorted(uncovered.items())}


def certificate():
    """Return a deterministic account of the strict local obstruction."""
    endpoints = _endpoints()
    totals = Counter()
    common = None
    for j in INTERIOR:
        schedules, outcomes = _search(j)
        require("open" not in outcomes and sum(outcomes.values()) == 16,
                "unexcluded strict local alternative")
        require(common is None or common == schedules, "changed interior timing")
        common = schedules
        totals.update(outcomes)
    relaxed = {}
    for label, params in (("k28", dict(k=28)), ("stationary21", dict(stationary=21)),
                          ("additional_endpoint", dict(fresh_available=True))):
        _, outcomes = _search(1, **params)
        require(outcomes.get("open", 0) > 0, "ineffective relaxation " + label)
        relaxed[label] = outcomes["open"]
    return dict(status="EXCLUDED_K29_STRICT", prefix=29, cs=4, stationary=20,
                observed_input_ticks=common, interior_boundaries=list(INTERIOR),
                endpoint_classes_by_unavailable_count=endpoints, excluded=dict(totals),
                unexcluded=0, relaxed_local_candidates=relaxed)


def prove(out):
    """Induct the local v1 rules and challenge each family with a mutant.

    The paired run includes the prefetch address and assumes shared words
    and valid bits. Equal address histories therefore suffice for a fixed
    correctly fetched program. All serial and timed operations are enabled.
    """
    from experiments.subset_frontier.proof import task

    source = Path(__file__).with_name("strict.sv").resolve()
    results = {}
    for name, flag, step in (
        ("twin", "-DTWIN", None), ("transition", "", None),
        ("decision_control", "-DTWIN -DCHANGE_DECISION", 2),
        ("sample_control", "-DTWIN -DCHANGE_SAMPLE", 3),
        ("jump_control", "-DCHANGE_JUMP", 4),
        ("endpoint_control", "-DCHANGE_ENDPOINT", 3),
    ):
        results[name] = task(out, "strict-"+name, top="strict", files=[source],
                             flag=flag, depth=6, mode="bmc" if step else "prove",
                             failure=("strict", step) if step else None)
    return results
