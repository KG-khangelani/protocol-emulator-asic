/* SPDX-License-Identifier: Apache-2.0 */
// Inside the generated public top. No overrides of store or engine signals.
// Predict metadata from raw pins, independent of the store's decode.
wire [22:0] f_meta =
    {initialized_count, program_bank, program_length, program_ready, load_error};
wire [7:0] f_i = {program_bank, ui_in[4:2]};
reg [22:0] f_next_meta;
always @* begin
    f_next_meta = f_meta;
    if (!rst_n) f_next_meta = 0;
    else if (ena && !load_error) begin
        if (ui_in == 8'he5) begin
            if (uio_in < 32) f_next_meta = {initialized_count, uio_in[4:0], 10'd0};
            else f_next_meta = {initialized_count, 15'd1};
        end else if (ui_in == 8'he0) begin
            if (uio_in > 0 && uio_in <= initialized_count)
                f_next_meta = {initialized_count, 5'd0, uio_in, 2'b10};
            else f_next_meta = {initialized_count, 15'd1};
        end else if (ui_in[7:5] == 3'b110) begin
            if (f_i < initialized_count)
                f_next_meta = {initialized_count, program_bank, program_length, 2'd0};
            else if (f_i == initialized_count && f_i != 255)
                f_next_meta = {initialized_count + 8'd1, program_bank, program_length, 2'd0};
            else f_next_meta = {initialized_count, 15'd1};
        end
    end
end

reg f_started = 1'b0;
always @(posedge clk) begin
    if (!f_started) assume (!rst_n);
    f_started <= 1;
    if (f_started) begin
        assert (f_meta == $past(f_next_meta));
        assert (pc == $past(prefetch_pc));
        if (!$past(engine_rst_n)) assert (pc == 0 && state == 0);
        else if (!$past(ena)) assert (pc == $past(pc) && state == $past(state));
        else if ($past(state == 0 && !instruction_valid))
            assert (state == 3 && pc == $past(pc));
        if ($past(engine_rst_n && ena && pc == 255))
            assert (pc == 255 && state == 3);
    end
end

always @* begin
    assert (program_store_selected == (ui_in[7] &&
        (!ui_in[5] || ui_in[4:0] == 0 || ui_in[4:0] == 5)));
    assert (byte_address == ui_in[4:0] && load_register == ui_in[5] && load_write == ui_in[6]);
    if (f_started) begin
        assert (program_length <= initialized_count);
        if (program_ready) assert (program_length != 0 && !load_error);
        assert (instruction_valid == (program_ready && pc < program_length));
        if (state == 1) assert (instruction_valid);
        if (pc == 255) begin
            assert (state == 0 || state == 3);
            assert (!instruction_valid && instruction == 0);
        end
        if (loop_active_status)
            assert (loop_start_status != 0 && loop_start_status <= pc && pc < loop_end_status);
        if (engine_rst_n && ena && state == 0 && instruction_valid &&
            pc == 254 && instruction[31:24] == 0 && !loop_active_status)
            assert (prefetch_pc == 255);

        if (ui_in[7:5] == 3'b101) begin
            case (ui_in[4:0])
                0: assert (uio_out == program_length);
                5: assert (uio_out == program_bank);
                6: assert (uio_out == pc);
                7: assert (uio_out == F_ABI);
                8: assert (uio_out == initialized_count);
                9: assert (uio_out == load_error);
            endcase
        end
        if (ui_in[7:5] == 3'b100) assert (uio_out == program_loader_data_out);
        if (ui_in == 8'h67) assert (uo_out == F_ABI);
    end
end
