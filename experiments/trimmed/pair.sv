// SPDX-License-Identifier: Apache-2.0
// Both engines see the same unconstrained word, validity, pins and payloads.
// Force one synchronous reset at entry. Every later reset and enable is free.
`default_nettype none
module pair (
    input wire clk, rst_n, ena, valid,
    input wire [31:0] word,
    input wire [7:0] pins, tx0, tx1
);
    reg started = 1'b0;
    wire reset_n = started && rst_n;
    wire [127:0] status [0:1];
    wire [7:0] prefetch [0:1];
    wire [10:0] hidden [0:1];

    genvar i;
    generate for (i = 0; i < 2; i = i+1) begin : side
        wire [7:0] pc, value, oe, failure, first, last, remaining, outgoing, received, data;
        wire [1:0] state;
        wire [15:0] left, period;
        wire [2:0] pin, bits, tx, rx;
        wire waiting, level, skip, timed, loop, shifting, msb, burst, slot, write;
        wire jump, phase, prepared;
`define PORTS \
        .clk(clk), .rst_n(reset_n), .ena(ena), .instruction(word), .instruction_valid(valid), \
        .sampled_inputs(pins), .tx_payload(tx0), .tx_payload_alt(tx1), \
        .pc(pc), .state(state), .wait_left(left), .gpio_value(value), .gpio_oe(oe), \
        .wait_is_input_status(waiting), .wait_pin_status(pin), .wait_level_status(level), \
        .wait_timeout_skip_status(skip), .wait_is_shift_status(timed), \
        .loop_active_status(loop), .loop_remaining_status(remaining), \
        .loop_start_status(first), .loop_end_status(last), .shift_active_status(shifting), \
        .shift_bits_done_status(bits), .shift_msb_first_status(msb), \
        .shift_tx_pin_status(tx), .shift_rx_pin_status(rx), .shift_tx_data_status(outgoing), \
        .shift_rx_data_status(received), .shift_burst_status(burst), .shift_period_status(period), \
        .shift_tx_slot_status(slot), .shift_result_write(write), .shift_result_data(data), \
        .prefetch_pc(prefetch[i]), .wait_timeout_jump(jump), .wait_failure_pc(failure), \
        .phase_active(phase), .phase_prepared(prepared)
        if (i == 0) begin : original
            reference_engine dut (`PORTS);
        end else begin : reduced
            trimmed_engine dut (`PORTS);
        end
`undef PORTS
        // Include the receive bus even when its write strobe is low.
        assign status[i] = {pc, state, left, value, oe, waiting, pin, level, skip, timed,
                            loop, remaining, first, last, shifting, bits, msb, tx, rx,
                            outgoing, received, burst, period, slot, write, data};
        assign hidden[i] = {jump, failure, phase, prepared};

`ifdef WITNESSES
        if (i == 0) begin : examples
            reg invalid_fetch = 1'b0;
            reg paused = 1'b0;
            always @(posedge clk) begin
                invalid_fetch <= reset_n && ena && state == 0 && !valid;
`ifdef SPLIT
                paused <= reset_n && !ena && state == 1 && timed;
`else
                paused <= reset_n && !ena && state == 1 && waiting;
`endif
                cover (invalid_fetch && state == 3);
                cover (paused && reset_n && ena && state == 1 && prefetch[i] != pc);
                cover (reset_n && write);
            end
        end
`endif
    end endgenerate

    always @(posedge clk) begin
        started <= 1'b1;
        if (started) begin
            // The negative controls must affect fetch, even if a state bit diverges earlier.
            assert (prefetch[0] == prefetch[1]);
`ifndef CONTROL
            assert (status[0] == status[1]);
            assert (hidden[0] == hidden[1]);
`endif
        end
    end
endmodule
`default_nettype wire
