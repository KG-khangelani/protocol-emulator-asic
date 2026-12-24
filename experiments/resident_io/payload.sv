// SPDX-License-Identifier: Apache-2.0
// Two copies of the archived E0072 GPIO-only engine. Programs (including
// malformed ones) and sampled inputs are shared. TX slots differ freely.
`default_nettype none
module gpio_copy (
    input wire clk, reset_n, enable, valid,
    input wire [31:0] word,
    input wire [7:0] inputs,
    input wire [15:0] slots,
    output wire [81:0] observation,
    output wire serial
);
    wire [7:0] pc, value, oe, failure, first, last, remaining;
    wire [1:0] state;
    wire [15:0] wait_left, period;
    wire [2:0] pin;
    wire waiting, level, jump, skip, loop, shifting, write;
    m1_engine dut (
        .clk(clk), .rst_n(reset_n), .ena(enable), .instruction(word),
        .instruction_valid(valid), .sampled_inputs(inputs),
        .tx_payload(slots[7:0]), .tx_payload_alt(slots[15:8]),
        .pc(pc), .state(state), .gpio_value(value), .gpio_oe(oe),
        .wait_left(wait_left), .wait_is_input_status(waiting), .wait_pin_status(pin),
        .wait_level_status(level), .wait_timeout_skip_status(skip),
        .wait_timeout_jump(jump), .wait_failure_pc(failure),
        .loop_active_status(loop), .loop_remaining_status(remaining),
        .loop_start_status(first), .loop_end_status(last),
        .shift_result_write(write), .shift_active_status(shifting),
        .shift_period_status(period)
    );
    assign serial = write || shifting || (period != 0);
    assign observation = {pc, state, value, oe, wait_left, waiting, pin, level,
                          skip, jump, failure, loop, remaining, first, last};
endmodule

module payload(
    input wire clk, enable, valid,
    input wire [31:0] word,
    input wire [7:0] inputs,
    input wire [15:0] a, b
);
    reg started = 0;
    wire [81:0] left, right;
    wire serial_a, serial_b;
    gpio_copy lhs(clk, started, enable, valid, word, inputs, a, left, serial_a);
    gpio_copy rhs(clk, started, enable, valid, word, inputs, b, right, serial_b);
    always @(posedge clk) begin
        started <= 1;
        if (started) begin
`ifdef CONTROL
            // A production counterexample must actually reach the output pins.
            assert (left[71:56] == right[71:56]);
`else
            assert (left == right);
            assert (!serial_a && !serial_b);
`endif
        end
    end
endmodule
`default_nettype wire
