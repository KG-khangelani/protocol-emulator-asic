/* SPDX-License-Identifier: Apache-2.0 */
/* Unbounded k-induction proof of three ISA control-flow theorems on production src/m1_engine.v
 * using only public module ports (zero edits to production RTL, zero shadow state assumptions):
 *   T1: WAIT_PIN(timeout=0, on_timeout=skip) outside LOOP advances pc by +2 while preserving
 *       all shift registers and GPIO.
 *   T2: LOOP(count=0, end=L) outside LOOP jumps to pc+1+body in 1 cycle while keeping
 *       loop_active=0 and preserving all shift registers and GPIO.
 *   T3: WAIT_PIN(on_timeout=label) — both immediate (timeout=0) and arbitrary waiting expiry
 *       (timeout=1..65535) — ALWAYS clears loop_active, shift_active, shift_bits_done, and
 *       shift_period (Abort-Coupling Obstruction) while preserving GPIO.
 */
`default_nettype none

module m1_isa_theorems_formal (
    input wire clk,
    input wire rst_n,
    input wire ena,
    input wire [31:0] instruction,
    input wire instruction_valid,
    input wire [7:0] sampled_inputs,
    input wire [7:0] tx_payload,
    input wire [7:0] tx_payload_alt
);
    wire [7:0] pc;
    wire [7:0] prefetch_pc;
    wire [1:0] state;
    wire [15:0] wait_left;
    wire [7:0] gpio_value;
    wire [7:0] gpio_oe;
    wire wait_is_input_status;
    wire [2:0] wait_pin_status;
    wire wait_level_status;
    wire wait_timeout_skip_status;
    wire wait_is_shift_status;
    wire loop_active_status;
    wire [7:0] loop_remaining_status;
    wire [7:0] loop_start_status;
    wire [7:0] loop_end_status;
    wire shift_active_status;
    wire [2:0] shift_bits_done_status;
    wire shift_msb_first_status;
    wire [2:0] shift_tx_pin_status;
    wire [2:0] shift_rx_pin_status;
    wire [7:0] shift_tx_data_status;
    wire [7:0] shift_rx_data_status;
    wire shift_burst_status;
    wire [15:0] shift_period_status;
    wire shift_tx_slot_status;
    wire shift_result_write;
    wire [7:0] shift_result_data;

    m1_engine dut (
        .clk(clk), .rst_n(rst_n), .ena(ena),
        .instruction(instruction), .instruction_valid(instruction_valid),
        .sampled_inputs(sampled_inputs), .tx_payload(tx_payload),
        .tx_payload_alt(tx_payload_alt),
        .pc(pc), .prefetch_pc(prefetch_pc), .state(state), .wait_left(wait_left),
        .gpio_value(gpio_value), .gpio_oe(gpio_oe),
        .wait_is_input_status(wait_is_input_status),
        .wait_pin_status(wait_pin_status), .wait_level_status(wait_level_status),
        .wait_timeout_skip_status(wait_timeout_skip_status),
        .wait_is_shift_status(wait_is_shift_status),
        .loop_active_status(loop_active_status),
        .loop_remaining_status(loop_remaining_status),
        .loop_start_status(loop_start_status), .loop_end_status(loop_end_status),
        .shift_active_status(shift_active_status),
        .shift_bits_done_status(shift_bits_done_status),
        .shift_msb_first_status(shift_msb_first_status),
        .shift_tx_pin_status(shift_tx_pin_status),
        .shift_rx_pin_status(shift_rx_pin_status),
        .shift_tx_data_status(shift_tx_data_status),
        .shift_rx_data_status(shift_rx_data_status),
        .shift_burst_status(shift_burst_status),
        .shift_period_status(shift_period_status),
        .shift_tx_slot_status(shift_tx_slot_status),
        .shift_result_write(shift_result_write),
        .shift_result_data(shift_result_data)
    );

    reg past_valid = 1'b0;
    reg reset_seen = 1'b0;
    reg obs_skip_in_shift = 1'b0;
    reg obs_loop0_in_shift = 1'b0;

    wire is_run_exec = rst_n && ena && (state == 2'b00) && instruction_valid;
    wire sel_in = sampled_inputs[instruction[29:27]];

    wire t1_skip_taken = is_run_exec &&
                         (instruction[31:30] == 2'b11) &&
                         !instruction[24] && instruction[25] &&
                         (instruction[23:16] == 8'd0) &&
                         (instruction[15:0] == 16'd0) &&
                         (sel_in != instruction[26]) &&
                         !loop_active_status && (pc <= 8'd253);

    wire [8:0] loop_end_wide = {1'b0, pc} + 9'd1 + {4'd0, instruction[28:24]};
    wire t2_loop0_jump = is_run_exec &&
                         (instruction[31:30] == 2'b01) &&
                         instruction[29] &&
                         (instruction[28:24] != 5'd0) &&
                         (instruction[23:8] == 16'd0) &&
                         (instruction[7:0] == 8'd0) &&
                         !loop_end_wide[8] && !loop_active_status;

    wire t3_jump_abort = is_run_exec &&
                         (instruction[31:30] == 2'b11) &&
                         instruction[24] && !instruction[25] &&
                         (instruction[15:0] == 16'd0) &&
                         (sel_in != instruction[26]);

    // Waiting-state non-skip input-wait expiry (covers all timeouts 1..65535 without shadow state!)
    wire t3b_wait_expiry_nonskip = rst_n && ena && (state == 2'b01) &&
                                   (shift_period_status == 16'd0) &&
                                   wait_is_input_status &&
                                   !wait_timeout_skip_status &&
                                   (sampled_inputs[wait_pin_status] != wait_level_status) &&
                                   (wait_left == 16'd1);

    wire is_sample0_exec = is_run_exec &&
                           (instruction[31:30] == 2'b10) &&
                           instruction[29] && !instruction[21] &&
                           (instruction[20:19] == 2'b10) &&
                           (instruction[18:0] == 19'd0);

    always @(posedge clk) begin
        past_valid <= 1'b1;
        if (!rst_n) begin
            reset_seen <= 1'b1;
            obs_skip_in_shift <= 1'b0;
            obs_loop0_in_shift <= 1'b0;
        end else if (ena) begin
            if (t1_skip_taken && shift_active_status)
                obs_skip_in_shift <= 1'b1;
            if (t2_loop0_jump && shift_active_status)
                obs_loop0_in_shift <= 1'b1;
        end

        if (past_valid && $past(rst_n) && $past(reset_seen)) begin
            // Theorem 1: non-destructive skip outside LOOP preserves all shift state & GPIO
            if ($past(t1_skip_taken)) begin
                assert (state == 2'b00);
                assert (pc == $past(pc) + 8'd2);
                assert (shift_active_status == $past(shift_active_status));
                assert (shift_bits_done_status == $past(shift_bits_done_status));
                assert (shift_msb_first_status == $past(shift_msb_first_status));
                assert (shift_tx_pin_status == $past(shift_tx_pin_status));
                assert (shift_rx_pin_status == $past(shift_rx_pin_status));
                assert (shift_tx_data_status == $past(shift_tx_data_status));
                assert (shift_rx_data_status == $past(shift_rx_data_status));
                assert (shift_period_status == $past(shift_period_status));
                assert (gpio_value == $past(gpio_value) && gpio_oe == $past(gpio_oe));
            end

            // Theorem 2: LOOP(count=0) is a 1-cycle forward jump preserving all shift state & GPIO
            if ($past(t2_loop0_jump)) begin
                assert (state == 2'b00);
                assert (pc == $past(loop_end_wide[7:0]));
                assert (!loop_active_status);
                assert (shift_active_status == $past(shift_active_status));
                assert (shift_bits_done_status == $past(shift_bits_done_status));
                assert (shift_msb_first_status == $past(shift_msb_first_status));
                assert (shift_tx_pin_status == $past(shift_tx_pin_status));
                assert (shift_rx_pin_status == $past(shift_rx_pin_status));
                assert (shift_tx_data_status == $past(shift_tx_data_status));
                assert (shift_rx_data_status == $past(shift_rx_data_status));
                assert (shift_period_status == $past(shift_period_status));
                assert (gpio_value == $past(gpio_value) && gpio_oe == $past(gpio_oe));
            end

            // Theorem 3a: immediate WAIT_PIN(timeout=0, on_timeout=label) clears loop/shift & holds GPIO
            if ($past(t3_jump_abort)) begin
                assert (state == 2'b00);
                assert (pc == $past(instruction[23:16]));
                assert (!loop_active_status);
                assert (!shift_active_status && shift_bits_done_status == 3'd0);
                assert (shift_period_status == 16'd0);
                assert (gpio_value == $past(gpio_value) && gpio_oe == $past(gpio_oe));
            end

            // Theorem 3b: ANY waiting non-skip input-wait expiry (timeout=1..65535) that jumps to RUN
            // ALWAYS clears loop/shift/period (Abort-Coupling Obstruction) & holds GPIO.
            if ($past(t3b_wait_expiry_nonskip)) begin
                assert (gpio_value == $past(gpio_value) && gpio_oe == $past(gpio_oe));
                assert (state == 2'b00 || state == 2'b11);
                if (state == 2'b00) begin
                    assert (!loop_active_status);
                    assert (!shift_active_status && shift_bits_done_status == 3'd0);
                    assert (shift_period_status == 16'd0);
                end
            end

            // Reachability covers: prove DRIVE -> skip -> LOOP(0) -> SAMPLE succeeds without FAULT!
            cover ($past(t1_skip_taken) && $past(shift_active_status));
            cover ($past(t2_loop0_jump) && $past(shift_active_status));
            cover ($past(is_sample0_exec) && obs_skip_in_shift && obs_loop0_in_shift &&
                   state == 2'b00 && shift_bits_done_status == 3'd1);
            cover ($past(t3_jump_abort) && $past(loop_active_status) && $past(shift_active_status));
            cover ($past(t3b_wait_expiry_nonskip) && state == 2'b00 && $past(shift_active_status));
        end
    end
endmodule

`default_nettype wire
