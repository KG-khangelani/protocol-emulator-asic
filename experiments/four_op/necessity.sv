// SPDX-License-Identifier: Apache-2.0
// Prove each excluded class group prevents one required observation.
// Only the instruction alphabet is restricted. Even a time-varying stream
// of input-independent words would have to satisfy the same conditions.
`default_nettype none
module necessity (
    input wire clk, enable, valid,
    input wire [31:0] word,
    input wire [15:0] tx,
    input wire [7:0] pins, other
);
    reg started = 0;
    reg executed = 0;
    reg initialized = 0;
    wire [1:0] state;
    wire [7:0] oe;
    wire write;
    wire [15:0] period;
    m1_engine core (
        .clk(clk), .rst_n(started), .ena(enable), .instruction(word), .instruction_valid(valid),
        .tx_payload(tx[7:0]), .tx_payload_alt(tx[15:8]), .sampled_inputs(pins),
        .state(state), .gpio_oe(oe), .shift_result_write(write), .shift_period_status(period)
    );
    always @(posedge clk) begin
        started <= 1;
        if (started) begin
            initialized <= !executed && enable;
            executed <= executed || enable;
        end
`ifdef NO_HALT
`ifndef CONTROL
        assume (word != 32'h80000000);
`endif
        if (started) assert (state != 2);
`elsif NO_SET_DRIVE
`ifndef CONTROL
        assume (word[31:30] != 2'b00);
        assume (!(word[31:29] == 3'b101 && !word[21] && word[20:19] == 2'b01));
        if (started && !executed) assert (oe == 0 && state == 0);
`endif
        // A first enabled step cannot turn on two pins at once.
        if (initialized) assert ((oe & (oe - 8'd1)) == 0);
`elsif NO_RECEIVE
`ifndef CONTROL
        assume (word[31:29] != 3'b101 || (!word[21] && word[20:19] == 2'b01));
`endif
        if (started) begin
            assert (!write);
`ifndef CONTROL
            assert (period == 0);
`endif
        end
`endif
    end
endmodule
`default_nettype wire
