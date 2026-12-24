# SPDX-License-Identifier: Apache-2.0
"""Observation windows and every surviving local fork shape for exact MISO updates.

Only local necessary conditions are enumerated. A survivor does not
imply that a complete program exists. See the graph and RTL checks for
the two corresponding complete constructions.
"""
from experiments.resident_io.spi import frame
from experiments.resident_io.traces import check
from experiments.spi_deadline.exclude import PAIRS, endpoints


def duties(j):
    """Change one high width in a complete frame. Keep all other pins fixed."""
    p = j*30 + 30
    wires = []
    for delta in range(4):
        widths = [15]*16
        widths[2*j+1] += delta
        wires.append(frame(0, widths))
    forced = []
    for r in range(3):
        # Adjacent replies differ for TX0=AA. The first differing
        # output update must occur two synchronized ticks after the fall.
        due = p+r+2
        different = [t-p for t in range(due) if wires[r][t] != wires[r+1][t]]
        check(different == [r], "unexpected pin history")
        check(all(line[:p+r+1] == wires[r+1][:p+r+1] for line in wires[r+2:]),
              "longer widths lack common prefix")
        forced.append(r)
    # When CS rises at p and SCK continues, release must occur at p+3.
    # Only p .. p+2 can influence this update. A test cannot itself transmit.
    slots = set(range(3))
    cs = [sorted(slots-set(forced[:min(choices-1, i+1)])-{i+2})
          for choices in (3, 4) for i in range(choices)]
    check(cs[:3] == [[1], [2], [2]] and cs[-1] == [], "unexpected CS obligations")
    return dict(clock=forced, select_three=cs[:3], select_four=cs[3:])


def local(*, plus_three=False):
    """Take x=0 as the PC of the shared test at p.

    On a normal path a shift-clearing jump is excluded by the chosen
    adjacent pair. An immediate skip in a loop faults. If the mismatch
    stays pending at x, the next test must branch outside a loop too.
    q is the PC understood by the two later histories at p+1.
    """
    forks = [(1, 0, "pending"), (1, 2, "low_hit"), (2, 1, "high_hit")]
    if plus_three:
        forks.append((3, 1, "high_long_skip"))
    rows = []
    for a, q, case in forks:
        # A reads CS at address a on p+1. B and C are still reading
        # SCK. If q is pending, it was already waiting for low at p.
        for level in ((0,) if q == 0 else (0, 1)):
            b, c = (q+1, q+2) if level == 0 else (q+2, q+1)
            # Fault, jump or more waiting on q cannot meet both CS
            # observations. Thus both q+1 and q+2 are CS instructions.
            check(a not in (0, q) and {b, c} == {q+1, q+2}, "inconsistent assignment")
            occupied = {0, q, b, c}
            # A has one cycle after its CS instruction to transmit.
            # If a=q+1 it must match low. A CS-high match there would
            # put one deselected B/C history on the next CS instruction
            # at p+3, too late to release. With a=q-1, even admitting
            # both a hit and a skip cannot avoid the occupied addresses.
            targets = {a+1} if a == q+1 else {a+1, a+2}
            rows.append(dict(case=case, match_level=level, cs_addresses=[a, b, c],
                             possible_tx=sorted(targets-occupied)))
    return rows


def certificate():
    obligations = [duties(j) for j in PAIRS]
    check(len(PAIRS) == 5 and all(row == obligations[0] for row in obligations),
          "inconsistent boundary")
    count = endpoints()
    check(sum(count.values()) == 49 and "0" not in count and endpoints(extra=1).get("0", 0) > 0,
          "payload endpoint control")
    rows = local()
    check(len(rows) == 5 and not any(row["possible_tx"] for row in rows), "v1 alternative survived")
    escape = [r for r in local(plus_three=True)
              if r["possible_tx"] and r["cs_addresses"] == [3, 3, 2]]
    check(len(escape) == 1 and 4 in escape[0]["possible_tx"], "missing preserving branch")
    return dict(positions=list(PAIRS), adjacent_pair_count=count, observation=obligations[0],
                v1=rows, preserve_example=escape[0], upper_bounds=dict(v1=2, one_pin=3))
