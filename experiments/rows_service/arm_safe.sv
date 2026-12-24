/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none
module arm_safe(input wire clk, input wire [7:0] tx0, tx1, external);
`ifdef DIRECTED
    // Serial zero, wait six clocks, select. For the second cover, start
    // with a rising pulse and hold it from the SEND clock onwards.
    reg [8:0] index = 0;
    (* anyconst *) reg deselect;
    wire [7:0] pins = {index < 6 || index >= 166, 4'd0, index < 188 || (deselect && index >= 195),
                       1'b0, !deselect && index >= 190};
`else
    wire [7:0] pins = external;
`endif
    `include "core.svh"
    reg [1:0] high = 0;
    reg [5:0] stationary = 0;
    reg level;
    always @(posedge clk) if (started) begin
        assert (state < 2 && !(|(oe & 8'h87)));
        high <= {high[0],pins[2]};
        level <= pins[0];
        if (pins[2]) stationary <= 0;
        else if (stationary == 0 || level != pins[0]) stationary <= 1;
        else if (stationary < 40) stationary <= stationary+1;
        if (stationary >= `LIMIT) assert (!oe[3]);
`ifdef DIRECTED
        index <= index+1;
        cover (deselect && &high && oe[3]);
        cover (!deselect && stationary == 19 && oe[3]);
`else
        if (state == 1) begin
            assert (instruction[12:11] != 3);
            if (instruction[12:11] == 2) assert (left <= instruction[3:0]);
            else if (!instruction[9]) assert (left <= instruction[8:0]);
        end
        if (oe[3]) begin
            assert ((pc >= 151 && pc <= 193 && pc != 152) ||
                    (pc >= 196 && pc <= 240 && pc != 197) || pc == 244);
            if (state == 1) begin
`ifdef FALL_ONLY
                assert (left <= 25 && (instruction[12:11] == 1 || instruction[12:11] == 2));
`else
                assert (instruction[12:11] == 2 && left <= 13);
`endif
            end
        end
`endif
    end
    reg three = 0, four = 0;
    always @(posedge clk) if (started) begin
        three <= &high && pins[2];
        four <= three && pins[2];
`ifdef FALL_ONLY
        if (four) assert (!oe[3]);
`else
        if (three) assert (!oe[3]);
`endif
    end
endmodule
`default_nettype wire
