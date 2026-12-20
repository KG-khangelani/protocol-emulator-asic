# SPDX-License-Identifier: Apache-2.0
"""Keep the existing four-pin raw observer and change its wiring and graph assertions for B1."""
from __future__ import annotations

from experiments.resident_io.traces import check
from experiments.timed_choice import probes
from experiments.timed_rows import assembler, rtl


def source():
    raw = probes.SOURCE.read_text(encoding="ascii")
    observer = raw[raw.index("    // Meaning"):raw.index("`ifdef INDUCTION")]
    observer = observer.replace("        started <= 1;\n", "")
    i = raw.index("        case (tick)", raw.index("`ifdef INDUCTION"))
    sync = raw[i:raw.index("        if (tick >= 626)", i)]
    check(observer.count("seen[") > 8 and sync.count("assert (seen[") == 9, "missing probe assertion")
    return ("""/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none
`include "m1_input_sync.v"
module coincidence(input wire clk, input wire [7:0] raw, tx0, tx1);
    wire [7:0] pins;
    reg [9:0] tick = 0;
    reg [8:0] seen;
    `include "core.svh"
    m1_input_sync sync (.clk(clk), .rst_n(started), .async_in(raw), .sampled_in(pins));
"""+observer+"""`ifdef INDUCTION
    always @(posedge clk) if (started) begin
        assert (tick < 630);
"""+sync+"""        if (tick >= 626) begin
            assert (pc == (tick == 626 ? (accept ? 22 : 21) : tick == 627 ? 23 : 24));
            assert (tick == 629 ? state == 1 && left == 1 : state == 0);
        end else begin
            `include "nodes.vh"
        end
    end
`endif
endmodule
`default_nettype wire
""").encode("ascii")


def include(program):
    # The earlier prefix enumerator looks only at bits 23..16 (no) and
    # bits 15..8 (yes). Translate destinations for that observer alone.
    raw = [int(v, 16) for v in program.image["words"]]
    projection = [f"{(w & 0xff0000) | ((w >> 24) << 8):08x}" for w in raw]
    peer = program._replace(image=dict(words=projection))
    from .verification import HERE
    check((HERE / "coincidence.sv").read_bytes() == source(), "changed raw probe monitor")
    return {"m1_input_sync.v": rtl.sources()["m1_input_sync.v"], "nodes.vh": probes.nodes(peer)}


def wrong(program):
    needle = "q0: AT pin=0 clocks=4 "
    check(program.text.count(needle) == 1, "first observation moved")
    return assembler.assemble(program.text.replace(needle, "q0: AT pin=1 clocks=4 "))
