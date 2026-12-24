// SPDX-License-Identifier: Apache-2.0
// Every tick of the public UART waveform for one arbitrary fixed byte pair.
// The reference advances by time alone. Decoder states below strengthen
// induction, and never determine the reference time or output level.
`default_nettype none
module cells(input wire clk);
    reg started = 0, previous = 0;
    (* anyconst *) reg [7:0] first_byte, second_byte;
    wire [7:0] pc, value, oe, first, last, remaining, outgoing, failure;
    wire [1:0] state;
    wire [15:0] left, period;
    wire [2:0] pin, bits, tx, rx;
    wire waiting, level, jump, skip, loop, active, msb, prepared, phase, slot;
    reg [31:0] instruction;
    `include "image.vh"
    `include "profile.vh"
    m1_engine dut(
        .clk(clk), .rst_n(started), .ena(1'b1), .instruction(instruction),
        .instruction_valid(pc < Length), .sampled_inputs(8'b0),
        .tx_payload(first_byte), .tx_payload_alt(second_byte),
        .pc(pc), .state(state), .gpio_value(value), .gpio_oe(oe),
        .wait_left(left), .wait_is_input_status(waiting), .wait_pin_status(pin),
        .wait_level_status(level), .wait_timeout_skip_status(skip),
        .wait_timeout_jump(jump), .wait_failure_pc(failure),
        .loop_active_status(loop), .loop_start_status(first),
        .loop_end_status(last), .loop_remaining_status(remaining),
        .shift_active_status(active), .shift_bits_done_status(bits),
        .shift_period_status(period), .shift_msb_first_status(msb),
        .shift_tx_pin_status(tx), .shift_rx_pin_status(rx),
        .shift_tx_slot_status(slot), .shift_tx_data_status(outgoing),
        .phase_active(phase), .phase_prepared(prepared)
    );

    localparam [9:0] Total = Train+21;
    localparam [8:0] Width = 434;
    reg [9:0] pos = 0;
    reg [8:0] tick = 0;
    reg terminal = 0;
    wire end_word = pos == Total;
    wire prefix = pos > 0 && pos <= Train;
    wire second = pos > Train+10;
    wire [9:0] cell_in_frame = pos-Train-(second ? 11 : 1);
    wire [7:0] payload = second ? second_byte : first_byte;
    wire data_cell = pos > Train && !end_word && cell_in_frame >= 1 && cell_in_frame <= 8;
    wire [3:0] index = data_cell ? cell_in_frame-1 : 0;
    wire out_bit = (pos == 0 || end_word) ? 1'b1 :
                   prefix ? !pos[0] :
                   data_cell ? payload[index] : cell_in_frame == 9;
    always @(posedge clk) begin
        started <= 1;
        previous <= started;
        if (started) begin
            if (end_word) terminal <= 1;
            else if (tick+1 == Width) begin pos <= pos+1; tick <= 0; end
            else tick <= tick+1;
        end
        if (previous) begin
            assert (value == {7'd0,$past(out_bit)} && oe == 8'd1);
            assert ((state == 2) == $past(end_word));
        end
    end

    // Positions are derived from the fixed layouts. The induction checks
    // that the actual memory contents both imply and preserve this map.
    wire [7:0] frame = (TimerPin ? 2+2*Train : 7) + (second ? (Burst ? 5 : 7) : 0);
    wire [7:0] base = end_word ? Length-1 : pos == 0 ? 0 :
                      prefix ? (TimerPin ? 2*pos : pos[0] ? 3 : 5) :
                      data_cell ? frame+(Burst ? 2 : 3) :
                      cell_in_frame == 9 ? frame+(Burst ? 3 : 5) : frame;
    wire header = !TimerPin && (pos == 0 || (pos > Train && !Burst && cell_in_frame == 0));
    wire in_burst = data_cell && Burst;
    wire burst_wait = in_burst && (index != 0 || tick != 0);
    wire timer = !in_burst && tick >= 2 && !(header && tick == Width-1);
    wire [15:0] ticks_left = burst_wait ? (tick == 0 ? 1 : Width+(index != 7)-tick) :
                             timer ? Width-tick-header : 0;
    wire [7:0] address = (tick == 0 || in_burst) ? base :
                         (header && tick == Width-1) ? base+2 : base+1;
    wire [3:0] sent = index+(data_cell && tick != 0);
    wire [3:0] taken = Split ? index : sent;
    wire partial_shift = sent > 0 && taken < 8;
    wire in_loop = (!TimerPin && prefix) || (data_cell && !Burst);
    wire [7:0] iterations = prefix ? (Train+2-pos)>>1 : 8-index;
    wire [7:0] expected_payload = payload >> sent;
    wire used_first = second && !(in_burst && index == 7 && tick != 0) &&
                      cell_in_frame != 9 && !end_word;
    wire finished_first = in_burst && !second && index == 7 && tick != 0;
    wire first_stop = !second && pos == Train+10;

    always @(posedge clk) if (started) begin
        assert (pos <= Total && tick < Width && (!end_word || tick == 0));
        assert (!terminal || end_word);
        assert (pc < Length && pc == address && state == (terminal ? 2 : timer || burst_wait ? 1 : 0));
        assert (left == ticks_left && waiting == (TimerPin && timer));
        if (waiting) assert (pin == 7 && level && !skip && jump && failure == pc+1);
        assert (period == (burst_wait ? Width : Split && data_cell && timer ? 1 : 0));
        assert (active == partial_shift && bits == taken[2:0]);
        assert (prepared == (Split && data_cell && tick != 0) && phase == (Split && active));
        assert (slot == (Burst && (finished_first || first_stop || used_first)));
        if (active) assert (!msb && tx == 0 && rx == 1 && outgoing == expected_payload);
        assert (loop == in_loop && remaining == (loop ? iterations : 0));
        if (loop) assert (first == (prefix ? 3 : frame+3) && last == (prefix ? 7 : frame+5));
        assert (oe == (pos == 0 && tick == 0 ? 0 : 1) && value[7:1] == 0);
        if (tick != 0 || end_word) assert (value[0] == out_bit);
    end
endmodule
`default_nettype wire
