/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none
// Arbitrary inputs after one common reset. A B1 TAKE with bit zero clear
// is the reference for both TAKE and STAGE. All other raw rows are identical.
module compatible(
    input wire clk, rst_n, ena, valid,
    input wire [31:0] insn,
    input wire [7:0] sampled, tx0, tx1
);
    reg first = 1;
    wire [31:0] normalized = insn[12:8] == 5'h1b ? insn & 32'hfffffffe : insn;
    wire [7:0] pc1, next1, value1, oe1, scratch1, rx1;
    wire [7:0] pc2, next2, value2, oe2, scratch2, rx2;
    wire [1:0] state1, state2;
    wire [15:0] left1, left2;
    wire write1, write2, stage;

    reference_b1 base(
        .clk(clk), .rst_n(rst_n), .ena(ena), .instruction(normalized), .instruction_valid(valid),
        .sampled_inputs(sampled), .tx_payload(tx0), .tx_payload_alt(tx1),
        .pc(pc1), .prefetch_pc(next1), .state(state1), .wait_left(left1),
        .gpio_value(value1), .gpio_oe(oe1), .scratch(scratch1),
        .shift_result_write(write1), .shift_result_data(rx1)
    );
    m1_engine candidate(
        .clk(clk), .rst_n(rst_n), .ena(ena), .instruction(insn), .instruction_valid(valid),
        .sampled_inputs(sampled), .tx_payload(tx0), .tx_payload_alt(tx1),
        .pc(pc2), .prefetch_pc(next2), .state(state2), .wait_left(left2),
        .gpio_value(value2), .gpio_oe(oe2), .scratch(scratch2),
        .stage_write(stage), .shift_result_write(write2), .shift_result_data(rx2)
    );

    always @(posedge clk) begin
        if (first) assume (!rst_n);
        first <= 0;
        if (!first) begin
            assert ({pc1,state1,left1,value1,oe1,scratch1} ==
                    {pc2,state2,left2,value2,oe2,scratch2});
            assert (next1 == next2 && write1 == write2);
            if (write1) assert (rx1 == rx2);
        end
        assert (stage == (rst_n && ena && valid && state2 < 2 && (insn & 32'h1f01) == 32'h1b01));
    end
endmodule
`default_nettype wire
