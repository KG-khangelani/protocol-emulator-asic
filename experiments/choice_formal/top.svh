/* SPDX-License-Identifier: Apache-2.0 */
// Complements the E0118 top properties. These expectations are derived
// directly from the public pins and the engine's actual result-write pair.
wire [24:0] f_data = {tx_payload, tx_payload_alt, rx_result, rx_valid};
reg [24:0] f_next_data;
always @* begin
    f_next_data = f_data;
    if (!rst_n) f_next_data = 0;
    else if (ena && ui_in == 8'he1)
        f_next_data = {uio_in, tx_payload_alt, rx_result, 1'b0};
    else if (ena && ui_in == 8'he4)
        f_next_data = {tx_payload, uio_in, rx_result, 1'b0};
    else if (shift_result_write)
        f_next_data = {tx_payload, tx_payload_alt, shift_result_data, 1'b1};

    assert (engine_rst_n == (rst_n && !ui_in[7] && program_ready));
    if (!engine_rst_n) assert (prefetch_pc == 0 && !shift_result_write);
    if (f_started && pc == 255) assert (!shift_result_write);
end

reg [1:0] f_history = 0;
always @(posedge clk) begin
    f_history <= {f_history[0], 1'b1};
    if (f_started) begin
        assert (f_data == $past(f_next_data));
        if (!$past(engine_rst_n))
            assert (state == 0 && pc == 0 && gpio_value == 0 && gpio_oe == 0 && wait_left == 0);
    end
    if (f_history[1]) begin
        if ($past(rst_n) && $past(rst_n, 2)) assert (sampled_inputs == $past(uio_in, 2));
        else assert (sampled_inputs == 0);
    end
end
