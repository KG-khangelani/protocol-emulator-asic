// SPDX-License-Identifier: Apache-2.0
// Compare complete G2 and E0072 programs through their input synchronizers.
// The ROMs and candidate control invariants come from the actual images.
`default_nettype none
module align(input wire clk, input wire [7:0] pins, alternate_pins);
    reg started = 0;
    (* anyconst *) reg [7:0] tx0, tx1;
    wire [7:0] pc [0:1], value [0:1], oe [0:1], incoming [0:1], data [0:1], remaining [0:1];
    wire [1:0] state [0:1];
    wire [15:0] left [0:1];
    wire [2:0] bits [0:1];
    wire write [0:1], active [0:1];
    `include "position.vh"
    // DRIVE can lower SCL one tick early. Give the two peers independent
    // raw levels from the next sampling edge through the low interval.
    // Common inputs resume before the next release. This includes every
    // falling-edge response delay from 1 through 690 grid ticks.
    wire low_wait = pc[0] == Step-4 || pc[0] == Step+3;
    wire independent = pc[0] == Step || pc[0] == Step+1 || pc[0] == Step+2 ||
                       (low_wait && (state[0] == 0 || left[0] > 2));

    genvar i;
    generate for (i = 0; i < 2; i = i+1) begin : side
        wire [7:0] first, last, failure, outgoing, sampled;
        m1_input_sync sync(.clk(clk), .rst_n(started), .sampled_in(sampled),
                           .async_in(i == 1 && independent ? alternate_pins : pins));
        wire [15:0] period;
        wire [2:0] pin, rx, tx;
        wire loop, pending, level, skip, jump, msb, phase, prepared;
        wire [7:0] addr = pc[i];
        reg [31:0] word;
        reg [7:0] begin_pc, end_pc, count;
        reg [2:0] completed;
        reg sent, transmitting, alternate;
        if (i == 0) begin
            `include "old.vh"
        end else begin
            `include "new.vh"
        end
`define IO \
        .clk(clk), .rst_n(started), .ena(1'b1), .instruction(word), .instruction_valid(1'b1), \
        .sampled_inputs(sampled), .tx_payload(tx0), .tx_payload_alt(tx1), .pc(pc[i]), .state(state[i]), \
        .wait_left(left[i]), .gpio_value(value[i]), .gpio_oe(oe[i]), .wait_is_input_status(pending), \
        .wait_pin_status(pin), .wait_level_status(level), .wait_timeout_skip_status(skip), \
        .wait_timeout_jump(jump), .wait_failure_pc(failure), .loop_active_status(loop), \
        .loop_remaining_status(remaining[i]), .loop_start_status(first), .loop_end_status(last), \
        .shift_active_status(active[i]), .shift_bits_done_status(bits[i]), .shift_msb_first_status(msb), \
        .shift_tx_pin_status(tx), .shift_rx_pin_status(rx), .shift_tx_data_status(outgoing), \
        .shift_rx_data_status(incoming[i]), .shift_period_status(period), .phase_active(phase), \
        .phase_prepared(prepared), .shift_result_write(write[i]), .shift_result_data(data[i])
        if (i == 0) begin
            reference_engine dut (`IO);
        end else begin
            seven_engine dut (`IO);
        end
`undef IO
        wire waiting = state[i] == 1;
        wire timed_sample = word[31:29] == 5 && word[20:19] == 2 && word[18:3] != 0;
        wire [2:0] expected_bits = completed + count[2:0] - remaining[i][2:0];
        wire [7:0] payload = alternate ? tx1 : tx0;
        always @(posedge clk) if (started) begin
            assert (addr < Length+i && state[i] != 3);
            if (state[i] == 2) assert (word == 32'h80000000);
            assert (waiting == (left[i] != 0));
            if (waiting) assert (word[31:29] == 2 || word[31:30] == 3 || timed_sample);
            assert (pending == (waiting && word[31:30] == 3));
            assert (period == (waiting && timed_sample ? 1 : 0));
            if (pending) begin
                assert (level == word[26] && pin == word[29:27]);
                assert (!skip && jump && failure == word[23:16]);
            end
            assert (loop == (count != 0));
            if (loop) begin
                assert (first == begin_pc && last == end_pc);
                assert (remaining[i] > 0 && remaining[i] <= count);
            end else assert (remaining[i] == 0);
            assert (bits[i] == expected_bits && prepared == sent);
            assert (active[i] == (prepared || bits[i] != 0));
            assert (phase == (active[i] && (transmitting || i == 1)));
            if (active[i]) begin
                assert (msb && tx == (transmitting ? 1 : 0) && rx == (transmitting ? 5 : 1));
                assert (outgoing == (payload << ({1'b0, bits[i]} + prepared)));
                if (bits[i] == 0) assert (incoming[i] == 0);
            end
            assert (value[i][1:0] == 0);
            if (addr > Ack && addr <= Step+i) assert (!oe[i][1]);
            if (addr >= Step-2 && addr <= Step) assert (!oe[i][0]);
        end
    end endgenerate

    // WAIT is shortened by one so DRIVE fills the last old waiting tick.
    // During STEP, SAMPLE consumes the same SDA. The zero path has already
    // lowered SCL, while the one path waits for SET on both machines.
    wire hold = pc[0] == Step-1 && state[0] == 1;
    wire drive = hold && left[0] == 1;
    wire sample = pc[0] == Step;
    always @(posedge clk) begin
        started <= 1;
        if (started) begin
            assert (pc[1] == pc[0] + (drive || pc[0] >= Step));
            assert (state[1] == (drive ? 0 : state[0]));
            assert (left[1] == left[0] - hold);
            assert (remaining[0] == remaining[1] && bits[0] == bits[1]);
            assert (value[0] == value[1]);
            assert (oe[1] == (oe[0] | (sample && !tx0[7-bits[0]] ? 8'd1 : 8'd0)));
            if (active[0]) assert (incoming[0] == incoming[1]);
            assert (write[0] == write[1]);
            if (write[0]) assert (data[0] == data[1]);
        end
    end
endmodule
`default_nettype wire
