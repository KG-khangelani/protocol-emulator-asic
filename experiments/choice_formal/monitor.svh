/* SPDX-License-Identifier: Apache-2.0 */
// A reference clock counts enabled edges, independently of wait_left.
// Record an absolute deadline modulo 1024. The largest wait is 512 clocks.
reg f_seen = 0;
reg f_busy;
reg [9:0] f_time, f_due;
reg [7:0] f_origin, f_equal, f_different;
reg [2:0] f_pin;
reg f_level;
reg [15:0] f_outputs;
wire f_issue = rst_n && ena && state == 0 && instruction_valid &&
               (instruction & 32'hc3000000) == 32'hc3000000;
wire [9:0] f_total = 2 * ({2'd0, instruction[7:0]} + 10'd1);
wire [9:0] f_countdown = f_due - f_time + 10'd1;
wire f_match = ((sampled_inputs >> f_pin) & 8'd1) == {7'b0, f_level};
wire [7:0] f_target = f_match ? f_equal : f_different;
wire f_last = f_due == f_time;
wire f_clear = !loop_active_next && loop_remaining_next == 0 && loop_end_next == 0 &&
               !shift_active_next && !phase_active_next && !phase_prepared_next &&
               shift_bits_done_next == 0 && shift_period_next == 0;

always @(posedge clk) begin
    if (!rst_n) begin
        f_seen <= 1;
        f_busy <= 0;
        f_time <= 0;
    end else if (ena) begin
        f_time <= f_time + 10'd1;
        if (f_issue) begin
            f_busy <= 1;
            f_due <= f_time + f_total - 10'd1;
            f_origin <= pc;
            f_outputs <= {gpio_value, gpio_oe};
            f_pin <= instruction[29:27];
            f_level <= instruction[26];
            f_equal <= instruction[15:8];
            f_different <= instruction[23:16];
        end else if (f_last) f_busy <= 0;
    end
    if (f_seen && $past(rst_n && ena && f_busy && f_last)) begin
        assert (state == 0 && pc == $past(f_target));
        assert (!f_busy && !wait_is_input && !f_tags && wait_left == 0);
        assert (loop_start == 0 && wait_failure_pc == 0);
    end
end

always @* begin
    if (!rst_n) assert (f_d == 0 && prefetch_pc == 0 && !shift_result_write);
    else if (!ena) assert (f_d == f_q && prefetch_pc == pc && !shift_result_write);
    if (f_issue) begin
        assert (f_total >= 2 && f_total <= 512 && !f_total[0]);
        assert (state_next == 1 && prefetch_pc == pc && wait_left_next + 1 == f_total);
        assert (wait_is_input_next && wait_timeout_skip_next && wait_timeout_jump_next);
        assert (loop_start_next == instruction[15:8] && wait_failure_pc_next == instruction[23:16]);
        assert (wait_pin_next == instruction[29:27] && wait_level_next == instruction[26]);
        assert (f_clear && !shift_result_write);
        assert (gpio_oe_next == gpio_oe && gpio_value_next == gpio_value);
    end
    if (f_seen) begin
        assert (f_tags == f_busy && f_pending == f_busy);
        if (f_busy) begin
            assert (state == 1 && pc == f_origin && wait_is_input);
            assert (f_countdown >= 1 && f_countdown <= 511 && wait_left == f_countdown);
            assert (loop_start == f_equal && wait_failure_pc == f_different);
            assert (wait_pin == f_pin && wait_level == f_level);
            assert (!loop_active && loop_remaining == 0 && loop_end == 0);
            assert (!phase_active && !phase_prepared && !shift_active);
            assert (shift_bits_done == 0 && shift_period == 0);
            assert ({gpio_value, gpio_oe} == f_outputs && !shift_result_write);
            if (rst_n) begin
                assert (f_clear && {gpio_value_next, gpio_oe_next} == f_outputs);
                if (ena && f_last) begin
                    assert (prefetch_pc == f_target && state_next == 0 && wait_left_next == 0);
                    assert (!wait_is_input_next && !wait_timeout_jump_next && !wait_timeout_skip_next);
                    assert (loop_start_next == 0 && wait_failure_pc_next == 0);
                end else begin
                    assert (prefetch_pc == f_origin && state_next == 1);
                    assert (wait_left_next == f_countdown - ena);
                end
            end
        end
    end
end
