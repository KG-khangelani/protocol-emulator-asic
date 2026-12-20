# SPDX-License-Identifier: Apache-2.0
"""Why 21 stationary samples cannot suffice at K=29.

Time zero is the first low tick of interior bit j. Tick t is seen at
public tick t+2. A WAIT_PIN decision cannot itself drive or release.
Use the E0100 noninterference lemmas and rules.sv. The same fixed program
sees no pad feedback and receives no host service. No program size limit
is needed. All unissued continuations are left free.
"""
from __future__ import annotations

from collections import Counter
from itertools import product

from experiments.spi_aperture.strict_bound import (
    INTERIOR, RESPONSE, SYNC, _differences, _wire, require,
)

PAIRS = range(1, 6)  # candidates for (j, j+1), numbered MSB first


def endpoints(extra=0):
    """Classify arbitrary TX1 functions by their two endpoint columns.

    Only two reply coordinates can be exposed by the two ends of TX1.
    At least four of the six interior coordinates remain, including two
    consecutive ones. TX0 in either order exposes only 0 and 7.
    """
    cols = [tuple((r >> (7-i)) & 1 for r in range(256)) for i in range(8)]
    require(len(set(cols)) == 8 and all(set(c) == {0, 1} for c in cols), "collapsed reply bits")
    counts = Counter()
    for ends in product([None, *INTERIOR], repeat=2+extra):
        exposed = {0, 7, *ends}
        counts[sum(j not in exposed and j+1 not in exposed for j in PAIRS)] += 1
    return {str(k): v for k, v in sorted(counts.items())}


def fixtures(j, k=29):
    """Create complete public frames. In every legal pair the variable
    MOSI prefix is zero. CS and stall controls retain the original past.
    """
    require(j in PAIRS and k in (28, 29), "unexpected boundary")
    origin = 32*(j-1) + 30

    def frame(low, high, following, *, previous=15, one=None):
        widths = [16]*16
        widths[2*j-2:2*j+3] = [15, previous, low, high, following]
        return _wire(widths, 0 if one is None else 1 << (7-one), k)

    wires = dict(A=frame(15, 15, 16), B=frame(15, 16, 15),
                 C=frame(16, 16, 15), D=frame(16, 15, 16),
                 P=frame(15, 15, 16, previous=16),
                 P_data=frame(16, 15, 16, one=j-1),
                 A_data=frame(15, 15, 16, one=j), D_data=frame(16, 15, 16, one=j))
    for name, start in (("D", -2), ("B", 14), ("D", 14), ("A", 29), ("B", 29)):
        wires[f"{name}_cs{start}"] = [v | 4 if t >= start else v
                                      for t, v in enumerate(wires[name], -origin)]
    for name, key, start, level in (("low", "D", -2, 0), ("high", "B", 14, 1)):
        edge = origin + start
        wires[name] = wires[key][:edge] + [level]*(len(wires[key])-edge)
    return origin, wires


def contrasts(origin, wires, stationary=21):
    """Necessary pin observations before incompatible outputs or results.

    Compare every tick from selection. The upper limit for a control read
    excludes the output step. A MOSI contrast may also use a serial read.
    """
    def diff(a, b, pin, until=None):
        end = None if until is None else origin+until
        return [t-origin for t in _differences(wires[a][:end], wires[b][:end], 1 << pin)]

    def cs(name, start):
        other = f"{name}_cs{start}"
        due = start + 3
        require(wires[other][origin+due] & 4 and not wires[name][origin+due] & 4, "short CS")
        return diff(name, other, 2, due)

    def stall(name, key, start, level):
        edge = origin + start
        wire = wires[key]
        require(wire[edge-1] == 1-level and wire[edge:edge+stationary] == [level]*stationary,
                "wrong selected stall")
        return diff(name, key, 0, start+stationary-1)

    # On AA the public MISO bit must change at each of these ticks. The
    # control path is shared across all replies to a given pin history.
    previous = {n: wires[n].index(0, origin-2)-origin + RESPONSE-SYNC for n in "DP"}
    tx = {n: wires[n].index(0, origin+16)-origin + RESPONSE-SYNC for n in "ABCD"}
    require(previous == dict(D=2, P=3) and tx == dict(A=32, B=33, C=34, D=33),
            "wrong response boundary")
    require(all(wires[n][:origin+15] == wires["A"][:origin+15] for n in "BCD"),
            "different early history")
    require(wires["A"][:origin+30] == wires["B"][:origin+30], "different short history")
    return dict(tx=tx, previous_tx=previous, previous_data=diff("D", "P_data", 1),
                previous_edge=diff("D", "P", 0),
                previous_cs=cs("D", -2), A_data=diff("A", "A_data", 1),
                D_data=diff("D", "D_data", 1), AB=diff("A", "B", 0),
                BC=diff("B", "C", 0, tx["B"]), low=stall("D", "low", -2, 0),
                high=stall("B", "high", 14, 1), A_cs=cs("A", 29), B_cs=cs("B", 29),
                B_guard=cs("B", 14), D_guard=cs("D", 14))


