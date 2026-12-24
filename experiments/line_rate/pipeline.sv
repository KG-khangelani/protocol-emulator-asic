// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// Fixed service, actual two flip-flop input synchronization and unrestricted
// noise on unused pins. A delayed feedback control must produce a wrong bit.
module pipeline(input wire clk, input wire [7:0] other, input wire [7:0] tx1);
    reg started = 0;
    reg [31:0] instruction;
    reg [9:0] tick = 0;
    (* anyconst *) reg [7:0] tx0;
    wire [7:0] pc, value, oe, sampled;
    wire [1:0] state;
    `include "image.vh"
    wire scratch = (oe[1] ? value[1] : 1'b0);
    reg previous = 0;
`ifdef DELAYED
    wire observed = previous;
`else
    wire observed = scratch;
`endif
    wire [7:0] pads = {other[7:2], observed, other[0]};
    m1_input_sync sync(.clk(clk),.rst_n(started),.async_in(pads),.sampled_in(sampled));
    m1_engine dut(
        .clk(clk),.rst_n(started),.ena(1'b1),.sampled_inputs(sampled),
        .instruction(instruction),.instruction_valid(pc < Length),
        .tx_payload(tx0),.tx_payload_alt(tx1),.pc(pc),.state(state),
        .gpio_value(value),.gpio_oe(oe)
    );

    // Output at time t is the value following enabled edge t. This
    // observer sees the previous update, before the next nonblocking write.
    wire [9:0] t = tick-1'b1;
`ifdef ETHERNET
    localparam integer Body = 385, Release = 433;
    wire [9:0] cell_idx = (t-1)/6;
    wire complement = ((t-1)%6 >= 3);
    wire bit_value = t < Body ? (cell_idx[0] == 0 || cell_idx == 63)
                              : tx0[(t-Body)/6];
    wire expected = t < 1 ? 0 : !bit_value ^ complement;
    wire owns = t >= 1 && t < Release;
    wire prepared = tx0[t >= Body+37 ? 7 : (t+5-Body)/6];
`else
    localparam integer Body = 24, Release = 75;
    wire bit_value = t < Body ? (t < 18) : tx0[7-(t-Body)/6];
    wire expected = t >= 12 && t < 72 && (bit_value ^ ((t%6) >= 3));
    wire owns = t < Release;
    wire prepared = tx0[t >= Body+37 ? 0 : 7-(t+5-Body)/6];
`endif
    wire preparing = t >= Body-5 && t < Release;
    wire [7:0] want_oe = {6'd0, preparing, owns};
    wire [7:0] want_value = {6'd0, preparing && prepared, owns && expected};
    always @(posedge clk) begin
        started <= 1;
        previous <= scratch;
        if (started) begin
            tick <= tick+1;
            if (tick != 0) begin
                assert (oe == want_oe && value == want_value && pc < Length &&
                        state != 3 && (state == 2) == (t >= Release+1));
            end
        end
    end
endmodule
`default_nettype wire
