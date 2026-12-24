# SPDX-License-Identifier: Apache-2.0
"""Protocol properties over the proved graph. Time is in synchronized sample indices."""
from __future__ import annotations

from experiments.resident_io.traces import check


def safety(g):
    """All finite histories are covered because the graph is closed under every input."""
    current = set(range(len(g.nodes)))
    off = []
    for k in range(1, 10):
        current = {g.advance(i, pin) for i in current for pin in (4, 5)}
        off.append(sum(bool(g.nodes[i].display) for i in current))
        if off[-1] == 0:
            # The image under all length-k suffixes is nested as k increases.
            break
    check(off[-1] == 0, "CS never released")
    result = {"high_cs": len(off), "still_driven": off}
    for level in (0, 1):
        reached = set(range(len(g.nodes)))
        release = 0
        for k in range(1, 257):
            reached = {g.advance(i, level) for i in reached}
            if not release and all(not g.nodes[i].display for i in reached):
                release = k
            if all(g.nodes[i].halt for i in reached):
                break
        check(release and all(g.nodes[i].halt for i in reached), "unbounded stall")
        result["stationary_"+str(level)] = dict(off=release, halt=k)
    # Explore every path until the first byte write. Even an invalid
    # pin history must not report DONE before a result exists. This
    # property alone does not exclude an old result after an abort.
    before = {0}
    queue = [0]
    for i in queue:
        node = g.nodes[i]
        check(node.marker != 1, "DONE before RX write")
        if node.taken == 7 and g.actions.get(node.pc, (False, False))[1]:
            continue
        for nxt in g.edges[i]:
            if nxt not in before:
                queue.append(nxt)
                before.add(nxt)
    result["before_any_rx"] = len(before)
    return result


def ranges(times):
    return [min(times), max(times)]


def transfer(g, low, high, *, exact=False):
    """Close under independently chosen widths, legal prefix cuts and fresh requests.

    At a new selection, every returned idle state must have the same first
    transition as the cold run. Induct at this boundary rather than fixing
    the number of retries. A byte can already be committed on an aborted
    frame. Every successful path must perform eight new samples.
    """
    check(7 <= low[0] <= low[1] and 5 <= high[0] <= high[1], "invalid interval")
    cold = g.run([4]*5)
    starts = {cold}
    cuts = set()
    tx_times, rx_times, setup, releases = set(), set(), set(), set()
    joins = []
    pairs = (low[1]+1-low[0]) * (high[1]+1-high[0])
    for bit in range(8):
        # Keep each distinct machine state at the rise, including the
        # number of samples so far. Widths reaching the same state differ
        # only in the offset used to report a later MOSI sample.
        rises = {}
        for i in starts:
            drive, taken = None, 0
            for t in range(low[1]):
                if bit or t >= 5:
                    cuts.add((i, int(t == 0)))
                n = g.nodes[i]
                send, take = g.actions.get(n.pc, (False, False))
                if send:
                    check(n.sent == bit and drive is None, "wrong outgoing shift index")
                    drive = t
                    tx_times.add(t+2)
                if take:
                    check(n.taken == bit and not taken, "wrong incoming shift index")
                    taken = 1
                    rx_times.add(t)
                i = g.advance(i, 0)
                n = g.nodes[i]
                check(n.marker == 0 and not n.halt and n.display == bit+(drive is not None),
                      ("bad low phase", bit, t))
                if exact:
                    check(n.display == bit+int(t >= 2), "misplaced update")
                if t+1 >= low[0]:
                    # At public rise-3 the engine output corresponds to
                    # synchronized age rise-5 because the pins take two clocks.
                    check(drive is not None and t+1-drive >= 5, ("missed setup", bit, t+1))
                    setup.add(t+1-drive-2)
                    rises.setdefault((i, taken), set()).add(t+1)
        later = set()
        for (i, taken), offsets in rises.items():
            for t in range(high[1]):
                cuts.add((i, int(t != 0)))
                n = g.nodes[i]
                send, take = g.actions.get(n.pc, (False, False))
                check(not send, "second MISO update")
                if take:
                    check(n.taken == bit and not taken, "wrong sample")
                    rx_times.update(x+t for x in offsets)
                    taken = 1
                i = g.advance(i, 1)
                n = g.nodes[i]
                check(n.marker == 0 and not n.halt and n.display == bit+1, ("bad high phase", bit, t))
                if t+1 >= high[0]:
                    check(taken == 1, "missing MOSI sample")
                    later.add(i)
        starts = later
        joins.append(len(starts))
    for i in starts:
        cuts.add((i, 1))
        for t in range(16):
            i = g.advance(i, 0)
            n = g.nodes[i]
            check(not n.halt and n.marker == 0 and n.display in (0, 8), "early status")
            if not n.display:
                releases.add(t+2)
                break
        else:
            raise ValueError("trailer drive")
        check(t == 2 if exact else t <= 5, ("late release", t+2))
        for t in range(t+1, 16):
            i = g.advance(i, 0)
            n = g.nodes[i]
            check((n.display, n.marker, n.halt) == (0, 0, False), "trailer redrive")
        for t in range(8):
            i = g.advance(i, 4)
            n = g.nodes[i]
            check(n.display == 0 and n.marker == int(t >= 1) and n.halt == (t >= 2), "bad completion")
    retry = set()
    aborts = set()
    for i, old in sorted(cuts):
        check(g.nodes[i].display, "cut outside driven interval")
        off = None
        for t in range(8):
            i = g.advance(i, 4+old if t < 4 else 4)
            n = g.nodes[i]
            check(not n.halt and n.marker == 0, ("false terminal on cut", n))
            if not n.display and off is None:
                off = t+1
            check(off is None or not n.display, "redrive after cut")
        check(off and off <= 4 and n.sent == n.taken == 0, "failed abort cleanup")
        aborts.add(off+2)
        retry.add(i)
        check(g.advance(i, 0) == g.advance(cold, 0), ("retry differs", n))
    schedules = pairs**8
    return dict(low=list(low), high=list(high), exact=exact, schedules=schedules,
                byte_schedule_pairs=schedules*65536, states_after_each_bit=joins,
                cut_states=len(cuts), ready_states=len(retry), abort_public_samples=ranges(aborts),
                drive_public_offset=ranges(tx_times), setup_min=min(setup), raw_sample=ranges(rx_times),
                release_public_offset=ranges(releases))
