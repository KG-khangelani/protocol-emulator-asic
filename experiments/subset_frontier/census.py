# SPDX-License-Identifier: Apache-2.0
"""Certificates for each burst issue position and each operation subset."""
from __future__ import annotations

from collections import Counter
from itertools import groupby

from experiments.four_op.programs import ALLOWED
from experiments.four_op.subset import census
from experiments.resident_io.compare import requests
from experiments.resident_io.spi import NORMAL, frame
from experiments.resident_io.traces import check
from .program import SPLIT

SELECT = 5
ON, OFF = SELECT + 4, SELECT + sum(NORMAL) + 4
DONE, HALT = SELECT + sum(NORMAL) + 16 + 3, SELECT + sum(NORMAL) + 16 + 4
REQUEST = 0xa5


def cuts():
    """Reuse the legal interruption positions. Vary the request byte."""
    w = frame(REQUEST)
    for name, widths, stimulus in requests():
        if name.startswith("abort-"):
            cut = int(name.split("-")[1])
            pins = w[:cut] + [w[cut-1] | 4]*4 + [4]*4 + frame(REQUEST ^ 255)
            check(widths == NORMAL and len(stimulus) == len(pins) and
                  all(a & 5 == b & 5 for a, b in zip(pins, stimulus)), "changed clock or CS")
            yield cut, pins


def burst_slots(*, lost=15, use_aborts=True, force_set=True):
    """Give a conflict for each candidate issue. Only use required outputs.

    The digital fixture is indexed from the first enabled step. A burst
    blocks fetch through start+lost and keeps its post-issue OE throughout.
    All successful paths must avoid the sticky fault state.
    """
    normal = [4]*SELECT + frame(REQUEST)
    aborted = {SELECT + k: [4]*SELECT + seq for k, seq in cuts()}
    check(sorted(aborted) == list(range(ON+1, SELECT+257)), "incomplete interruption set")
    check(all(p == 4 for p in normal[DONE-2:]) and
          [p >> 2 for p in normal] == [1]*SELECT + [0]*272 + [1]*10, "wrong DONE fixture")
    reasons = []
    for start in range(HALT+1):
        last = start + lost
        if start < ON <= last:
            reason = "enable"
        elif start < OFF <= last:
            reason = "release"
        elif use_aborts and ON <= start < OFF and start+1 in aborted and last >= start+6:
            other = aborted[start+1]
            check(normal[:start+1] == other[:start+1] and all(p & 4 for p in other[start+1:start+7]),
                  "abort branch does not share prefix")
            reason = "abort"
        elif force_set and start <= DONE <= last:
            reason = "set"
        elif start <= HALT <= last:
            reason = "halt"
        else:
            reason = "open"
        reasons.append(reason)
    return reasons


def coverage():
    labels = burst_slots()
    check(len(labels) == 282 and "open" not in labels, "unexcluded burst issue")
    controls = {}
    for name, change in (("shorter", dict(lost=14)), ("no_abort", dict(use_aborts=False)),
                         ("no_set", dict(force_set=False))):
        possible = [t for t, reason in enumerate(burst_slots(**change)) if reason == "open"]
        check(possible, "weak coverage control")
        controls[name] = dict(count=len(possible), first=possible[0], last=possible[-1])
    runs, start = [], 0
    for reason, items in groupby(labels):
        end = start + len(list(items))
        runs.append([start, end-1, reason])
        start = end
    return dict(checked=len(labels), enabled=[ON, OFF-1], done=DONE, halt=HALT,
                inclusive_ranges=runs, relaxed=controls)


def classify():
    """Assign each subset its first exclusion or one executable witness."""
    operations = census()["operations"]
    decisions = []
    success = []
    by_size = Counter()
    minimal = set()
    for mask in range(1 << len(operations)):
        subset = frozenset(op for i, op in enumerate(operations) if mask >> i & 1)
        if "HALT" not in subset:
            label = "no_halt"
        elif "WAIT_PIN" not in subset:
            label = "no_input_control"
        elif "SET" not in subset:
            label = "no_done"
        elif "SHIFT_STEP" not in subset and not {"SAMPLE", "DRIVE"} <= subset:
            label = "no_receive"
        else:
            label = "step" if "SHIFT_STEP" in subset else "split"
            by_size[len(subset)] += 1
            success.append(subset)
        check((ALLOWED <= subset or SPLIT <= subset) == (label in {"step", "split"}),
              "exclusion and witness disagree")
        decisions.append(label)
    minimal.update(s for s in success if not any(t < s for t in success))
    check(minimal == {ALLOWED, SPLIT} and len(success) == 40 and len(decisions) == 512,
          "incomplete ISA classification")
    return dict(mask_bits_lsb_first=operations, by_mask=decisions, totals=dict(Counter(decisions)),
                accepted=len(success), excluded=len(decisions)-len(success),
                accepted_by_size={str(n): by_size[n] for n in range(10)},
                minimal=[sorted(s) for s in sorted(minimal, key=len)])
