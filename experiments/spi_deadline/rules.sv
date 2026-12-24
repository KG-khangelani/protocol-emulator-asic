// SPDX-License-Identifier: Apache-2.0
// Additional facts needed to extend the E0100 argument by one tick.
// No constraints on pin histories, instruction words, valid or payloads.
`default_nettype none
module rules(input wire clk, valid, input wire [31:0] word, input wire [7:0] pins,
             input wire [15:0] payload);
    reg started = 0, past_valid = 0;
    wire [7:0] pc, value, oe, failure, first, last, remaining, outgoing, incoming;
    wire [15:0] left, period;
    wire [2:0] pin, tx, rx, bits;
    wire [1:0] state;
    wire waiting, level, skip, jump, loop, active, prepared, phase, msb, slot, write;
    m1_engine dut (
        .clk(clk), .rst_n(started), .ena(1'b1), .instruction_valid(valid),
        .instruction(word), .sampled_inputs(pins), .tx_payload(payload[7:0]),
        .tx_payload_alt(payload[15:8]), .pc(pc), .state(state),
        .gpio_value(value), .gpio_oe(oe), .shift_tx_data_status(outgoing),
        .shift_rx_data_status(incoming), .shift_result_write(write),
        .wait_left(left), .wait_is_input_status(waiting), .wait_pin_status(pin),
        .wait_level_status(level), .wait_timeout_skip_status(skip), .wait_timeout_jump(jump),
        .wait_failure_pc(failure), .loop_active_status(loop), .loop_start_status(first),
        .loop_end_status(last), .loop_remaining_status(remaining), .phase_active(phase),
        .phase_prepared(prepared), .shift_tx_pin_status(tx), .shift_rx_pin_status(rx),
        .shift_active_status(active), .shift_msb_first_status(msb), .shift_period_status(period),
        .shift_tx_slot_status(slot), .shift_bits_done_status(bits)
    );
    wire run = state == 0 && valid;
    wire issued = run && word[31:30] == 3;
    wire pending = state == 1 && waiting && period == 0;
    wire test = issued || pending;
    wire hit = issued ? pins[word[29:27]] == word[26] : pins[pin] == level;
    wire extra = issued ? word[15:0] != 0 : left != 1;
    wire jumps = issued ? word[24] : jump;
    wire skips = issued ? word[25] : skip;
    wire [7:0] destination = issued ? word[23:16] : failure;
    wire normal = hit || (!extra && !jumps && skips);

    // A transfer on a different output cannot prepare serial data for MISO.
    wire miso = active && tx == 3;
    wire serial = run && word[31:29] == 3'b101;
    wire drive = serial && !word[21] && word[20:19] == 1;
    wire sends = serial && (word[21] || word[20:19] == 0 || drive);
    wire starts = sends && !active && word[27:25] == 3;
    wire alt = word[21] ? slot : word[1];
    wire [7:0] chosen = alt ? payload[15:8] : payload[7:0];
    wire endpoint = word[28] ? chosen[7] : chosen[0];
    wire fallback = drive && word[14] ? word[6] :
                    run && word[31:30] == 0 && word[19] ? word[3] : value[3];

    always @(posedge clk) begin
        started <= 1;
        past_valid <= started;
        if (started) begin
            if (state == 0) assert (left == 0 && !waiting && period == 0);
            if (state == 1 && waiting) assert (left > 0 && period == 0);
            if (test) assert (!write);
        end
        if (past_valid && state != 3) begin
            if ($past(test)) begin
                assert ({value, oe} == $past({value, oe}));
                if ($past(normal && !loop)) begin
                    // At p+2 after a skip or two matches outside a loop,
                    // even the unused latched fields of the engine coincide.
                    assert (state == 0 && !loop);
`ifdef WRONG_SKIP
                    assert (pc == $past(pc) + 8'd1);
`else
                    assert (pc == $past(pc) + ($past(hit) ? 8'd1 : 8'd2));
`endif
                    assert ({pin,level,jump,skip,failure,first,last,remaining,
                             tx,rx,bits,msb,slot,outgoing,incoming,active,prepared,phase} ==
                       $past({pin,level,jump,skip,failure,first,last,remaining,
                             tx,rx,bits,msb,slot,outgoing,incoming,active,prepared,phase}));
                end else if (!$past(hit)) begin
                    if ($past(extra)) assert (pending);
                    else if ($past(jumps))
                        assert (state == 0 && !loop && !active && pc == $past(destination));
                    else assert (0); // A skip in a loop would have faulted.
                end
            end
            if (!$past(miso)) begin
                if (miso) assert ($past(starts));
                if (oe[3]) begin
`ifdef WRONG_SOURCE
                    assert (value[3] == $past(fallback));
`else
                    assert (value[3] == $past(starts ? endpoint : fallback));
`endif
                end
            end
            cover ($past(pending && !hit && !extra && skips && !jumps && !loop));
            cover ($past(issued && hit && !loop && active));
            cover ($past(pending && !hit && !extra && jumps && active));
            cover ($past(active && !miso && drive && word[14]) && oe[3]);
        end
    end
endmodule
`default_nettype wire
