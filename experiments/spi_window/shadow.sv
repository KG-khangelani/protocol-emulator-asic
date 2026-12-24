// SPDX-License-Identifier: Apache-2.0
// Every graph edge and every data action must agree with the ROM on the real engine.
// Vary all pins, including malformed SCK and CS. Only TX0 is fixed across enabled clocks.
`default_nettype none
module shadow(input wire clk, input wire [7:0] pins, alt);
    (* anyconst *) reg [7:0] reply;
    reg started = 0;
    reg [31:0] instruction;
    wire [7:0] pc, value, oe, incoming, outgoing, result, failure, first, last, remaining;
    wire [1:0] state;
    wire [2:0] bits, rx_pin, tx_pin, pin;
    wire [15:0] left, period;
    wire write, loop, shift, phase, prepared, msb, pending, level, jump, skip;
    `include "image.vh"
    m1_engine dut (
        .clk(clk), .rst_n(started), .ena(1'b1), .instruction(instruction),
        .instruction_valid(pc < Length), .sampled_inputs(pins), .tx_payload(reply),
        .tx_payload_alt(alt), .state(state), .pc(pc), .gpio_value(value), .gpio_oe(oe),
        .shift_result_write(write), .shift_result_data(result), .shift_rx_data_status(incoming),
        .shift_tx_data_status(outgoing), .shift_bits_done_status(bits), .shift_active_status(shift),
        .shift_msb_first_status(msb), .shift_tx_pin_status(tx_pin), .shift_rx_pin_status(rx_pin),
        .shift_period_status(period), .loop_active_status(loop), .wait_left(left),
        .wait_is_input_status(pending), .wait_pin_status(pin), .wait_level_status(level),
        .wait_timeout_skip_status(skip), .wait_timeout_jump(jump), .wait_failure_pc(failure),
        .loop_start_status(first), .loop_end_status(last), .loop_remaining_status(remaining),
        .phase_active(phase), .phase_prepared(prepared)
    );

    reg [10:0] q=0, next_q;
    reg [7:0] address, timeout_left, count, begin_pc, end_pc;
    reg [3:0] sent, taken, display;
    reg [1:0] status;
    reg stopped, send, take;
    `include "graph.vh"
    reg [7:0] history=0;
    wire [7:0] appended = {history[6:0], pins[1]};
    wire [7:0] marker = status == 3 ? 0 : {2'b0, status, 4'b0};
    wire [7:0] wanted = (display != 0 && reply[8-display]) ? 8 : 0;
    wire live = sent != 0 && taken != 8;

    always @(posedge clk) begin
        started <= 1;
        if (started) begin
            q <= next_q;
            if (take) history <= (taken == 0 ? {7'b0, pins[1]} : appended);
            else if (send && sent == 0) history <= 0;
            assert (q < States && pc == address && pc < Length);
            assert (state == (stopped ? 2 : (timeout_left != 0 ? 1 : 0)));
            assert (left == timeout_left && pending == (timeout_left != 0) && period == 0);
            if (pending) begin
                assert (instruction[31:30] == 3 && pin == instruction[29:27] && level == instruction[26]);
                assert (skip == instruction[25] && jump == instruction[24]);
                if (jump) assert (failure == instruction[23:16]);
            end
            assert (loop == (count != 0) && remaining == count);
            if (loop) assert (first == begin_pc && last == end_pc);
            assert (shift == live && phase == (Split && live) && prepared == (sent > taken));
            assert (bits == taken[2:0]);
            if (live) begin
                assert (msb && tx_pin == 3 && rx_pin == 1);
                assert (outgoing == (reply << sent) && incoming == history);
                if (taken == 0) assert (history == 0);
            end
            assert (write == (take && taken == 7));
            if (write) assert (result == appended);
            assert (value == (marker | wanted));
            assert (oe == (status == 3 ? 0 : (display == 0 ? 48 : 56)));
        end
        cover (started && write);
        cover (started && state == 2 && value == 16 && oe == 48);
        cover (started && state == 2 && value == 32 && oe == 48);
    end
`ifdef SHOW_WITNESSES
    // Only guide cover generation. Keep pins unconstrained for induction.
    (* anyconst *) reg freeze;
    reg [8:0] t = 0;
    always @(posedge clk) if (started) begin
        t <= t+1;
        assume (pins[2] == (t < 5 || t >= 277));
        assume (pins[0] == (!freeze && t >= 5 && t < 261 && (t-5) % 32 >= 16));
    end
`endif
endmodule
`default_nettype wire
