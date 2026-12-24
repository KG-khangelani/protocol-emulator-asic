// SPDX-License-Identifier: Apache-2.0
// Local lemmas for the finite strict-bound argument. All nine operation
// classes are available. Both arbitrary word streams share their current
// instruction and valid bit. No private state is fed back to the engine.
`default_nettype none
module strict_probe (
    input wire clk, rst_n, valid,
    input wire [31:0] word,
    input wire [7:0] pins,
    input wire [15:0] payload,
    output wire [104:0] control,
    output wire [7:0] pc, value, oe, outgoing, incoming, data,
    output wire [1:0] state,
    output wire [15:0] period,
    output wire loop, slot, active, write, test_pin, sample_pin,
    output wire [2:0] test_index, sample_index
);
    wire [7:0] next_pc, failure, first, last, remaining;
    wire [15:0] left;
    wire [2:0] pin, tx, rx, bits;
    wire waiting, level, skip, jump, phase, prepared, msb;
    m1_engine dut (
        .clk(clk), .rst_n(rst_n), .ena(1'b1), .instruction_valid(valid),
        .instruction(word), .sampled_inputs(pins), .tx_payload(payload[7:0]),
        .tx_payload_alt(payload[15:8]), .pc(pc), .state(state), .prefetch_pc(next_pc),
        .gpio_value(value), .gpio_oe(oe), .shift_tx_data_status(outgoing),
        .shift_rx_data_status(incoming), .shift_result_write(write), .shift_result_data(data),
        .wait_left(left), .wait_is_input_status(waiting), .wait_pin_status(pin),
        .wait_level_status(level), .wait_timeout_skip_status(skip), .wait_timeout_jump(jump),
        .wait_failure_pc(failure), .loop_active_status(loop), .loop_start_status(first),
        .loop_end_status(last), .loop_remaining_status(remaining), .phase_active(phase),
        .phase_prepared(prepared), .shift_tx_pin_status(tx), .shift_rx_pin_status(rx),
        .shift_active_status(active), .shift_msb_first_status(msb), .shift_period_status(period),
        .shift_tx_slot_status(slot), .shift_bits_done_status(bits)
    );
    assign control = {pc, state, next_pc, left, waiting, pin, level, skip, jump, failure,
                      loop, first, last, remaining, tx, rx, active, prepared, phase,
                      msb, period, slot, bits, write};
    // The index sets may include unnecessary observations, e.g. an invalid
    // word or a burst countdown. They must cover every actual observation.
    assign test_pin = (state == 0 && valid && word[31:30] == 3) ||
                      (state == 1 && waiting && period == 0);
    assign test_index = state == 0 ? word[29:27] : pin;
    assign sample_pin = (state == 0 && valid && word[31:29] == 3'b101) ||
                        (state == 1 && period != 0);
    assign sample_index = active ? rx : word[24:22];
endmodule

module strict(input wire clk, valid, input wire [31:0] word,
              input wire [7:0] pins, other, input wire [15:0] tx, alternative);
    reg started = 0, twice = 0;
    always @(posedge clk) begin
        started <= 1;
        twice <= started;
    end
    wire [104:0] control;
    wire [7:0] pc, value, oe, outgoing, incoming, data;
    wire [1:0] state;
    wire [15:0] period;
    wire loop, slot, active, write, test_pin, sample_pin;
    wire [2:0] test_index, sample_index;
    strict_probe left(clk, started, valid, word, pins, tx, control, pc, value, oe, outgoing,
                      incoming, data, state, period, loop, slot, active, write,
                      test_pin, sample_pin, test_index, sample_index);
`ifdef TWIN
    (* anyconst *) reg shared_tx, shared_incoming;
    wire [104:0] right_control;
    wire [7:0] right_value, right_oe, right_outgoing, right_incoming, right_data;
    strict_probe right(.clk(clk), .rst_n(started), .valid(valid), .word(word),
                       .pins(other), .payload(shared_tx ? tx : alternative),
                       .control(right_control), .value(right_value), .oe(right_oe),
                       .outgoing(right_outgoing), .incoming(right_incoming), .data(right_data));
    always @(posedge clk) if (started) begin
        // Equal WAIT_PIN observations suffice for control equality, even
        // with unrelated payloads and unrelated received bits.
`ifndef CHANGE_DECISION
        if (test_pin) assume (pins[test_index] == other[test_index]);
`endif
        assert (control == right_control);
        // RX observations never affect TX or OE. Conversely, only a data
        // observation or control difference can change the received byte.
        if (shared_tx) assert ({value,oe,outgoing} == {right_value,right_oe,right_outgoing});
        if (shared_incoming) begin
`ifndef CHANGE_SAMPLE
            if (sample_pin) assume (pins[sample_index] == other[sample_index]);
`endif
            assert (incoming == right_incoming && (!write || data == right_data));
        end
    end
`else
    wire issued_test = state == 0 && test_pin;
    wire matches_level = pins[test_index] == word[26];
    // Source of a required driven pin after a jump clears a partial shift.
    // The choice is a function of shared control and the current word alone.
    wire run = state == 0 && valid;
    wire serial = run && word[31:29] == 3'b101;
    wire drive = serial && !word[21] && word[20:19] == 1;
    wire sends = serial && (word[21] || word[20:19] == 0 || drive);
    wire alternate = word[21] ? slot : word[1];
    wire [7:0] chosen = alternate ? tx[15:8] : tx[7:0];
`ifdef CHANGE_ENDPOINT
    wire endpoint = chosen[0];
`else
    wire endpoint = word[28] ? chosen[7] : chosen[0];
`endif
    wire expected = sends && word[27:25] == 3 ? endpoint :
                    drive && word[14] ? word[6] :
                    run && word[31:30] == 0 && word[19] ? word[3] : value[3];

    always @(posedge clk) if (started) begin
        assert (!(test_pin && sample_pin));
        // Induction must also cover returning from a timed operation.
        if (state == 0) assert (period == 0);
        if (twice) begin
            if ($past(state) == 3) assert (state == 3);
            if (test_pin && state == 1)
                assert ($past(test_pin) && test_index == $past(test_index));
            if ($past(test_pin)) begin
                assert ({value,oe} == $past({value,oe}));
                if (!$past(active)) assert (!active && period == 0);
            end
            if (state != 3 && $past(issued_test)) begin
                if ($past(matches_level)) begin
                    assert (state == 0);
                    if (!$past(loop)) assert (!loop && pc == $past(pc) + 8'd1);
                end else if ($past(word[15:0]) != 0) begin
                    assert (state == 1 && test_pin);
                end else if ($past(word[24])) begin
                    assert (state == 0 && !loop && pc == $past(word[23:16]) && period == 0);
`ifdef CHANGE_JUMP
                    assert (active == $past(active));
`else
                    assert (!active);
`endif
                end else begin
                    assert ($past(word[25]) && !$past(loop) && !loop);
                    assert (state == 0 && pc == $past(pc) + 8'd2);
                end
            end
            // If MISO must be driven, open-drain release is unavailable.
            if (state != 3 && !$past(active) && $past(period) == 0 && oe[3])
                assert (value[3] == $past(expected));
        end
    end
`endif
endmodule
`default_nettype wire
