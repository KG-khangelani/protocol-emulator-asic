/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

module tt_um_khangelani_protocol_emulator (
    input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [7:0] uio_in, output wire [7:0] uio_out,
    output wire [7:0] uio_oe, input wire ena, input wire clk, input wire rst_n
);
    wire load_mode = ui_in[7];
    wire load_write = ui_in[6];
    wire load_register = ui_in[5];
    wire [4:0] byte_address = ui_in[4:0];
    wire [7:0] pc;
    wire [7:0] prefetch_pc;
    wire [1:0] state;
    wire [15:0] wait_left;
    wire [7:0] gpio_value;
    wire [7:0] gpio_oe;
    wire [7:0] program_loader_data_out;
    wire [7:0] register_data_out;
    wire [7:0] register_data_out_raw;
    wire [4:0] program_bank;
    wire [7:0] initialized_count;
    wire load_error;
    wire [7:0] cfg_top;
    wire [15:0] events;
    wire [23:0] frame_head;
    wire frame_op;
    wire [26:0] frame_word;
    wire [1:0] line_out;
    wire line_drive;
    wire [9:0] rx_front;
    wire [4:0] rx_count;
    wire [4:0] tx_count;
    wire [1:0] half_inputs;
    wire byte_new;
    wire [7:0] host_byte;
    reg next_alt;
    assign register_data_out = (byte_address == 5'd5) ? {3'd0, program_bank} :
                               (byte_address == 5'd6) ? pc :
                               (byte_address == 5'd7) ? 8'h23 :
                               (byte_address == 5'd8) ? cfg_top :
                               (byte_address == 5'd9) ? {load_error, 7'd0} :
                               (byte_address == 5'd10) ? {rx_count, rx_front[8], rx_front[9], events[10]} :
                               (byte_address == 5'd11) ? {tx_count, 1'b0, events[11], events[9]} :
                               (byte_address == 5'd12) ? events[7:0] :
                               (byte_address == 5'd13) ? events[15:8] :
                               (byte_address[4]) ? rx_front[7:0] : register_data_out_raw;
    wire [7:0] loader_data_out;
    wire [7:0] program_length;
    wire program_ready;
    wire [31:0] instruction;
    wire instruction_valid;
    wire [7:0] sampled_inputs;
    wire wait_is_input_status;
    wire [2:0] wait_pin_status;
    wire wait_level_status;
    wire wait_timeout_skip_status;
    wire wait_is_shift_status;
    wire loop_active_status;
    wire [7:0] loop_remaining_status;
    wire [7:0] loop_start_status;
    wire [7:0] loop_end_status;
    wire [7:0] tx_payload;
    wire [7:0] tx_payload_alt;
    wire [7:0] rx_result;
    wire rx_valid;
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
    wire engine_rst_n = rst_n && program_ready && !load_mode;
    wire program_store_selected = load_mode &&
                                  (!load_register || (byte_address == 5'd0) ||
                                   (byte_address == 5'd5));
    wire data_store_selected = load_mode && load_register;
    wire runtime_read = !load_mode && load_write && load_register;

    m1_program_store store (
        .clk(clk), .rst_n(rst_n), .ena(ena),
        .load_mode(program_store_selected), .load_write(load_write),
        .load_length(load_register), .load_bank(load_register && (byte_address == 5'd5)),
        .program_bank(program_bank), .initialized_count(initialized_count),
        .load_error(load_error),
        .byte_address(byte_address), .data_in(uio_in), .pc(pc), .prefetch_pc(prefetch_pc),
        .data_out(program_loader_data_out), .program_length(program_length),
        .program_ready(program_ready), .instruction(instruction),
        .instruction_valid(instruction_valid)
    );

    m1_data_store data_store (
        .clk(clk), .rst_n(rst_n), .ena(ena),
        .register_select(data_store_selected),
        .register_write(load_write), .register_address(byte_address),
        .live_alt(byte_new && next_alt), .live_byte(host_byte),
        .data_in(uio_in), .shift_result_write(shift_result_write),
        .shift_result_data(shift_result_data), .data_out(register_data_out_raw),
        .tx_payload(tx_payload), .tx_payload_alt(tx_payload_alt),
        .rx_result(rx_result), .rx_valid(rx_valid)
    );

    m1_input_sync input_sync (
        .clk(clk), .rst_n(rst_n), .async_in(uio_in), .sampled_in(sampled_inputs),
        .half_in(half_inputs)
    );

    m1_engine engine (
        .clk(clk), .rst_n(engine_rst_n), .ena(ena),
        .instruction(instruction), .instruction_valid(instruction_valid),
        .sampled_inputs(sampled_inputs), .tx_payload(tx_payload),
        .tx_payload_alt(tx_payload_alt),
        .events(events), .frame_head(frame_head),
        .frame_op(frame_op), .frame_word(frame_word),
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

    assign loader_data_out = (load_register && (byte_address != 5'd0)) ?
                             register_data_out : program_loader_data_out;
    // Host commands while running. Codes 001 (nibble) and 010 (command) carry
    // a toggle in bit 4. A value is accepted once seen equal on two samples.
    reg [7:0] host_a, host_b, host_c;
    reg nibble_seen, command_seen, pop_seen, nibble_high, next_last;
    reg [3:0] low_nibble;
    wire host_stable = host_b == host_c;
    wire nibble_new = host_stable && (host_c[7:5] == 3'b001) && (host_c[4] != nibble_seen);
    wire command_new = host_stable && (host_c[7:5] == 3'b010) && (host_c[4] != command_seen);
    wire pop_new = host_stable && (host_c[7:4] == 4'b0111) && (host_c[3] != pop_seen);
    assign byte_new = nibble_new && nibble_high;
    wire [3:0] command = host_c[3:0];
    always @(posedge clk) begin
        if (!engine_rst_n) begin
            host_a <= 8'd0; host_b <= 8'd0; host_c <= 8'd0;
            nibble_seen <= 1'b0; command_seen <= 1'b0; pop_seen <= 1'b0;
            nibble_high <= 1'b0; next_last <= 1'b0; next_alt <= 1'b0; low_nibble <= 4'd0;
        end else if (ena) begin
            host_a <= ui_in; host_b <= host_a; host_c <= host_b;
            if (nibble_new) begin
                nibble_seen <= host_c[4];
                nibble_high <= !nibble_high;
                if (!nibble_high) low_nibble <= host_c[3:0];
                else begin next_last <= 1'b0; next_alt <= 1'b0; end
            end
            if (command_new) begin
                command_seen <= host_c[4];
                if (command == 4'd1) next_last <= 1'b1;
                if (command == 4'd2) next_alt <= 1'b1;
                // Emptying the queue also forgets a half byte and both marks.
                if (command == 4'd6) begin
                    next_last <= 1'b0; next_alt <= 1'b0; nibble_high <= 1'b0;
                end
            end
            if (pop_new) pop_seen <= host_c[3];
        end
    end
    assign host_byte = {host_c[3:0], low_nibble};

    frame_unit frame (
        .clk(clk), .rst_n(rst_n), .ena(ena), .run(engine_rst_n),
        .cfg_write(load_mode && load_write && load_register && (byte_address == 5'd8)),
        .cfg_data(uio_in), .cfg_top(cfg_top),
        .line_same(sampled_inputs[1:0]), .line_split(sampled_inputs[3:2]),
        .line_half(half_inputs),
        .line_out(line_out), .line_drive(line_drive),
        .op(frame_op), .op_word(frame_word), .events(events), .head(frame_head),
        .host_push(byte_new && !next_alt), .host_last(next_last), .host_byte(host_byte),
        .host_pop(pop_new), .host_flush(command_new && (command == 4'd6)),
        .host_set(command_new && (command == 4'd4)),
        .host_clear(command_new && (command == 4'd5)),
        .host_set2(command_new && (command == 4'd7)),
        .host_clear2(command_new && (command == 4'd8)),
        .rx_front(rx_front), .rx_count(rx_count), .tx_count(tx_count)
    );

    assign uio_out = load_mode ? loader_data_out :
                     line_drive ? {gpio_value[7:2], line_out} : gpio_value;
    assign uio_oe = load_mode ? (load_write ? 8'h00 : 8'hff) :
                    line_drive ? {gpio_oe[7:2], 2'b11} : gpio_oe;
    assign uo_out = runtime_read ? register_data_out : {state, program_ready, pc[4:0]};
    wire _unused = &{wait_left, program_length, wait_is_input_status,
                     wait_pin_status, wait_level_status,
                     wait_timeout_skip_status, loop_active_status,
                     loop_remaining_status, loop_start_status, loop_end_status,
                     rx_result, rx_valid, initialized_count, shift_active_status,
                     shift_bits_done_status, shift_msb_first_status,
                     shift_tx_pin_status, shift_rx_pin_status,
                     shift_tx_data_status, shift_rx_data_status,
                     wait_is_shift_status, shift_burst_status,
                     shift_period_status, shift_tx_slot_status, 1'b0};
endmodule

`default_nettype wire
