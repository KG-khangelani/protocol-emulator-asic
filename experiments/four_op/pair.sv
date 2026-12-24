// SPDX-License-Identifier: Apache-2.0
// Left and right are named by the SBY job. Internal state is observed
// only to strengthen induction. Ignore data when the write strobe is low.
`default_nettype none
module probe #(parameter integer Side=0) (
    input wire clk, rst_n, ena, valid,
    input wire [31:0] instruction,
    input wire [15:0] payload,
    input wire [7:0] pins,
    output wire [119:0] control,
    output wire [7:0] received, data, next_pc,
    output wire write, waiting, loop, phase, prepared,
    output wire [15:0] period
);
    wire [7:0] pc, value, oe, failure, first, last, remaining, outgoing;
    wire [1:0] state;
    wire [15:0] left;
    wire [2:0] pin, bits, tx, rx;
    wire level, jump, skip, shifting, msb, slot;
`define PORTS \
    .clk(clk), .rst_n(rst_n), .ena(ena), .instruction(instruction), \
    .instruction_valid(valid), .sampled_inputs(pins), .tx_payload(payload[7:0]), \
    .tx_payload_alt(payload[15:8]), .pc(pc), .prefetch_pc(next_pc), .state(state), \
    .gpio_value(value), .gpio_oe(oe), .wait_left(left), .wait_is_input_status(waiting), \
    .wait_pin_status(pin), .wait_level_status(level), .wait_timeout_skip_status(skip), \
    .wait_timeout_jump(jump), .wait_failure_pc(failure), .loop_active_status(loop), \
    .loop_remaining_status(remaining), .loop_start_status(first), .loop_end_status(last), \
    .shift_active_status(shifting), .shift_bits_done_status(bits), .shift_period_status(period), \
    .shift_msb_first_status(msb), .shift_tx_pin_status(tx), .shift_rx_pin_status(rx), \
    .shift_tx_data_status(outgoing), .shift_rx_data_status(received), .shift_tx_slot_status(slot), \
    .phase_active(phase), .phase_prepared(prepared), .shift_result_write(write), .shift_result_data(data)
    generate
        if (Side == 0) begin : lhs
            m1_engine dut (`PORTS);
        end else begin : rhs
`ifdef PROJECTION
            reduced_engine dut (`PORTS);
`else
            m1_engine dut (`PORTS);
`endif
        end
    endgenerate
`undef PORTS
    assign control = {pc, state, value, oe, left, waiting, pin, level, skip, jump,
                      failure, loop, remaining, first, last, shifting, bits, msb,
                      tx, rx, outgoing, period, slot, phase, prepared};
endmodule

module pair (
    input wire clk, enable, valid, rst_n,
    input wire [31:0] word,
    input wire [15:0] tx,
    input wire [7:0] pins, other
);
    reg started = 0;
    wire [119:0] a, b;
    wire [7:0] rx_a, rx_b, data_a, data_b, next_a, next_b;
    wire write_a, wait_a, loop_a, phase_a, prepared_a;
    wire write_b, wait_b, loop_b, phase_b, prepared_b;
    wire [15:0] period_a, period_b;
`ifdef PROJECTION
    // Every unsupported word on the reduced side is presented to
    // production as a known invalid instruction, including reserved encodings.
    wire keep = word[31:30] == 2'b00 || word[31:30] == 2'b11 ||
                word == 32'h80000000 || (word[31:29] == 3'b101 && word[21:2] == 0);
    wire [31:0] golden = keep ? word : 32'h80000001;
    wire [7:0] second = pins;
`else
    wire [31:0] golden = word;
    wire [7:0] second = other;
`endif
    probe #(.Side(0)) lhs(clk, started && rst_n, enable, valid, golden, tx, pins,
                          a, rx_a, data_a, next_a, write_a, wait_a, loop_a, phase_a, prepared_a, period_a);
    probe #(.Side(1)) rhs(clk, started && rst_n, enable, valid, word, tx, second,
                          b, rx_b, data_b, next_b, write_b, wait_b, loop_b, phase_b, prepared_b, period_b);
    always @(posedge clk) begin
        started <= 1;
`ifndef PROJECTION
`ifndef CONTROL
        assume (word[31:30] != 2'b11);
`endif
`endif
        if (started) begin
`ifdef CONTROL
            // The removed assumption must affect an output or next address.
            assert (next_a == next_b);
`else
            assert (a == b && next_a == next_b && write_a == write_b);
`ifdef PROJECTION
            assert (!loop_a && !phase_a && !prepared_a && period_a == 0);
            assert (rx_a == rx_b && (!write_a || data_a == data_b));
`else
            assert (!wait_a && !wait_b);
`endif
`endif
        end
    end
endmodule
`default_nettype wire
