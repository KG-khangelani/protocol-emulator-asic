// SPDX-License-Identifier: Apache-2.0
// Local effects for the word count. No ROM or length restriction.
// Compare all-zero and all-one payloads on a common, input-independent path.
`default_nettype none
module effects(input wire clk, valid, input wire [31:0] word);
    reg started = 0, twice = 0;
    (* anyconst *) reg white;
    wire [7:0] payload = {8{white}};
    wire [7:0] pc, value, oe, first, last, count, outgoing;
    wire [15:0] left, period;
    wire [2:0] bits, tx, rx;
    wire [1:0] state;
    wire loop, waiting, level, phase, prepared, active, msb, jump;
    m1_engine dut(
        .clk(clk), .rst_n(started), .ena(1'b1), .instruction(word), .instruction_valid(valid),
        .sampled_inputs(8'b0), .tx_payload(payload), .tx_payload_alt(payload),
        .pc(pc), .state(state), .gpio_value(value), .gpio_oe(oe),
        .shift_active_status(active), .shift_tx_data_status(outgoing),
        .shift_bits_done_status(bits), .shift_tx_pin_status(tx), .shift_rx_pin_status(rx), .shift_msb_first_status(msb),
        .phase_active(phase), .phase_prepared(prepared), .shift_period_status(period),
        .loop_active_status(loop), .loop_remaining_status(count),
        .loop_start_status(first), .loop_end_status(last), .wait_left(left),
        .wait_is_input_status(waiting), .wait_level_status(level), .wait_timeout_jump(jump)
    );
    wire issue = state == 0 && valid;
    wire serial = issue && word[31:29] == 5;
    wire sample_word = serial && !word[21] && word[20:19] == 2;
    wire drive = serial && !word[21] && word[20:19] == 1;
    wire burst = serial && word[21];
    wire set_word = issue && word[31:30] == 0;
    wire delay = issue && word[31:29] == 2;
    wire header = issue && word[31:29] == 3;
    wire test = issue && word[31:30] == 3;
    wire running_burst = state == 1 && period >= 2;
    wire emit = (serial && !sample_word) || (running_burst && active && left == 1);
    wire [2:0] target = active ? tx : word[27:25];
    wire od = serial && !word[21] && word[0];
    wire [3:0] sent = {1'b0,bits}+prepared;
    wire [7:0] expected = msb ? payload << sent : payload >> sent;
    wire [15:0] length = sample_word ? word[18:3] : word[15:0];
    // Does this instruction complete by advancing past its address?
    wire follows = (issue && (set_word || (serial && !burst && (!sample_word || length == 0)) ||
                             (delay && length == 0) || (test && !word[26]))) ||
                   (state == 1 && !waiting && left == 1 && !(running_burst && active));

    always @(posedge clk) begin
        started <= 1;
        twice <= started;
        if (started && state != 3) begin
            if (active) assert (outgoing == expected && tx != rx);
            if (!active) assert (bits == 0 && !phase);
            if (prepared) assert (active && phase);
            if (phase) assert (active);
            if (active && !phase) assert (bits != 0);
            if (waiting) assert (state == 1 && level && period == 0);
            assert ((state == 1) == (left != 0));
            if (period != 0) assert (state == 1 && !waiting);
            if (period == 1) assert (prepared);
            if (running_burst) assert (!phase && left <= period);
            if (loop) assert (count != 0 && first <= pc && pc < last && last-first <= 31);
        end
        if (twice && state != 3) begin
            assert ($past(state != 3));
            if ($past(emit)) begin
                // A released open-drain one also differs in direction.
                if ($past(serial)) assert ($past(target) == $past(word[27:25]));
                assert (oe[$past(target)] == !($past(od) && white));
                assert (value[$past(target)] == (white && !$past(od)));
`ifdef DENY_OPEN_DRAIN
                assert (oe[$past(target)]);
`endif
            end else if (!$past(set_word)) begin
                assert ({value,oe} == $past({value,oe}));
            end
            if ($past(sample_word)) begin
                assert ($past(phase && prepared && active) && prepared == $past(length != 0));
                if ($past(length != 0)) assert (period == 1);
            end
            if ($past(drive)) begin
                assert (!$past(prepared) && prepared && phase);
                if ($past(active)) assert ($past(phase));
            end
            if (phase && !$past(phase)) assert ($past(drive));
            if (phase && !prepared && $past(prepared))
                assert ($past(sample_word || (period == 1 && left == 1)));
            if ($past(delay || sample_word) && $past(length != 0))
                assert (state == 1 && !waiting && left == $past(length) && pc == $past(pc));
            if ($past(burst))
                assert (running_burst && left == period && period == $past(word[20:5]) && bits == 1);
            if ($past(state == 1 && left > 1))
                assert (state == 1 && left == $past(left)-1 && period == $past(period) &&
                        {waiting,active,bits,pc} == $past({waiting,active,bits,pc}));
            if ($past(running_burst && active && left == 1)) begin
                assert (running_burst && period == $past(period) && pc == $past(pc));
                assert (bits == $past(bits)+3'd1 && active == $past(bits != 7));
                assert (left == period-!active);
            end
            if ($past(header)) begin
                assert (!$past(loop) && state == 0 && loop == $past(word[7:0] != 0));
                if (loop)
                    assert (count == $past(word[7:0]) && first == $past(pc)+8'd1 &&
                            pc == first && last == first+$past(word[28:24]));
                else
                    assert (pc == $past(pc)+1+$past(word[28:24]));
            end
            if ($past(test && word[26] && length != 0))
                assert (waiting && left == $past(length) && pc == $past(pc) &&
                        jump == $past(word[24]) && loop == $past(loop));
            if ($past((test && word[26] && length == 0) || (waiting && left == 1))) begin
                assert (!loop && state == 0);
                if ($past(loop)) assert ($past(test ? word[24] : jump));
            end
            if ($past(follows)) begin
                assert (state == 0);
                if ($past(loop && pc+1 == last && count > 1)) begin
                    assert (loop && pc == $past(first) && count == $past(count)-1);
`ifdef DENY_REPEAT
                    assert (pc != $past(first));
`endif
                end else begin
                    assert (pc == $past(pc)+8'd1);
                    assert (loop == $past(loop && pc+1 != last));
                    if (loop) assert (count == $past(count));
                end
            end
            if (loop && $past(loop)) assert ({first,last} == $past({first,last}));
            if (loop && !$past(loop)) assert ($past(header));
            cover ($past(emit && od) && white);
            cover ($past(loop && waiting && left == 1 && jump));
            cover ($past(loop && pc+1 == last && count > 1 && follows));
            cover ($past(running_burst && active && left == 1));
            cover ($past(period == 1 && left == 1 && loop));
        end
    end
endmodule
`default_nettype wire
