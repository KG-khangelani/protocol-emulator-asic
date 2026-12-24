# SPDX-License-Identifier: Apache-2.0
"""Necessary digital observations and addresses for the held MISO contract.

This is a finite check of steps in the argument, not a search over ROMs.
The proof of why the steps apply is in E0113. Both sequencer models
must separately prove that one pin test cannot release, that a jump
leaves a loop and that shift data cannot steer nonfaulting control.
"""
from itertools import permutations, product
from experiments.resident_io.traces import check
from experiments.spi_deadline.exclude import endpoints

STATIONARY = 93
WIDTH = 88
LOW_BITS = range(1, 7)  # leave both ends out
SCK, CS, OTHER = "S", "C", "X"


def first_halt(width, hidden=0):
    """Age measured from a possibly earlier stationary onset, indexed from zero."""
    # Even granting release before both pin tests, all four actions
    # need distinct slots. HALT leaves direction unchanged.
    slots = [order for order in permutations("SCRH") if order[-1] == "H"]
    check(len(slots) == 6, "dropped an action ordering")
    return width+hidden+min(p.index("H") for p in slots)


def observations():
    """Compare a stable selected suffix with a legal transition or a legal cut."""
    for clock in (0, 1):
        # A stationary selected run has no change. At width 88 either
        # the clock changes or CS rises while SCK remains parked.
        n = WIDTH+4
        a = [clock]*n
        ordinary = a[:WIDTH]+[1-clock]*4
        abort = a[:WIDTH]+[clock+4]*4
        check([x ^ y for x, y in zip(a, ordinary)] == [0]*WIDTH+[1]*4, "SCK contrast")
        check([x ^ y for x, y in zip(a, abort)] == [0]*WIDTH+[4]*4, "CS contrast")
        # Earlier stationary transitions introduce no further differences.
        for q in range(5, WIDTH-1):
            later = a[:q+2]+[1-clock]*(n-q-2)
            stuck = a[:q]+[1-clock]*(n-q)
            check([i for i in range(n) if stuck[i] != later[i]] == [q, q+1], "omission")
    # On the longest of five high widths, compare each early fall with
    # a fall two ticks later. Only a prior decision can change MISO.
    forced = []
    for early in range(3):
        wire = lambda end: [1]*end+[0]*(6-end)
        later = early+2
        before_due = range(early+1)
        different = [t for t in before_due if wire(early)[t] != wire(later)[t]]
        check(different == [early], "unexpected short-bit history")
        forced.extend(different)
    check(forced == [0, 1, 2], "select slot remains")
    return dict(earliest_halt=[first_halt(WIDTH, i) for i in (0, 1, 2)],
                low_six_sck_slots=forced, missing_pair_starts=[5, 86])


