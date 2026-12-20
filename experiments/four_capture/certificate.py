# SPDX-License-Identifier: Apache-2.0
"""G39 interval, missed-pulse and resource certificates for the terminal interface."""
from __future__ import annotations

from itertools import combinations_with_replacement
from math import prod

from experiments.arrival import certificate as raw
from experiments.arrival import exact
from experiments.arrival.decode import layout
from experiments.arrival.exact import require
from . import decode, firmware


def _cost(images):
    summaries = {name: p.summary() for name, p in images.items()}
    return dict(engines=len(images), event_pins=2*len(images),
                feedback_pins=sum(p.params["bits"] for p in images.values()),
                allocated_words=128*len(images), max_full_pc_reads=len(images),
                words=sum(s["words"] for s in summaries.values()),
                load_edges=sum(s["load_edges"] for s in summaries.values()),
                images=summaries)


def _phase(program, period):
    """Establish an immediate, distinct HALT for every residue including rollover."""
    raw.certify(program)
    table = layout(program)
    require(table.wrap and table.bits == 0 and table.period == len(table.bins) == period,
            "wrong phase period")
    for i, row in enumerate(table.bins):
        require(row == (2+2*i, 0, i, i, i) and table.decode(row.code) == row and
                table.lookup(i+period) == row.code, "phase slot is not a single observation")
    return table


def _blind(table):
    """Walk the actual countdown spans including the wrap to the first window."""
    delays = {}
    for i, row in enumerate(table.bins):
        prior = table.bins[i-1].hi - (table.period if i == 0 else 0)
        require(row.lo == prior+1 <= row.first <= row.hi and table.decode(row.code) == row,
                "unlabelled onset or duplicated code")
        for t in range(prior+1, row.first):
            phase = t % table.period
            require(phase not in delays and table.sample(phase) == phase+row.first-t,
                    "wrong gap or wrap")
            delays[phase] = row.first-t
    require(len(delays) == 14 and max(delays.values())+1 == table.hold == 5, "unexpected carry")
    return delays


def _separation(table, delays):
    """Exclude collisions between any two lifts of the same three phase values."""
    p, m = decode.PERIOD, table.period
    whole, tail = divmod(decode.HORIZON, p)
    maximum = whole+int(tail > 0)
    # One representative per phase tuple. The next candidate has medium
    # phase (previous + p) mod m. Count both orientations at wrap.
    widest = max(b.width for b in table.bins)
    shortest = m
    for i in range(1, maximum):
        displacement = (i*p) % m
        distance = min(displacement, m-displacement)
        require(distance >= widest, "two candidates in a single medium interval")
        shortest = min(shortest, distance)
        for gap in delays:
            require((gap+displacement) % m not in delays, "two candidates can both miss")
    # A two-bit wrapping ladder with s slots contributes at most 4s
    # detected symbols and one running symbol for each fixed phase tuple.
    needed = (maximum-1+3)//4
    require(4*52+1 < maximum and needed == 53 and len(table.bins) == 4*needed,
            "slot bound or achieved layout changed")
    return dict(phase_period=p, medium_period=m, drift=m-p, widest=widest,
                min_circular_separation=shortest, max_candidates=maximum,
                phases_with_max_candidates=tail, phases_with_one_fewer=p-tail,
                shift_checks=maximum-1, gap_shift_checks=(maximum-1)*len(delays),
                minimum_medium_slots_in_family=needed, symbols_at_52_slots=4*52+1,
                distinct_ticks=(whole+1)*tail+whole*(p-tail))


