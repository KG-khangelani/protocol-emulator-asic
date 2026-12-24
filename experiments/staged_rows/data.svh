/* SPDX-License-Identifier: Apache-2.0 */
// Predict both post-edge destinations from raw word bits, current
// scratch and synchronized pins without using either DUT strobe.
wire [24:0] f_data = {tx_payload, tx_payload_alt, rx_result, rx_valid};
wire f_take = rst_n && ena && !ui_in[7] && program_ready && instruction_valid &&
              state < 2 && instruction[12:8] == 5'h1b;
reg [24:0] f_next_data;
reg [7:0] f_sample;
always @* begin
    f_sample = scratch;
    f_sample[instruction[4:2]] = sampled_inputs[instruction[7:5]];
    f_next_data = f_data;
    if (!rst_n) f_next_data = 0;
    else if (ena && ui_in == 8'he1)
        f_next_data = {uio_in, tx_payload_alt, rx_result, 1'b0};
    else if (ena && ui_in == 8'he4)
        f_next_data = {tx_payload, uio_in, rx_result, 1'b0};
    else if (f_take) begin
        if (instruction[0]) f_next_data[24:17] = scratch;
        if (instruction[1]) f_next_data[8:0] = {f_sample, 1'b1};
    end
    assert (stage_write == (f_take && instruction[0]));
    assert (shift_result_write == (f_take && instruction[1]));
    if (f_take) assert (shift_result_data == f_sample);
    assert (engine_rst_n == (rst_n && !ui_in[7] && program_ready));
    if (!engine_rst_n) assert (prefetch_pc == 0 && !shift_result_write && !stage_write);
    if (f_started && pc == 255) assert (!shift_result_write && !stage_write);
end

reg [1:0] f_history = 0;
always @(posedge clk) begin
    f_history <= {f_history[0], 1'b1};
    if (f_started) begin
        assert (f_data == $past(f_next_data));
        if ($past(f_take)) assert (scratch == $past(f_sample));
        if (!$past(engine_rst_n))
            assert (state == 0 && pc == 0 && gpio_value == 0 && gpio_oe == 0 && wait_left == 0);
    end
    if (f_history[1]) begin
        if ($past(rst_n) && $past(rst_n, 2)) assert (sampled_inputs == $past(uio_in, 2));
        else assert (sampled_inputs == 0);
    end
end
