// SPDX-License-Identifier: Apache-2.0
// Unbounded sequences of selected prefixes and fresh requests. The peer
// depends solely on its own timer. All inputs here are already synchronized.
`default_nettype none
module stream(input wire clk, input wire [7:0] fresh, input wire extend, interrupt);
    (* anyconst *) reg [7:0] reply;
    localparam [2:0] Reset=0, Boot=1, Active=2, Abort=3, Finish=4;
    reg [2:0] mode=Reset;
    reg [4:0] half=0;
    reg [3:0] age=0;
    reg [7:0] request;
    reg parked;
    reg seen_abort=0;
    wire [2:0] index = 7 - half[3:1];
    wire odd = half[0];
    wire last = half == 16;
    wire allowed = (half != 0 || age >= 5) && (!last || age == 0);
    wire cut = mode == Active && allowed && interrupt;
    wire selected = mode == Active && !cut;
    wire old_sck = age == 0 ? !odd : odd;
    wire sck = cut ? old_sck : mode == Abort ? (age < 4 && parked) : (selected && odd);
    wire [7:0] pins = {5'b0, !selected, !last && request[index], sck};
    reg [31:0] instruction;
    wire [7:0] pc, value, oe, data, rx, tx, failure;
    wire [1:0] state;
    wire [2:0] bits, tx_pin, rx_pin, pin;
    wire [15:0] left, period;
    wire write, shift, msb, loop, input_wait, level, skip, jump, phase, prepared;
    `include "image.vh"
    m1_engine dut (
        .clk(clk), .rst_n(mode != Reset), .ena(1'b1), .instruction(instruction),
        .instruction_valid(pc < Length), .sampled_inputs(pins), .tx_payload(reply),
        .tx_payload_alt(8'b0), .state(state), .pc(pc), .gpio_value(value), .gpio_oe(oe),
        .shift_result_write(write), .shift_result_data(data), .shift_rx_data_status(rx),
        .shift_tx_data_status(tx), .shift_bits_done_status(bits), .shift_active_status(shift),
        .shift_msb_first_status(msb), .shift_tx_pin_status(tx_pin), .shift_rx_pin_status(rx_pin),
        .shift_period_status(period), .loop_active_status(loop), .wait_left(left),
        .wait_is_input_status(input_wait), .wait_pin_status(pin), .wait_level_status(level),
        .wait_timeout_skip_status(skip), .wait_timeout_jump(jump), .wait_failure_pc(failure),
        .phase_active(phase), .phase_prepared(prepared)
    );
    wire [3:0] sent = last ? 8 : half[4:1] + (odd || age >= 3);
    wire [7:0] first = 2 + 13*half[4:1];
    wire [7:0] live = (reply >> (8-sent)) & 1;
    wire idle = pc == 1 && (state == 0 || (state == 1 && left >= 70));
    always @(posedge clk) begin
        case (mode)
            Reset: begin mode <= Boot; age <= 0; half <= 0; end
            Boot: begin mode <= Active; request <= fresh; end
            Active: if (cut) begin
                parked <= old_sck;
                mode <= Abort;
                age <= 1;
                seen_abort <= 1;
            end else if (age == 15 || (!last && age == 14 && !extend)) begin
                age <= 0;
                if (last) mode <= Finish;
                else half <= half + 1'b1;
            end else age <= age + 1'b1;
            Abort: if (age == 7) begin
                mode <= Active;
                half <= 0;
                age <= 0;
                request <= fresh;
            end else age <= age + 1'b1;
            Finish: if (age < 3) age <= age + 1'b1;
        endcase
        if (mode != Reset) begin
            assert (mode <= Finish && half <= 16);
            assert (pc < Length && state != 3 && !loop && !phase && !prepared && period == 0);
            if (state == 1) begin
                assert (instruction[31:30] == 3 && input_wait && left != 0 && left <= instruction[15:0]);
                assert (pin == instruction[29:27] && level == instruction[26]);
                assert (jump == instruction[24] && skip == instruction[25]);
                if (jump) assert (failure == instruction[23:16]);
            end
        end
        if (mode == Boot)
            assert (half == 0 && age == 0 && pc == 0 && state == 0 &&
                    bits == 0 && !shift && oe == 0 && value == 0);
        if (mode == Active) begin
            assert (state < 2 && value[7:4] == 0 && value[2:0] == 0);
            assert (write == (half == 14 && age == 2));
            if (write) assert (data == request);
            if (sent == 0 || (last && age >= 3)) assert (oe == 48 && value == 0);
            else assert (oe == 56 && value == (live << 3));
            assert (bits == sent[2:0] && shift == (sent > 0 && sent < 8));
            if (shift) begin
                assert (msb && tx_pin == 3 && rx_pin == 1);
                assert (tx == (reply << sent) && rx == (request >> (8-sent)));
            end
            if (age == 0) begin
                if (half == 0) assert (idle);
                else assert (pc == first + (odd ? 6 : -1) && (state == 0 || left == 1));
            end else if (last) begin
                if (age <= 3) assert (pc == 105 + age && state == 0);
                else assert (pc == 108 && state == 1 && left == 84-age);
            end else if (age <= 2 + !odd) begin
                assert (state == 0 && pc == first + (odd ? 6 : -1) + age);
            end else if (age <= 12) begin
                assert (state == 1 && pc == first + (odd ? 8 : 2) && left == 13-age);
            end else assert (state == 0 && pc == first + (odd ? 10 : 4) + age-13);
        end
        if (mode == Abort) begin
            assert (age >= 1 && age <= 7 && state < 2 && !(|value[7:4]));
            if (age >= 4) assert (value == 0 && oe == 48);
            if (age >= 5) assert (idle && !shift && bits == 0 && (state == 0 || left >= 83-age));
        end
        if (mode == Finish) begin
            assert (age <= 3 && last && oe == 48 && !shift && !write);
            assert (value == (age >= 2 ? 16 : 0));
            if (age == 0) assert (pc == 108 && state == 1 && left == 68);
            if (age == 1) assert (pc == 109 && state == 0);
            if (age >= 2) assert (pc == 110 && state == (age == 3 ? 2 : 0));
        end
        cover (mode == Abort && age == 7);
        cover (mode == Finish && age == 3 && seen_abort);
        cover (cut && last);
    end
endmodule
`default_nettype wire