def _durations(table, delays):
    """Only onsets in the skipped ticks can change their result with pulse length."""
    high = table.hold
    misses = [0]*high
    phases = set()
    first, last = decode.HORIZON, -1
    for gap, delay in delays.items():
        for tick in range(gap, decode.HORIZON, table.period):
            residue = tick % decode.PERIOD
            require(residue not in phases, "repeated phase triple on a miss")
            phases.add(residue)
            first, last = min(first, tick), max(last, tick)
            codes = {f"phase{q}": (2*(tick % q+1), 0) for q in (63, 62, 61)}
            hit = table.lookup(tick+delay)
            for index in range(high):
                seen = index >= delay
                misses[index] += int(not seen)
                codes["medium"] = hit if seen else None
                require(decode.expected(tick, index+1) == codes and
                        decode.decode_four(codes) == tick, "duration-dependent alias")
    require(misses[0] == len(phases) and misses[-1] == 0, "missing saturation case")
    rows = [dict(high_ticks=i+1, medium_missed=n, medium_observed=decode.HORIZON-n)
            for i, n in enumerate(misses)]
    return dict(durations=rows, saturation=high, duration_decodes=high*len(phases),
                first_gap=first, last_gap=last, medium_blind_ticks=sorted(delays),
                distinct_nonempty_codes=decode.HORIZON+len(phases),
                distinct_codes_including_absence=decode.HORIZON+len(phases)+1)


def _bounds():
    """Count outputs under the G37 static successor and terminal-read assumptions."""
    # Reachability requires H+I-1 <= 2I and H+I <= 128. Running adds
    # just one symbol, irrespective of the current instruction or pins.
    halts = max(h for h in range(129) for i in range(129-h) if h+i-1 <= 2*i)
    symbols = [halts*(1 << b)+1 for b in range(7)]
    required = decode.HORIZON+1
    require(halts == 64 and symbols[6]**2 < required, "two copies no longer excluded")
    frontier = []
    for engines, pins, witness in ((3, 8, "G38"), (4, 2, "G39"), (5, 0, "G34")):
        row = dict(engines=engines, minimum_feedback_pins=pins, witness=witness)
        if pins:
            maximum, split = max((prod(symbols[b] for b in group), group)
                                 for group in combinations_with_replacement(range(7), engines)
                                 if sum(group) < pins)
            require(maximum < required, "a lower feedback budget was not excluded")
            row.update(excluded_budget=pins-1, max_outcomes_with_fewer_pins=maximum,
                       maximizing_split=list(split))
        frontier.append(row)
    return dict(reachable_halts_at_most=halts, codes_by_feedback_bits=symbols,
                two_copies_at_most=symbols[6]**2, required_outcomes=required, frontier=frontier)


def _five():
    """Recheck the no-feedback construction with the same missing-event convention."""
    previous = exact.programs()
    images = {name: previous[name] for name in decode.FIVE}
    tables = {name: _phase(images[name], p) for name, p in zip(decode.FIVE, (63, 62, 61, 59, 5))}
    absent = {name: table.lookup(None) for name, table in tables.items()}
    require(decode.decode_five(absent) is None, "five-copy absence")
    # The first three phase values fix a tick modulo P. The next pair
    # distinguishes every one of 59*5 consecutive translations by P.
    p = decode.PERIOD
    pairs = set()
    accepted = 0
    for i in range(59*5):
        tick = i*p
        codes = {name: table.lookup(tick) for name, table in tables.items()}
        pairs.add((codes["phase59"], codes["phase5"]))
        if tick < decode.HORIZON:
            require(decode.decode_five(codes) == tick, "wrong five-copy lift")
            accepted += 1
        else:
            try:
                decode.decode_five(codes)
            except ValueError:
                pass
            else:
                raise ValueError("five-copy candidate outside the horizon")
    require(len(pairs) == 295 and p*len(pairs) >= decode.HORIZON, "early phase repeat")
    last = {name: table.lookup(decode.HORIZON-1) for name, table in tables.items()}
    require(decode.decode_five(last) == decode.HORIZON-1, "lost final event")
    return dict(**_cost(images), period=p*len(pairs), distinct_phase_pairs=len(pairs),
                in_range_multiples=accepted, distinct_ticks=decode.HORIZON,
                distinct_codes_including_absence=decode.HORIZON+1,
                no_event=absent, earliest_status_tick=decode.READ_TICK)


