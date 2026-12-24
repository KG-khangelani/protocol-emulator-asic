# SPDX-License-Identifier: Apache-2.0
"""Black-box event oracles. Times are zero-based external sample indices."""
from __future__ import annotations

from tools.event_program import compile_program
from .firmware import event_profile
from .traces import Pins, Trace, check, check_pulses


def detector_input(edges, events):
    """Each event specifies the start, ready width and optional ACK offset."""
    pins = bytearray(edges)
    for start, width, ack in events:
        for t in range(start, start + width):
            pins[t] |= 1
        if ack is not None:
            for t in range(start + ack, start + ack + 6):
                pins[t] |= 2
    return pins


def response(t, ack=6):
    # Rising input is actionable at +2. Strobes begin on the next clock.
    # ACK samples correspond to external ticks 9..14 inclusive.
    pulses = [(t + 3, 7, 16)]
    if ack is None or ack > 14 or ack + 6 <= 9:
        return pulses + [(t + 17, 3, 64)]
    return pulses + [(t + max(9, ack) + 3, 2, 32)]


def run_events(trace: Trace, images: dict) -> dict:
    detector, feed = images["detector"], images["feed"]
    first = (0, 5, 6)
    quiet_cost = trace.load("no_event", detector)
    check_pulses(trace.run([0] * 100), [])

    # Sweep both sides of the two-low guard. A pulse coincident with
    # the *second* test is a malformed one-tick gap, hence a quiet HALT.
    gaps = {}
    for width in (1, 2, 5):
        accepted, short, ignored = [], [], []
        for gap in range(1, 41):
            trace.load(f"detector-{width}-{gap}", detector)
            rows = trace.run(detector_input(72, [first, (gap, width, 6)]))
            expected = response(0)
            if gap >= 15:
                expected += response(gap)
                accepted.append(gap)
            elif gap == 14:
                short.append(gap)
            else:
                ignored.append(gap)
            check_pulses(rows, expected, halt=17 if gap == 14 else None)
        gaps[str(width)] = dict(first_accepted=min(accepted), accepted=len(accepted),
                                short_guard_halt=short, busy_or_merged=len(ignored))

    for ack in (None, 8, 9, 10, 11, 12, 13, 14, 15):
        trace.load(f"ack-{ack}", detector)
        pins = detector_input(64, [(0, 5, ack), (28, 1, 6)])
        check_pulses(trace.run(pins), response(0, ack) + response(28))

    trace.load("held_across_16_bit_timeout", detector)
    pins = detector_input(65640, [(0, 65600, 6), (65602, 1, 6)])
    check_pulses(trace.run(pins), response(0) + response(65602))

    trace.load("reset_mid_exposure", detector)
    check_pulses(trace.run([1] * 7), [(3, 4, 16)])
    for t in range(5):
        check(trace.edge(1, reset=t == 0) == Pins(0, 0, 0), "reset did not erase readiness")

    trace.load("detector_stream", detector)
    burst = [(i * 24, 1 + i % 5, (6, 14, None)[i % 3]) for i in range(300)]
    check_pulses(trace.run(detector_input(24 * len(burst), burst)),
                 [pulse for start, _, ack in burst for pulse in response(start, ack)])

    trace.load("feed_windows", feed)
    stream = bytearray(300 * 24 + 128)
    pulses = []
    for i in range(300):
        start = i * 24
        stream[start] = 1
        if i % 3 == 0:
            stream[start + 1] = 4
            stream[start + 6] = 8  # primary has already won
            pulses.append((start + 4, 1, 16))
        elif i % 3 == 1:
            stream[start + 6] = 8
            pulses.append((start + 9, 2, 32))
        else:
            pulses.append((start + 12, 4, 64))
    stream[-90] = 12  # both candidates, no window
    check_pulses(trace.run(stream), pulses)

    # Same initial signal and same one-shot firmware as E0070. One TX
    # write after HALT deliberately owns the bus for that step alone.
    _, single, _ = compile_program(event_profile("detector"))
    old_cost = trace.load("unserviced", single)
    check_pulses(trace.run(detector_input(64, [first, (32, 1, 6)])), response(0), halt=15)
    serviced = []
    write = 18
    for delay in range(11):
        trace.load(f"serviced-{delay}", single)
        signal = detector_input(64, [first] + ([(write+delay, 1, 6)] if delay else []))
        check_pulses(trace.run(signal[:write]), response(0), halt=15)
        check(trace.edge(ui=0xe1) == Pins(32, 0, 0), "restart failed to release pins")
        rows = trace.run(signal[write+1:])
        if 1 <= delay <= 7:
            check_pulses(rows, response(delay-1), halt=delay+14)
            serviced.append(delay)
        else:
            check_pulses(rows, [], halt=9)

    return dict(single_load_edges=old_cost, resident_load_edges=quiet_cost,
                host_write_edge=write, host_exact_offsets=serviced,
                no_service_single_shot_responses=1, detector_sweep=gaps,
                held_ticks=65600, detector_stream=len(burst), feed_windows=len(pulses),
                last_ack_offset=14, first_late_ack_offset=15)
