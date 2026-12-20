// SPDX-License-Identifier: Apache-2.0
// Observe the part of m1_engine that determines future nonfaulting control.
// Allow unrelated GPIO, shifts, data and inactive latches in the two histories.
`default_nettype none
module sequencer (
    input wire clk, rst_n, valid, input wire [31:0] word,
    input wire [7:0] pins, input wire [15:0] payload,
    output wire [85:0] control, output wire fault, plain,
    output wire [7:0] address, output wire [2:0] progress,
    output wire [1:0] state
);
    wire [7:0] value, oe, first, last, count, failure;
    wire [15:0] left, period;
    wire [2:0] pin;
    wire waiting, level, skip, jump, loop, active, write;
    m1_engine dut(
        .clk(clk), .rst_n(rst_n), .ena(1'b1), .instruction(word), .instruction_valid(valid),
        .sampled_inputs(pins), .tx_payload(payload[7:0]), .tx_payload_alt(payload[15:8]),
        .pc(address), .state(state), .gpio_value(value), .gpio_oe(oe),
        .shift_result_write(write), .shift_active_status(active), .shift_period_status(period),
        .shift_bits_done_status(progress), .wait_left(left), .wait_is_input_status(waiting),
        .wait_pin_status(pin), .wait_level_status(level), .wait_timeout_skip_status(skip),
        .wait_timeout_jump(jump), .wait_failure_pc(failure), .loop_active_status(loop),
        .loop_start_status(first), .loop_end_status(last), .loop_remaining_status(count)
    );
    assign fault = state == 3;
    assign plain = state == 0 && !loop;
    wire pending = state == 1 && waiting && period == 0;
    wire burst = state == 1 && period >= 2;
    assign control = {address, state, loop, loop ? {first, last, count} : 24'd0,
                      left, period, pending, pending ? {pin, level, skip, jump, failure} : 14'd0,
                      burst && active, burst ? progress : 3'd0};

    wire issue = state == 0 && valid && word[31:30] == 3;
    wire test = issue || pending;
    wire hit = issue ? pins[word[29:27]] == word[26] : pins[pin] == level;
    wire hold = issue ? word[15:0] != 0 : left != 1;
    wire branch = issue ? word[24] : jump;
    wire [7:0] target = issue ? word[23:16] : failure;
    wire receiver = state == 0 && valid && word[31:29] == 3'b101 &&
                    (word[21] || word[20:19] == 0 || word[20:19] == 2);
    wire auxiliary = state == 0 && valid && (word[31:30] == 0 ||
                     (word[31:29] == 3'b101 && !word[21] && word[20:19] == 1));
    reg past_valid = 0;
    always @(posedge clk) begin
        past_valid <= rst_n;
        if (rst_n && !fault) begin
            if (write) assert (receiver || (state == 1 && period != 0));
            if (waiting) assert (state == 1 && period == 0);
            if (state == 0) assert (left == 0 && period == 0 && !waiting);
            if (state == 1) assert (left != 0);
            if (loop) begin
                assert (first <= address && address < last && last-first <= 31 && count != 0);
            end
        end
        if (past_valid && rst_n && !fault) begin
            if (period != 0 && $past(period == 0)) assert ($past(receiver));
            if (oe[5:4] == 3 && $past(oe[5:4]) == 0) assert ($past(auxiliary));
            if (state == 2 && $past(state != 2))
                assert ($past(state == 0 && valid && word[31:29] == 3'b100));
            if ($past(plain && !test && address < 128) && state == 0)
                assert (address > $past(address));
            if ($past(state == 1 && !test && !loop && address < 128) && state == 0)
                assert (plain && address == $past(address)+8'd1);
            if ($past(state <= 1 && !test) && state == 1)
                assert (!pending && address == $past(address) && loop == $past(loop));
            if ($past(loop && !test && state <= 1) && state == 0) begin
                if ($past(address+1 == last && count > 1))
                    assert (loop && address == $past(first) && count == $past(count)-1);
                else
                    assert (address == $past(address)+8'd1);
            end
            if (pending) assert ($past(test) && pin == $past(issue ? word[29:27] : pin));
            if ($past(state == 2)) assert (state == 2);
            if (state == 2) assert ({oe,value} == $past({oe,value}));
            if ($past(test)) begin
                assert (state != 2 && {oe,value} == $past({oe,value}));
                if ($past(hit)) begin
                    assert (state == 0);
                    if ($past(loop && address+1 == last && count > 1)) begin
                        assert (loop && address == $past(first) && count == $past(count)-1);
                    end else begin
                        assert (address == $past(address)+8'd1);
                        assert (loop == $past(loop && address+1 != last));
                    end
                end else if ($past(hold)) begin
                    assert (pending && address == $past(address));
                    assert (pin == $past(issue ? word[29:27] : pin));
                    assert (level == $past(issue ? word[26] : level));
                    assert (left == $past(issue ? word[15:0] : left-16'd1));
                    assert (jump == $past(branch) && (!jump || failure == $past(target)));
                end else if (!$past(branch)) begin
                    assert (!$past(loop) && plain && address == $past(address)+8'd2);
                end else if ($past(loop)) begin
                    assert ($past(branch) && plain && address == $past(target));
                end
            end
            if (loop && !$past(loop)) begin
                assert ($past(state == 0 && valid && word[31:29] == 3'b011));
                assert (address == first && address == $past(address)+8'd1);
            end
            if (loop && $past(loop)) assert ({first,last} == $past({first,last}));
        end
    end
endmodule

module schedule(input wire clk, valid_a, valid_b, input wire [31:0] a, b,
                input wire [7:0] input_a, input_b, input wire [15:0] tx_a, tx_b);
    reg started = 0, past_valid = 0;
    wire [85:0] ca, cb;
    wire fa, fb, ra, rb;
    wire [7:0] pa, pb;
    wire [2:0] na, nb;
    wire [1:0] sa, sb;
    sequencer x(clk, started, valid_a, a, input_a, tx_a, ca, fa, ra, pa, na, sa);
    sequencer y(clk, started, valid_b, b, input_b, tx_b, cb, fb, rb, pb, nb, sb);
    wire shared = {valid_a,a,input_a} == {valid_b,b,input_b};
    always @(posedge clk) begin
        started <= 1;
        past_valid <= started;
        if (started && ra && rb && pa == pb) begin
            assert (ca == cb);
            cover (na != nb);
        end
        if (past_valid && $past(!fa && !fb && ca == cb && shared)) begin
`ifdef REJECT_FAULT_EXCEPTION
            assert (fa == fb);
`else
            if (!fa && !fb) assert (ca == cb);
`endif
            cover (fa != fb);
        end
    end
endmodule
`default_nettype wire