def _controls():
    predict, recover = decode.expected, decode.decode_four
    for names, read in ((decode.FOUR, recover), (decode.FIVE, decode.decode_five)):
        try:
            read(dict.fromkeys(names), elapsed=decode.READ_TICK-1)
        except ValueError:
            pass
        else:
            raise ValueError("early read accepted")
    require(recover(predict(None)) is None and all(t is None for t in decode.halts(None).values()),
            "wrong four-copy absence")
    skew = dict(predict(17), phase63=predict(18)["phase63"])
    corrupt = dict(predict(0), medium=(12, 1))
    require(skew == predict(25_377_237) and recover(skew) == 25_377_237, "missing phase skew")
    require(corrupt == predict(37_646_028) and recover(corrupt) == 37_646_028,
            "missing single-bit count corruption")

    a, b = 59846, 298112
    first, later = predict(a), predict(b)
    require(first["medium"] is None and predict(a, 4)["medium"] == (12, 1) and
            decode.halts(b)["medium"] == b+3 and
            dict(first, medium=later["medium"]) == later and recover(later) == b and
            dict(later, medium=None) == first and recover(first) == a,
            "lost second-pulse or early-medium alias")
    mixed = dict(first, medium=predict(62065)["medium"])
    require(mixed == predict(49_857_440) and recover(mixed) == 49_857_440, "lost mixed capture")

    # Only the first countdown changes. Its one-tick reduction recurs
    # four times per period, so the medium drift falls from 1132 to 1128.
    shorter = firmware.medium(first=1085)
    raw.certify(shorter)
    table = layout(shorter)
    x, y = 2213, 240479
    require(table.period == 239394 and y-x == decode.PERIOD and
            table.sample(x) == x and table.sample(y) == y and
            table.lookup(x) == table.lookup(y) == (14, 0) and predict(x) != predict(y),
            "narrower first slot should alias")
    drops = dict(phase63=718580, phase62=718641, phase61=718704, medium=decode.PERIOD)
    zero = predict(0)
    for name, tick in drops.items():
        peer = predict(tick)
        require([n for n in decode.FOUR if zero[n] != peer[n]] == [name], "wrong omitted-copy alias")
    return dict(skew=dict(onset=17, phase63=18, decoded=25_377_237),
                bad_count=dict(onset=0, count=1, decoded=37_646_028),
                two_pulses=dict(first=a, second=b, decoded=b),
                mixed_pulses=dict(first=a, second=62065, decoded=49_857_440),
                mixed_status_times=dict(onset=b, medium_read=b+2, decoded=a),
                rejected_elapsed=decode.READ_TICK-1, aliases_with_zero_if_omitted=drops,
                shortened=dict(first_width=1085, period=table.period, alias=[x, y],
                               binary_sha256=shorter.image["binary_sha256"]))


def certify():
    """Cover all 50 million onsets algebraically and exercise every duration-sensitive tick."""
    images = firmware.programs()
    require(tuple(images) == decode.FOUR, "wrong lane order")
    for name, p in zip(decode.FOUR[:3], (63, 62, 61)):
        _phase(images[name], p)
    period = decode.PERIOD
    require(period == 63*62*61 and all(decode.phase_tick(t % 63, t % 62, t % 61) == t
                                        for t in range(period)), "phase reconstruction")
    raw.certify(images["medium"])
    medium = layout(images["medium"])
    require(medium.wrap and medium.period == 239398 and medium.bits == 2, "wrong medium image")
    delays = _blind(medium)
    separation = _separation(medium, delays)
    lengths = _durations(medium, delays)
    require(separation["distinct_ticks"] == decode.HORIZON and
            decode.READ_TICK == decode.HORIZON-1+max(delays.values())+3, "coverage or read bound")
    return dict(status="PASS_FOUR_CAPTURE", ticks=[0, decode.HORIZON-1], stop_high_ticks=1,
                earliest_status_tick=decode.READ_TICK, no_event=decode.expected(None),
                phase_checks=period, **_cost(images), **separation, **lengths, **_bounds(),
                controls=_controls(), five=_five())
