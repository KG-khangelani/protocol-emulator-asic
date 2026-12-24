// SPDX-License-Identifier: Apache-2.0
// Necessary local transitions for the finite receive-history search.
// Both executions see the same instruction and idle/clock/data fixture.
`default_nettype none
module observe (input wire clk, reset_n, valid, input wire [31:0] word,
                input wire [7:0] pins, input wire [15:0] payload,
                output wire [7:0] pc, value, oe, prefetch, out, rx, data,
                output wire [1:0] state, output wire [2:0] tx_pin, rx_pin, bits,
                output wire write, active, phase, prepared, msb,
                output wire [15:0] period, output wire [127:0] control);
    wire [15:0] left;
    wire [2:0] pin;
    wire waiting, level, skip, jump, loop, slot;
    wire [7:0] failure, start, last, remaining;
    m1_engine dut (
        .clk(clk), .rst_n(reset_n), .ena(1'b1), .instruction_valid(valid), .instruction(word),
        .sampled_inputs(pins), .tx_payload(payload[7:0]), .tx_payload_alt(payload[15:8]),
        .pc(pc), .state(state), .gpio_oe(oe), .gpio_value(value), .prefetch_pc(prefetch),
        .shift_tx_pin_status(tx_pin), .shift_rx_pin_status(rx_pin), .shift_active_status(active),
        .shift_msb_first_status(msb), .shift_tx_data_status(out), .shift_rx_data_status(rx),
        .shift_period_status(period), .shift_tx_slot_status(slot), .shift_bits_done_status(bits),
        .phase_active(phase), .phase_prepared(prepared), .shift_result_write(write),
        .shift_result_data(data), .wait_left(left), .wait_is_input_status(waiting),
        .wait_pin_status(pin), .wait_level_status(level), .wait_timeout_skip_status(skip),
        .wait_timeout_jump(jump), .wait_failure_pc(failure), .loop_active_status(loop),
        .loop_start_status(start), .loop_end_status(last), .loop_remaining_status(remaining)
    );
    assign control = {pc, state, prefetch, left, waiting, pin, level, skip, jump, failure,
                      loop, start, last, remaining, tx_pin, rx_pin, bits, active, phase, prepared,
                      msb, period, slot, write, rx};
endmodule

module path(input wire clk, valid, input wire [31:0] word, input wire [7:0] pins, other,
            input wire [15:0] a, b);
    reg started = 0;
    reg twice = 0;
    wire [7:0] pc, value, oe, prefetch, out, rx, data, second;
    wire [1:0] state;
    wire [2:0] tx_pin, rx_pin, bits;
    wire write, active, phase, prepared, msb;
    wire [15:0] period;
    wire [127:0] lhs, rhs;
    observe left(clk, started, valid, word, pins, a, pc, value, oe, prefetch, out, rx, data,
                 state, tx_pin, rx_pin, bits, write, active, phase, prepared, msb, period, lhs);
    always @(posedge clk) begin
        started <= 1;
        twice <= started;
    end
`ifdef EXIT_WAIT
    // Includes timed bursts. The final waiting clock cannot also raise DONE.
    always @(posedge clk) if (twice && $past(state) == 1 && state == 0)
        assert (value == $past(value));
`else
    (* anyconst *) reg allow_drive;
`ifdef CONTROL
    wire [7:0] twin = other;
`else
    wire [7:0] twin = pins;
`endif
    observe right(.clk(clk), .reset_n(started), .valid(valid), .word(word),
                  .pins(twin), .payload(b), .value(second), .control(rhs));
    wire issue_serial = state == 0 && valid && word[31:29] == 3'b101;
    wire step = issue_serial && word[21:2] == 0 && word[27:25] != word[24:22];
    wire within_byte = active && !phase;
    wire [7:0] fresh = word[1] ? a[15:8] : a[7:0];
    wire [7:0] sent = within_byte ? out : fresh;
    wire [7:0] prefix = within_byte ? rx : 0;
    wire arriving = pins[word[24:22]];
    wire [7:0] received = word[28] ? {prefix[6:0], arriving} : {arriving, prefix[7:1]};
    wire [7:0] following = word[28] ? {sent[6:0], 1'b0} : {1'b0, sent[7:1]};
    wire emitted = word[28] ? sent[7] : sent[0];
    wire differs = value[3] != second[3];
    always @(posedge clk) if (started) begin
        if (issue_serial) begin
            assume (!word[21]);
            if (word[20:19] != 0) assume (word[20:19] == (allow_drive ? 2'b01 : 2'b10));
        end
        // Only the output pins and outgoing payload register may depend
        // on the two payload bytes. The next fetch addresses must agree.
        assert (lhs == rhs);
`ifndef CONTROL
        assert (period == 0 && phase == prepared && (!phase || (active && allow_drive)));
        if (!within_byte) assert (bits == 0);
        if (within_byte) assert (bits != 0);
        assert (write == (step && within_byte && bits == 7 &&
                          word[28:22] == {msb,tx_pin,rx_pin}));
        if (write) assert (data == received);
        if (twice && state != 3) begin
            assert ($past(state) != 3);
            if ($past(step)) begin
                assert (!$past(phase));
                assert ({msb,tx_pin,rx_pin} == $past(word[28:22]));
                if ($past(within_byte)) assert ({msb,tx_pin,rx_pin} == $past({msb,tx_pin,rx_pin}));
                assert (bits == $past(bits) + 3'd1 && within_byte == !$past(write));
                assert (rx == $past(received) && out == $past(following));
                // If the pin is enabled its value is the actual payload bit,
                // including when an open-drain form of STEP was requested.
                if (oe[tx_pin]) assert (value[tx_pin] == $past(emitted));
            end else if (within_byte) begin
                assert ($past(within_byte));
                assert ({msb,tx_pin,rx_pin,bits,out,rx} == $past({msb,tx_pin,rx_pin,bits,out,rx}));
            end
            // A mandatory change between two complementary responses
            // cannot be supplied by SET, or by a gap between these STEPs.
            if (differs && (value[3] != $past(value[3]) || second[3] != $past(second[3])) &&
                ($past(step) || within_byte))
                assert ($past(step) && tx_pin == 3);
        end
`endif
    end
`endif
endmodule
`default_nettype wire