def fork(roles, *, pending):
    """SCK at p distinguishes the paths. Both must test CS one tick later.

    Jumping anywhere from the live j bit through the change to j+1 loses
    the active transfer. By rules.sv the first contributing TX3 transfer
    after the jump must emit a fresh endpoint, even after work on other
    pins. It would have to equal j before the change or j+1 at the change.
    Neither is available. A constant auxiliary write, retaining j, or
    open-drain release cannot provide the required j+1 for every reply.

    The only surviving mismatch is a skip, which requires an inactive
    loop. So p+1 and p+2 are both CS tests. If p+1 matches CS high it
    advances to p+2 and misses release on the fourth high sample. If it
    matches CS low, the normal path reaches p+2 one tick after its twin.
    """
    counts, joins = Counter(), set()
    kinds = ("issued", "pending") if pending else ("issued",)
    for kind, match, miss, level in product(kinds, roles, ("wait", "fault", "jump", "skip"), (0, 1)):
        if miss != "skip":
            reason = {"wait": "missed_cs", "fault": "fault", "jump": "fresh_endpoint"}[miss]
        elif level:
            reason = "missed_release"
        elif roles[match]:
            reason = "missed_" + roles[match]
        else:
            other, = set(roles) - {match}
            joins.add((match, other))
            reason = "join"
        counts[kind+"_"+reason] += 1
    return dict(counts), joins


def force(rows):
    """Derive the occupancy of the two SCK forks from pin differences."""
    def only(key, *occupied):
        free = set(rows[key]) - set(occupied)
        require(len(free) == 1, "unresolved observation " + key)
        return free.pop()

    # The previous 15+15 bit forces a CS read at -2. Neither this
    # observation nor the MOSI read at -1 detects an early fall at -2.
    prev_data, prev_edge = only("previous_data"), only("previous_edge")
    prev_cs = only("previous_cs", prev_data, prev_edge)
    data, edge = only("A_data"), only("AB")
    a_cs, b_cs = (only(n+"_cs", data, edge) for n in "AB")
    require((prev_cs, prev_data, prev_edge) == (-2, -1, 0) and
            (data, edge, a_cs, b_cs) == (29, 30, 31, 31), "unexpected fork timing")

    # Without observing the early high at 14, B must read SCK at 32.
    # A must transmit then. A second CS guard at 32 blocks either action.
    high = set(rows["high"]) - {b_cs, rows["tx"]["B"]}
    require(high == {14, 32} and rows["tx"]["A"] == 32, "unexpected high alternatives")
    late, joins = fork(dict(A="transmit", B="sck"), pending=False)
    require(not joins, "open late SCK alternative")
    early = only("high", b_cs, rows["tx"]["B"], 32)
    # B and C have different replies at tick 33. Their other differing
    # SCK tick, 31, already belongs to the B guard. The test on 15 also
    # occurs on D since all four paths shared inputs until that point.
    rise = only("BC", b_cs)
    b_guard, d_guard = (only(n+"_guard", early, rise) for n in "BD")
    low = only("low", prev_cs, prev_data, d_guard)
    require((early, rise, b_guard, d_guard, low) == (14, 15, 16, 16, 17), "unexpected early fork")

    # The test on 15 may already be waiting on SCK. D needs SCK at 17
    # so cannot be the path executing the second CS guard at that time.
    first, joins = fork(dict(B=None, D="sck"), pending=True)
    require(joins == {("B", "D")}, "wrong guard overlap")
    duties = dict(previous=[prev_cs, prev_data, prev_edge], B_sck=[early, rise, edge],
                  B_cs=[b_guard, b_cs], D_sck=[early, rise, low], D_cs=[d_guard])
    return dict(observations=duties, forks=dict(at_15=first, at_30=late))


def alignment(origin, wires, rows, duties):
    """A skip and two matches agree at p+2, including all
    persistent state. B reaches p+2 at 17, D at 16. Carry this alignment
    only until the first unequal input. That word is itself a CS guard.
    """
    start_b, start_d = duties["B_cs"][0]+1, duties["D_cs"][0]
    last_b = duties["B_cs"][-1]
    last_d = last_b - (start_b-start_d)
    b = wires["B"][origin+start_b:origin+last_b+1]
    d = wires["D"][origin+start_d:origin+last_d+1]
    require(b[:-1] == d[:-1] and b[-1] ^ d[-1] == 1, "failed input alignment")
    forced = [duties["B_sck"][-1] - (start_b-start_d), last_d]
    require(rows["D_data"] == forced, "an unobserved data tick remains available")
    return dict(B=[start_b, last_b], D=[start_d, last_d], D_sck_cs=forced,
                D_mosi=rows["D_data"])


def certificate():
    classes = endpoints()
    require("0" not in classes and sum(classes.values()) == 49, "no adjacent unavailable pair")
    common = None
    for j in PAIRS:
        origin, wires = fixtures(j)
        rows = contrasts(origin, wires)
        result = force(rows)
        joined = alignment(origin, wires, rows, result["observations"])
        # Also retain compact wire windows. The contrasts above use full
        # frames, including both complete receive-result comparisons.
        pins = {k: "".join(map(str, v[origin-2:origin+35])) for k, v in wires.items()}
        local = dict(contrasts=rows, alignment=joined, pins_minus2_to_34=pins, **result)
        require(common is None or common == local, "different interior schedules")
        common = local

    # Each relaxation breaks a specific step. None establishes existence.
    early = contrasts(*fixtures(1, k=28))
    late = contrasts(*fixtures(1), stationary=22)
    extra = endpoints(extra=1)
    require(28 in early["D_data"] and 34 in late["high"] and 18 in late["low"] and
            extra.get("0", 0) > 0, "ineffective control")
    return dict(status="EXCLUDED_K29_STATIONARY_21", prefix=29, cs=4, stationary=21,
                unexcluded=0, positions=list(PAIRS), classes_by_adjacent_pairs=classes,
                relaxed=dict(k28_data=early["D_data"], stationary22_high=late["high"],
                             stationary22_low=late["low"], third_end_covers=extra["0"]), **common)