def startup():
    """Enumerate legal placements early enough to have an active loop at 40.

    Ages 1 and 2 carry the alternating-bit drive and a select observation.
    After the header at h, p is the first SCK test. No prior matching
    loop iteration can contain the drive. Allow any unused word X.
    """
    rows = []
    for h in range(3, 6):
        for early in ("DC", "CD"):
            for tail in product("SCX", repeat=3):
                it = iter(tail)
                text = "S"+early+"".join("L" if t == h else next(it) for t in range(3, 7))
                if SCK not in text[5:7] or any(CS not in text[i:i+3] for i in range(5)):
                    continue
                p = text.index(SCK, h+1)
                check(SCK not in text[p-2:p], "a preceding clock test survives")
                # At least one later occurrence is a legal rise. Test
                # every possible body size, admitting extra alternatives.
                later = [p+((7-p+length-1)//length)*length for length in range(1, 32)]
                check(all(7 <= t <= 38 for t in later), "no later occurrence")
                rows.append((h, p, min(later), max(later)))
    check({r[0] for r in rows} == {3, 4, 5}, "vacuous loop proof")
    return dict(prefix_count=len(rows), positions=sorted([list(r) for r in set(rows)]),
                repeated_steps=33, max_body=31)


def cadence():
    """Keep a minimum over the last two decisions of the selected low.

    Charge only a change of observed pin. Pending waits can repeat
    the same test. Every switch of pins issues a new word.
    """
    paths = {"": (0, "")}
    for t in range(88):
        new = {}
        for suffix, (count, code) in paths.items():
            for choice in (SCK, CS, OTHER):
                tail = suffix+choice
                if 6 <= t <= 87 and SCK not in tail[-2:]:
                    continue
                if 4 <= t <= 86 and CS not in tail[-3:]:
                    continue
                cost = count+int(40 <= t <= 85 and choice != suffix[-1])
                key = tail[-2:]
                value = (cost, code+choice)
                new[key] = min(new.get(key, value), value)
        paths = new
    best, example = min(paths.values())
    blocks = list(range(40, 85, 3))
    for start in blocks:
        t = example.index(CS, start, start+3)
        check(example[t-1:t+2] == "SCS", "missing pin switch")
    check(best == 2*len(blocks) == 30, "count disagreement")
    return dict(ages=[40, 85], triples=len(blocks), fresh_per_bit=best,
                minimizing_observations=example[39:86])


def instruction_count():
    """At 87 a third unobserved tick violates the stationary deadline.

    Count pin changes after the first, even granting that the first
    decision was already pending. A new pin cannot inherit a pending
    WAIT_PIN. Non-pin slots are allowed and only cost at their boundaries.
    """
    check(first_halt(87, 2) == 92 < first_halt(87, 3), "no pressure to observe SCK")
    costs = {"": 0}
    for t in range(6, 85):
        following = {}
        for key, cost in costs.items():
            for event in (SCK, CS, OTHER):
                row = key+event
                if len(row) == 3 and not {SCK, CS} <= set(row):
                    continue
                nxt = row[-2:]
                value = cost + int(t > 6 and event != key[-1])
                following[nxt] = min(value, following.get(nxt, value))
        costs = following
    fresh = min(costs.values())
    check(fresh == 39 and 4*fresh > 128, "insufficient independent issues")
    # A low can end now in either history. Finish the later byte and
    # interrupt the earlier one in its next low after the selected trailer.
    for i, j in product(range(1, 5), repeat=2):
        if i < j:
            check(i+(8-j) < 8 and 7 <= 16 < 87, "bad alignment")
    families = [["SET", "DRIVE"], ["SHIFT_STEP", "SHIFT_BURST", "SAMPLE"],
                ["HALT"], ["WAIT_PIN"], ["LOOP"]]
    check(len(set().union(*families)) == sum(map(len, families)), "overlapping families")
    return dict(ages=[7, 84], forced_issues=fresh, bits=4, without_loop=4*fresh,
                required_groups=families, minimum=len(families))


def original_decoder():
    """Bracket each held interior half by two unlooped SCK issues.

    Use a principal width of 84. Allow three more steps for the
    alternate fall. Starting a WAIT_PIN one tick earlier than each
    required observation is free. In the constant part, an expiring
    two-tick wait consumes two addresses (skip).
    """
    ends = endpoints()
    check(sum(ends.values()) == 49 and "0" not in ends and endpoints(extra=1)["0"] > 0,
          "missing unavailable pair")
    windows = []
    for q in (8, 79):
        probes = list(range(q, q+3))
        starts = sorted({t-wait for t in probes for wait in (0, 1)})
        check(q+3 <= 84 and all(7 <= t <= 81 and t+3 <= 84 for t in starts), "invalid rise")
        windows.append(starts)
    # SCK must distinguish a fall f from f+3 by f+1. CS must occur
    # by f+2. Only one remaining non-test slot for a new serial bit.
    slots = [(s, c, d) for s, c, d in permutations(range(3)) if s < 2 and s < d]
    check(len(slots) == 3 and max(d for s, c, d in slots) == 2, "priming control")
    # Compute the least PC distance, allowing free choice between
    # single steps and two-step skips. An address gain of one after
    # consuming two clocks would break this argument.
    span = min(b-a for a, b in product(*windows))

    def distance(skip):
        dp = [0, 1]
        for _ in range(2, span+1):
            dp.append(min(dp[-1]+1, dp[-2]+skip))
        return 1+2*dp[-1]

    check(span == 68 and distance(2) == 137 > 128 and distance(1) <= 128, "v1 lower bound")
    return dict(width=84, classes_by_adjacent_pairs=ends, start_windows=windows,
                fall_slots=[list(x) for x in slots], distance_per_half=span,
                address_span=distance(2), discounted_skip=distance(1))


def certificate():
    duty = observations()
    early = startup()
    count = cadence()
    check(duty["earliest_halt"] == [91, 92, 93] and first_halt(89, 1) >= STATIONARY,
          "stationary deadline moved")
    # Fresh at age a of a chosen low implies exactly this many
    # remaining steps until a stopped-low HALT, counting the current step.
    remaining = [92-t for t in range(40, 86)]
    check(len(remaining) == len(set(remaining)), "ages not distinct")
    # At equal age align both transfers with the same suffix through
    # the later one's final fall. The other is still in an ordinary bit.
    pairs = []
    for i, j in product(LOW_BITS, repeat=2):
        if i >= j:
            continue
        old = i+(8-j)
        check(1 <= old < 8 and 5 <= 16 < WIDTH, "no remaining low to interrupt")
        pairs.append([i, j, old])
    addresses = len(LOW_BITS)*count["fresh_per_bit"]
    check(len(pairs) == 15 and addresses == 180 > 128, "store bound")
    # A range larger than 81 with L >= 7 and W <= 88 leaves just one
    # candidate. A 94-sample deadline would admit two missed tests.
    candidates = [(lo, hi) for lo in range(7, 89) for hi in range(lo, 89) if hi-lo+1 > 81]
    check(candidates == [(7, 88)] and first_halt(88, 2) < 94 and first_halt(87, 2) < 93,
          "ineffective bound controls")
    return dict(observations=duty, loop=early, issue=count, interior_bits=list(LOW_BITS),
                suffix_pairs=pairs, required_addresses=addresses, capacity=128,
                last_candidate=list(candidates[0]), max_choices=81,
                instructions=instruction_count(), v1=original_decoder())
