/* SPDX-License-Identifier: Apache-2.0 */
// Reset the engine once. Run continuously with the exact assembled ROM.
// The pin vector here represents the output of the two synchronizer stages.
reg started = 0;
wire [7:0] pc, value, oe, scratch, rx_byte;
wire [1:0] state;
wire [15:0] left;
wire write;
reg [31:0] instruction;
`include "image.vh"
m1_engine dut (
    .clk(clk), .rst_n(started), .ena(1'b1),
    .sampled_inputs(pins), .instruction(instruction), .instruction_valid(pc < Length),
    .tx_payload(tx0), .tx_payload_alt(tx1),
    .pc(pc), .state(state), .wait_left(left), .gpio_value(value), .gpio_oe(oe),
    .scratch(scratch), .shift_result_write(write), .shift_result_data(rx_byte)
);
always @(posedge clk) begin
    started <= 1;
    if (started) begin
        assert (pc < Length && state != 3);
        assert ((state == 1) == (left != 0));
        assert (!(|(value & ~oe)));
    end
end
