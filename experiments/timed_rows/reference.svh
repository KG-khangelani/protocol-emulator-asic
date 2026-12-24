/* SPDX-License-Identifier: Apache-2.0 */
// Independent single-step oracle. Only the instruction and module ports
// are used. Allow any initial Q, raw word, enable, reset and input vector.
wire [7:0] f_true = instruction[31:24], f_false = instruction[23:16];
wire f_pin_a = sampled_inputs[instruction[15:13]];
wire f_pin_b = sampled_inputs[instruction[9:7]];
wire [2:0] f_pin = instruction[7:5], f_bit = instruction[4:2];
wire [7:0] f_tx = instruction[1] ? tx_payload_alt : tx_payload;
wire [49:0] f_q = {pc, state, wait_left, gpio_value, gpio_oe, scratch};
reg [7:0] f_pc, f_value, f_oe, f_temp;
reg [1:0] f_mode;
reg [15:0] f_left;
reg f_write, f_bad, f_success, f_done, f_stop;
reg [16:0] f_clocks;
wire [49:0] f_result = {f_pc, f_mode, f_left, f_value, f_oe, f_temp};
always @* begin
    f_clocks = (1 + instruction[8:0]) * (instruction[9] ? 128 : 1);
    if (instruction[12:11] == 2)
        f_clocks = (1 + instruction[3:0]) * (instruction[4] ? 8 : 1);
    if (state == 1) f_clocks = wait_left;
    f_pc = pc;
    f_mode = state;
    f_left = wait_left;
    f_value = gpio_value;
    f_oe = gpio_oe;
    f_temp = scratch;
    f_write = 0;
    f_bad = 0;
    f_stop = 0;
    f_success = f_pin_a;
    f_done = f_clocks == 1;
    if (!rst_n) begin
        f_pc = 0;
        f_mode = 0;
        f_left = 0;
        f_value = 0;
        f_oe = 0;
        f_temp = 0;
    end else if (ena && (state == 0 || state == 1)) begin
        if (!instruction_valid) f_bad = 1;
        else case (instruction[12:11])
            0: f_bad = instruction[10];
            1: begin
                f_success = f_pin_a == instruction[10];
                if (f_success) f_done = 1;
            end
            2: begin
                if (f_pin_b == instruction[5]) begin
                    f_done = 1;
                    f_success = 0;
                end else if (instruction[10]) begin
                    f_success = f_pin_a == instruction[6];
                    if (!f_success) f_done = 1;
                end else begin
                    f_success = f_pin_a == instruction[6];
                    if (f_success) f_done = 1;
                end
            end
            3: begin
                f_done = 1;
                case (instruction[10:8])
                    0: begin
                        f_value = instruction[7:0];
                        f_oe = instruction[7:0];
                    end
                    1: begin
                        f_bad = instruction[4:0] > 2;
                        f_value[f_pin] = instruction[4:0] == 2;
                        f_oe[f_pin] = instruction[4:0] != 0;
                    end
                    2: begin
                        f_oe[f_pin] = !instruction[0] || !f_tx[f_bit];
                        f_value[f_pin] = f_tx[f_bit] && f_oe[f_pin];
                    end
                    3: begin
                        f_bad = instruction[0];
                        f_temp[f_bit] = sampled_inputs[f_pin];
                        f_write = instruction[1];
                    end
                    4: begin
                        f_success = instruction[7:0] == scratch;
                        if (f_success) f_temp = 0;
                        else f_temp = scratch + 1'b1;
                    end
                    5: f_temp = instruction[7:0];
                    6: begin
                        f_stop = 1;
                        f_bad = instruction[7:0] != 0;
                    end
                    7: begin
                        f_success = 1;
                        f_bad = instruction[15:13] != 0;
                        f_oe = f_false;
                        f_value = f_false & instruction[7:0];
                    end
                endcase
            end
        endcase
        if (f_bad) begin
            f_mode = 3;
            f_write = 0;
            f_left = 0;
            f_value = 0;
            f_oe = 0;
            f_temp = scratch;
        end else if (f_stop) begin
            f_mode = 2;
            f_left = 0;
        end else if (f_done) begin
            f_pc = f_success ? f_true : f_false;
            f_mode = 0;
            f_left = 0;
        end else begin
            f_mode = 1;
            f_left = f_clocks - 1;
        end
    end
    assert (prefetch_pc == f_pc);
    assert (shift_result_write == f_write);
    if (f_write) assert (shift_result_data == f_temp);
end
reg f_past = 0;
always @(posedge clk) begin
    f_past <= 1;
    if (f_past) assert (f_q == $past(f_result));
end
