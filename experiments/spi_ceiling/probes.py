# SPDX-License-Identifier: Apache-2.0
"""Independent half-width sweeps, completion freshness and reachable deadlines."""
from experiments.resident_io.traces import check
from experiments.spi_window import public


def stationary(bench, safety):
    """Find the shortest public prefix realizing each worst-case stationary halt."""
    g = bench.g
    idle = g.run([4]*7)
    paths = {idle: ()}
    queue = [idle]
    for i in queue:
        for x in (0, 1, 4, 5):
            j = g.advance(i, x)
            if j not in paths:
                paths[j] = (*paths[i], x)
                queue.append(j)
    probes = []
    for level in (0, 1):
        bound = safety["stationary_"+str(level)]["halt"]
        prefix = next(paths[i] for i in queue if not g.nodes[g.run([level]*(bound-1), i)].halt)
        check(not prefix or prefix[-1] != level, "early stationary start")
        wire = [*prefix]+[level]*116
        rows, _, _ = bench.case(f"stationary-{level}", wire)
        for start in range(len(prefix), len(wire)):
            if rows[start].halted:
                break
        halt = start+1-len(prefix)
        check(halt == bound+2 and all(p.halted and p.value == 32 and p.oe == 48 for p in rows[start:]),
              "stationary bound not witnessed")
        probes.append(dict(level=level, prefix=list(prefix), halt_public=halt))
    return probes


def reboot(g):
    """Reconcile the graph's idle prefix with raw and disabled clock priming."""
    nodes = [g.run([4]*n) for n in (5, 7)]
    for i in range(1, 8):
        n = g.nodes[g.run([4]*i)]
        check(n.display == n.sent == n.taken == n.marker == 0 and not n.halt, "bad initial state")
    join = {g.advance(i, 0) for i in nodes}
    check(len(join) == 1, "startup mismatch")
    return dict(idle_states=nodes, selected=join.pop())


def sample(image, g, safety, maximum):
    bench = public.Public(image, g)
    history = public.suite(bench)
    check(history["fixed_ticks_delivered"] == list(range(7, 69)) and history["uneven"] == "delivered",
          "lost historical case")
    mixed = public.successful(bench, 7, maximum)
    sweep = {}
    for width in [6, *range(69, 90)]:
        widths = (width,)*16
        rows, rx, flag = bench.case("outside-"+str(width), public.frame(public.RX, widths))
        result = public.judge(rows, widths, public.RX, rx, flag)
        check(result == ("miso_aperture" if width == 6 else "delivered" if width <= maximum else "stall"),
              ("boundary", width, result))
        sweep[str(width)] = result
    cuts = [public.cut(bench, w, 16*w) for w in (66, maximum)]
    check(all(r["retry"] == "delivered" and r["release"] <= 6 and r["rx"] == 0x96
              and not r["early_done"] and not r["early_halt"] for r in cuts), "stale retry")
    witnesses = stationary(bench, safety)
    return bench.trace, dict(historical=history, mixed=mixed, other_widths=sweep, cuts=cuts,
                             stationary=witnesses)
