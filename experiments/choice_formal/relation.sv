/* SPDX-License-Identifier: Apache-2.0 */
module relation (
    input wire clk, input wire rst_n, input wire ena,
    input wire [31:0] instruction, input wire instruction_valid,
    input wire [7:0] sampled_inputs, input wire [7:0] tx_payload,
    input wire [7:0] tx_payload_alt
);
    wire [127:0] old_q, new_q, old_d, new_d;
    wire [135:0] old_ports, new_ports;
    wire [1:0] new_state;
    wire tags, pending;
    a2_engine a2 (
        .clk(clk), .rst_n(rst_n), .ena(ena), .instruction(instruction),
        .instruction_valid(instruction_valid), .sampled_inputs(sampled_inputs),
        .tx_payload(tx_payload), .tx_payload_alt(tx_payload_alt),
        .f_q(old_q), .f_d(old_d), .f_ports(old_ports)
    );
    a3_engine a3 (
        .clk(clk), .rst_n(rst_n), .ena(ena), .instruction(instruction),
        .instruction_valid(instruction_valid), .sampled_inputs(sampled_inputs),
        .tx_payload(tx_payload), .tx_payload_alt(tx_payload_alt), .state(new_state),
        .f_q(new_q), .f_d(new_d), .f_ports(new_ports), .f_tags(tags), .f_pending(pending)
    );
    wire issue = rst_n && ena && instruction_valid && new_state == 0 &&
                 (instruction & 32'hc3000000) == 32'hc3000000;
    reg aligned = 0;
    always @(posedge clk) begin
        if (!rst_n) aligned <= 1;
        else if (issue) aligned <= 0;
    end

    // No restricted instruction stream. The first sampled reset establishes
    // the relation and only enabled, valid issues can break it.
    always @* begin
        if (!rst_n) assert (old_d == 0 && new_d == 0);
        if (aligned) begin
            assert (old_q == new_q);
            assert (!tags);
        end
        // Includes arbitrary equal initial register values at step zero.
        if (old_q == new_q && !issue && !pending) begin
            assert (old_d == new_d);
            assert (old_ports == new_ports);
        end
    end
endmodule
