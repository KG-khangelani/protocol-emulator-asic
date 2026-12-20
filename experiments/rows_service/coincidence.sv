/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none
`include "m1_input_sync.v"
module coincidence(input wire clk, input wire [7:0] raw, tx0, tx1);
    wire [7:0] pins;
    reg [9:0] tick = 0;
    reg [8:0] seen;
    `include "core.svh"
    m1_input_sync sync (.clk(clk), .rst_n(started), .async_in(raw), .sampled_in(pins));
    // Meaning of this particular program, written without its decision graph.
    wire ab = (seen[0] && seen[2]) || (seen[0] && seen[3]) || (seen[2] && seen[3]);
    wire de = (seen[4] && seen[5]) || (seen[4] && seen[6]) || (seen[5] && seen[6]);
    wire accept = ab && de && !(seen[1] || seen[7] || seen[8]);
    wire [7:0] expected = tick != 627 ? 0 : accept ? 32 : 16;
    reg previous_accept = 0;
    always @(posedge clk) begin
        if (started) begin
            tick <= tick == 629 ? 0 : tick+1'b1;
            case (tick)
                1:   seen[0] <= raw[0];
                3:   seen[1] <= raw[3];
                13:  seen[2] <= raw[1];
                25:  seen[3] <= raw[2];
                73:  seen[4] <= raw[0];
                585: seen[5] <= raw[1];
                617: seen[6] <= raw[2];
                621: seen[7] <= raw[3];
                623: seen[8] <= raw[0];
            endcase
            assert (value == expected && oe == expected);
            assert (pc < Length && state < 2 && !write);
            if (tick == 627) begin
                previous_accept <= accept;
                cover (value == 32);
                cover (previous_accept && value == 16);
            end
        end
    end

`ifdef INDUCTION
    always @(posedge clk) if (started) begin
        assert (tick < 630);
        case (tick)
            3:   assert (seen[0] == pins[0]);
            5:   assert (seen[1] == pins[3]);
            15:  assert (seen[2] == pins[1]);
            27:  assert (seen[3] == pins[2]);
            75:  assert (seen[4] == pins[0]);
            587: assert (seen[5] == pins[1]);
            619: assert (seen[6] == pins[2]);
            623: assert (seen[7] == pins[3]);
            625: assert (seen[8] == pins[0]);
        endcase
        if (tick >= 626) begin
            assert (pc == (tick == 626 ? (accept ? 22 : 21) : tick == 627 ? 23 : 24));
            assert (tick == 629 ? state == 1 && left == 1 : state == 0);
        end else begin
            `include "nodes.vh"
        end
    end
`endif
endmodule
`default_nettype wire
