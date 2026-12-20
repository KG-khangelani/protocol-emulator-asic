// SPDX-License-Identifier: Apache-2.0
// Require the E0072 seven-family derivative to implement the production
// engine with all manual step and burst issues replaced by invalid HALT.
`default_nettype none
module projection(input wire clk, reset_n, enable, valid, input wire [31:0] word,
                  input wire [7:0] pins, a, b);
    reg started = 0;
    wire rst_n = reset_n && started;
    wire serial = word[31:29] == 3'b101;
    wire removed = serial && (word[21] || word[20:19] == 0);
    // Preserve the fields that select unstroked receive data.
    wire [31:0] reference_word = removed ? 32'h80000001 | (word & 32'h11c00000) : word;
    wire [127:0] outputs [0:1];
    wire [10:0] internal [0:1];
    wire [7:0] prefetch [0:1];
    genvar i;
    generate for (i = 0; i != 2; i = i+1) begin : side
        wire [7:0] pc, value, oe, failure, first, last, remaining, outgoing, received, data;
        wire [1:0] state;
        wire [15:0] left, period;
        wire [2:0] pin, bits, tx, rx;
        wire waiting, level, skip, timed, loop, shifting, msb, burst, slot, write;
        wire jump, phase, prepared;
        wire [31:0] bus = i ? word : reference_word;
`define PORTS \
        .clk(clk), .rst_n(rst_n), .ena(enable), .instruction(bus), .instruction_valid(valid), \
        .sampled_inputs(pins), .tx_payload(a), .tx_payload_alt(b), \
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
            m1_engine dut (`PORTS);
        end else begin : subset
            seven dut (`PORTS);
        end
`undef PORTS
        assign outputs[i] = {pc, state, left, value, oe, waiting, pin, level, skip, timed,
                             loop, remaining, first, last, shifting, bits, msb, tx, rx,
                             outgoing, received, burst, period, slot, write, data};
        assign internal[i] = {jump, failure, phase, prepared};
        wire illegal = rst_n && enable && state == 0 && valid && removed;
        reg rejected = 0;
        reg [31:0] previous;
        always @(posedge clk) begin
            rejected <= illegal;
            previous <= word;
            if (started) begin
                assert (period <= 1 && !burst && !slot);
                if (illegal) assert (!write);
                if (rejected) assert (state == 3);
                if (i == 1) begin
                    cover (rejected && state == 3 && previous == 32'hb6680000);
                    cover (rejected && state == 3 && previous == 32'ha0400000);
                    cover (write && period == 1 && loop);
                    cover (waiting && phase && prepared && !enable);
                end
            end
        end
    end endgenerate

    always @(posedge clk) begin
        started <= 1;
        if (started) begin
            assert (prefetch[0] == prefetch[1]);
            assert (outputs[0] == outputs[1]);
            assert (internal[0] == internal[1]);
        end
    end
endmodule
`default_nettype wire
