# SPDX-License-Identifier: Apache-2.0
"""Characterize the unchanged 0x22 host-restart boundary, not v2 RTL."""
import json

from experiments.event_program.host_restart_probe import FIXTURES, HERE, TX0_WRITE, check
from experiments.scientific_workloads.sim_bridge import cross_verify_raw_words, driven_high_runs
from tools.event_program import compile_program
from tools.od128_sim import HALTED


def measure(name, idle_before_write=0):
    template, widths, input_mask = FIXTURES[name]
    initial = [item for item in template if item[1] < 30]
    first_pin, first_start, _ = initial[0]
    service_edge = max(end for _, _, end in initial) + 1 + idle_before_write
    spec = json.loads((HERE / f"{name}.json").read_bytes())
    _, image, _ = compile_program(spec)
    offsets = range(1, 11)
    make_scenario = lambda label, pulses, service: {
        "name": label, "stimulus": [
            {"pin": pin, "start_edge": start, "end_edge": end}
            for pin, start, end in pulses
        ], "max_edges": 96, "stop_after_terminal": 0, "ui_in_by_edge": service,
    }
    scenarios = [make_scenario("single_event", initial, {}), make_scenario("no_second_event", initial, {str(service_edge): TX0_WRITE})]
    for pulse_width in (1, 2, 5):
        for offset in offsets:
            start = service_edge + offset
            secondary = [(first_pin, start, start + pulse_width)]
            secondary.extend((pin, start + a - first_start, start + b - first_start)
                             for pin, a, b in initial[1:])
            scenarios.append(make_scenario(f"w{pulse_width}-d{offset}", initial + secondary,
                                           {str(service_edge): TX0_WRITE}))
    parity = cross_verify_raw_words(image["words"], scenarios)
    check(parity["all_bit_exact"], f"{name}: Python/Node diverged")
    traces = {pair["python"]["name"]: pair["python"]["trace"] for pair in parity["paired_scenarios"]}
    baseline = traces.pop("single_event")
    first_halt = next(row["edge"] for row in baseline if row["state"] == HALTED)
    check(first_halt < service_edge, f"{name}: write before first HALT")
    output_pins = sum(1 << pin for pin in spec["outputs"].values())
    reference = {pin: driven_high_runs(baseline, pin) for pin in widths}
    check(all(len(runs) == 1 and runs[0][1] == widths[pin] for pin, runs in reference.items()),
          f"{name}: invalid single-event control")
    control = traces.pop("no_second_event")
    no_event = {pin: driven_high_runs(control, pin)[1:] for pin in widths}
    result = {}
    for key, trace in traces.items():
        width, offset = (int(token[1:]) for token in key.split("-"))
        start = service_edge + offset
        check(not any(row["oe"] & (input_mask | ~output_pins) for row in trace),
              f"{name}/{key}: unexpected drive")
        check(trace[service_edge - 1]["oe"] == 0, f"{name}/{key}: drove during loader write")
        observed = {pin: driven_high_runs(trace, pin) for pin in widths}
        check(all(runs[:1] == reference[pin] for pin, runs in observed.items()),
              f"{name}/{key}: first event changed")
        expected = {pin: runs + [(runs[0][0] + start - first_start, widths[pin])]
                    for pin, runs in reference.items()}
        timing = "exact" if observed == expected else ("missed" if observed == reference else "changed")
        result.setdefault(width, {})[offset] = [timing, observed]
    return {"service_edge": service_edge, "first_halt_edge": first_halt,
            "first_event_edge": first_start, "no_second_event_expected_output_runs_after_first": no_event, "scenarios": result}


def main():
    print(json.dumps({
        "provenance": "PYTHON_NODE_BIT_EXACT_DIGITAL_MODEL",
        "workloads": {name: [measure(name, delay) for delay in range(3)] for name in FIXTURES},
    }, indent=2))


if __name__ == "__main__":
    main()
