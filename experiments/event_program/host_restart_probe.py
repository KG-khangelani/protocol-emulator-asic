# SPDX-License-Identifier: Apache-2.0
"""Check two host-service epochs on unchanged 0x22 in Python and Node."""
from __future__ import annotations

import json
from pathlib import Path

from experiments.scientific_workloads.sim_bridge import (
    cross_verify_raw_words,
    driven_high_runs,
)
from tools.event_program import compile_program
from tools.od128_sim import HALTED

HERE = Path(__file__).resolve().parent
RESTART_EDGE = 30
TX0_WRITE = 0xE1
FIXTURES = {
    "detector": ([(0, 1, 6), (1, 7, 18), (0, 33, 38), (1, 39, 50)],
                 {4: 7, 5: 2}, 0x03),
    "feed_fixture": ([(2, 1, 6), (2, 33, 38)], {4: 1}, 0x0C),
}


def check(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def measure(name, pulses, widths, input_mask):
    spec = json.loads((HERE / f"{name}.json").read_bytes())
    _, image, cost = compile_program(spec)
    spec_inputs = [
        {"pin": pin, "start_edge": start, "end_edge": end}
        for pin, start, end in pulses
    ]
    scenarios = [
        {"name": label, "stimulus": spec_inputs, "max_edges": 64,
         "stop_after_terminal": 0, "ui_in_by_edge": schedule}
        for label, schedule in (
            ("no_host_service", {}),
            ("tx0_write_restart", {str(RESTART_EDGE): TX0_WRITE}),
        )
    ]
    parity = cross_verify_raw_words(image["words"], scenarios)
    check(parity["all_bit_exact"], f"{name}: Python/Node trace divergence")
    check(len(parity["paired_scenarios"]) == len(scenarios), "missing comparison")
    results = {}
    for pair in parity["paired_scenarios"]:
        run = pair["python"]
        trace = run["trace"]
        restart = run["name"] == "tx0_write_restart"
        first_halt = next(row["edge"] for row in trace if row["state"] == HALTED)
        check(first_halt < RESTART_EDGE, f"{name}: restarted before HALT")
        check(all(row["oe"] == 0 for row in trace[first_halt-1:RESTART_EDGE+2]),
              f"{name}: output driven during HALT, loader write or quiet guard")
        check(not any(row["oe"] & input_mask for row in trace),
              f"{name}: driven input pad")
        expected_oe = sum(1 << pin for pin in widths)
        check(not any(row["oe"] & ~expected_oe for row in trace),
              f"{name}: unexpected output pad driven")
        output_runs = {str(pin): driven_high_runs(trace, pin) for pin in widths}
        for pin, width in widths.items():
            runs = output_runs[str(pin)]
            check([w for _, w in runs] == [width] * (2 if restart else 1),
                  f"{name}: pin {pin}, unexpected pulses {runs}")
            check(runs[0][0] < RESTART_EDGE, f"{name}: missing first event")
            if restart:
                check(runs[1][0] >= 33, f"{name}: premature second output")
        check(trace[RESTART_EDGE-1]["status"] & 0x20, f"{name}: program not ready")
        check(trace[-1]["state"] == HALTED and trace[-1]["oe"] == 0,
              f"{name}: unsafe terminal state")
        results[run["name"]] = {
            "load_edges": run["load_edges"], "runtime_edges": len(trace),
            "first_halt_edge": first_halt, "output_runs": output_runs,
            "trace_sha256": run["trace_sha256"],
        }
    return {
        "fixture": name, "execution_bound_edges": cost["max_accepted_edges_to_halt"],
        "binary_sha256": cost["binary_sha256"], "results": results,
    }


def main():
    print(json.dumps({
        "status": "PASS_V1_HOST_RESTART_MODEL_SIMULATION",
        "interface_id": "0x22",
        "host_write_edges_per_restart": 1,
        "quiet_runtime_edges_before_next_stimulus": 2,
        "provenance": "MODEL_SIMULATION",
        "fixtures": [measure(name, *plan) for name, plan in FIXTURES.items()],
    }, indent=2))


if __name__ == "__main__":
    main()
