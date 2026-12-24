# SPDX-License-Identifier: Apache-2.0
"""Probe the operating limits of the IN response image with an ideal shared pad."""
from fractions import Fraction as Q

from experiments.resident_io.traces import Trace, check
from experiments.token_stream.peer import grid
from .stimulus import image, token, TARGET


def raw(payload, period=Q(100, 3)):
    return grid(token(payload), period=period)[6:-190]


def loaded():
    t = Trace()
    t.load("long", image(TARGET))
    t.run([2]*6)
    return t


def reply(t, *, drop=-1, collision=False):
    """Loop the target output back while driven, and J otherwise."""
    output = []
    for tick in range(850):
        line = 1 if tick == drop else 2
        if output and output[-1].oe:
            line = 3 if collision else output[-1].value
        output.append(t.edge(line))
    return output


def count(rows):
    return sum(r.oe != 0 for r in rows)


def limits():
    waveform = raw(TARGET)
    t = loaded()
    check(count(t.run(waveform)) == 0, "host owns token")
    reference = reply(t)
    start = next(i for i, v in enumerate(reference) if v.oe)
    check(count(reference) == 633, "missing reply")

    def altered(signal, **options):
        machine = loaded()
        check(count(machine.run(signal)) == 0, "unexpected drive")
        return count(reply(machine, **options))

    # Digital lock and sparse sampling cannot detect every line fault.
    transient = waveform[:]
    transient[4] = 3
    observations = dict(
        between_checks=altered(transient),
        guard_low=altered(waveform, drop=10),
        late_low=altered(waveform, drop=start-1),
        conflicting_readback=altered(waveform, collision=True),
        fast=altered(raw(TARGET, Q(32))),
        slow=altered(raw(TARGET, Q(35))))
    check(observations == dict(between_checks=633, guard_low=0, late_low=633,
                               conflicting_readback=633, fast=0, slow=0), "guard controls")

    # The first released edge is counted in the inter-transaction gap.
    gaps = {}
    for prior in (0, TARGET):
        successes = []
        for gap in range(201, 261):
            machine = loaded()
            machine.run(raw(prior))
            if prior == TARGET:
                last = 2
                for r in reference[:start+633]:
                    pad = machine.edge(last)
                    last = pad.value if pad.oe else 2
                    check(pad.oe == r.oe and pad.value == r.value, "reply alignment")
            machine.run([2]*gap)
            check(count(machine.run(waveform)) == 0, "second token contention")
            if count(reply(machine)) == 633:
                successes.append(gap)
        check(successes and successes == list(range(successes[0], 261)), "rearm gap")
        gaps[str(prior)] = successes[0]
    return dict(probe="nominal phase zero, payload 1343", drive_ticks=observations,
                gaps_probed=[201, 260], minimum_successful_gap=gaps)
