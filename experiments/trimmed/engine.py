# SPDX-License-Identifier: Apache-2.0
"""Remove constant state from the two decoder-only engines in disposable copies."""
from __future__ import annotations

from experiments.four_op import route
from experiments.isa_pareto.run_pareto import replace_once
from experiments.resident_io.traces import check

KEYS = ("four", "split5")


def engine(key):
    """Keep the combinational logic and status widths of the exact reference."""
    check(key in KEYS, "expected four or split5")
    source = route.engine(key).decode("ascii")
    for name, width in (("loop_active", 1), ("loop_start", 8), ("loop_end", 8),
                        ("loop_remaining", 8), ("shift_period", 16)):
        decl = name if width == 1 else f"[{width-1}:0] {name}"
        wire = f"    wire {decl} = {width}'d0;"
        update = ""
        if name == "shift_period" and key == "split5":
            # Delayed SAMPLE needs the low bit during a wait, including enable stalls.
            wire = "    reg delayed_sample;\n    wire [15:0] shift_period = {15'd0, delayed_sample};"
            update = "        delayed_sample <= shift_period_next[0];\n"
        source = replace_once(source, f"    reg {decl};", wire, key)
        source = replace_once(source, f"        {name} <= {name}_next;\n", update, key)
    return source.encode("ascii")
