/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// Two equal channels. Channel A sees the bidirectional pins as they are.
// Channel B sees them turned by four, so its pin 0 is UIO4. Any program runs
// on either channel without a change. See docs/specs/two-channel.md.
module tt_um_khangelani_protocol_emulator #(
    parameter integer CHANNELS = 2, parameter integer AW = 6
) (
    input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [7:0] uio_in, output wire [7:0] uio_out,
    output wire [7:0] uio_oe, input wire ena, input wire clk, input wire rst_n
);
    wire load_mode = ui_in[7];
    wire load_write = ui_in[6];
    wire load_register = ui_in[5];
    wire [4:0] byte_address = ui_in[4:0];
    wire runtime_read = !load_mode && load_write && load_register;
    reg chosen_b;
    wire [7:0] register_a, register_b, loader_a, loader_b, status_a, status_b;
    wire [2:0] summary_a, summary_b;
    wire ready_a, ready_b;

    // Live host commands. Codes 001 (nibble) and 010 (command) carry a toggle in
    // bit 4. A value is accepted once seen equal on two samples.
    reg [7:0] host_a, host_b, host_c;
    reg nibble_seen, command_seen, pop_seen, nibble_high, next_last, next_alt;
    reg [3:0] low_nibble;
    wire host_run = rst_n && !load_mode && (ready_a || ready_b);
    wire host_stable = host_b == host_c;
    wire nibble_new = host_stable && (host_c[7:5] == 3'b001) && (host_c[4] != nibble_seen);
    wire command_new = host_stable && (host_c[7:5] == 3'b010) && (host_c[4] != command_seen);
    wire pop_new = host_stable && (host_c[7:4] == 4'b0111) && (host_c[3] != pop_seen);
    wire byte_new = nibble_new && nibble_high;
    wire [3:0] command = host_c[3:0];
    always @(posedge clk) begin
        if (!host_run) begin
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
                // Emptying a queue or changing channel also forgets half a byte and both marks.
                if ((command == 4'd6) || (command == 4'd9) || (command == 4'd10)) begin
                    next_last <= 1'b0; next_alt <= 1'b0; nibble_high <= 1'b0;
                end
            end
            if (pop_new) pop_seen <= host_c[3];
        end
    end
    // The host talks to one channel at a time.
    always @(posedge clk)
        if (!rst_n) chosen_b <= 1'b0;
        else if (ena) begin
            if (load_mode && load_write && load_register && (byte_address == 5'd14)) chosen_b <= uio_in[0];
            else if (host_run && command_new && (command == 4'd9)) chosen_b <= 1'b0;
            else if (host_run && command_new && (command == 4'd10)) chosen_b <= 1'b1;
        end

    wire a_give, a_last, a_ok, a_flag, b_give, b_last, b_ok, b_flag;
    wire [7:0] a_byte, b_byte, a_out, a_oe, b_out, b_oe;
    channel #(.AW(AW)) a (
        .clk(clk), .rst_n(rst_n), .ena(ena), .load_mode(load_mode), .load_write(load_write),
        .load_register(load_register), .byte_address(byte_address), .load_data(uio_in), .chosen(!chosen_b),
        .register_out(register_a), .loader_out(loader_a), .status_out(status_a), .summary(summary_a), .ready(ready_a),
        .host_push(byte_new && !chosen_b), .host_alt(next_alt), .host_last(next_last), .host_byte({host_c[3:0], low_nibble}),
        .host_pop(pop_new && !chosen_b), .host_command(command_new && !chosen_b), .command(command),
        .peer_give(a_give), .peer_last(a_last), .peer_byte(a_byte), .peer_ok(b_ok),
        .from_peer(b_give), .from_peer_last(b_last), .from_peer_byte(b_byte), .from_peer_ok(a_ok),
        .peer_flag(b_flag), .flag_out(a_flag),
        .pin_in(uio_in), .pin_out(a_out), .pin_oe(a_oe)
    );
    generate if (CHANNELS == 2) begin : two
        channel #(.AW(AW)) b (
            .clk(clk), .rst_n(rst_n), .ena(ena), .load_mode(load_mode), .load_write(load_write),
            .load_register(load_register), .byte_address(byte_address), .load_data(uio_in), .chosen(chosen_b),
            .register_out(register_b), .loader_out(loader_b), .status_out(status_b), .summary(summary_b), .ready(ready_b),
            .host_push(byte_new && chosen_b), .host_alt(next_alt), .host_last(next_last), .host_byte({host_c[3:0], low_nibble}),
            .host_pop(pop_new && chosen_b), .host_command(command_new && chosen_b), .command(command),
            .peer_give(b_give), .peer_last(b_last), .peer_byte(b_byte), .peer_ok(a_ok),
            .from_peer(a_give), .from_peer_last(a_last), .from_peer_byte(a_byte), .from_peer_ok(b_ok),
            .peer_flag(a_flag), .flag_out(b_flag),
            .pin_in({uio_in[3:0], uio_in[7:4]}), .pin_out(b_out), .pin_oe(b_oe)
        );
    end else begin : one
        assign {register_b, loader_b, status_b, b_out, b_oe, b_byte} = 48'd0;
        assign {summary_b, ready_b, b_give, b_last, b_ok, b_flag} = 8'd0;
    end endgenerate

    // Channel A wins a pin that both drive.
    wire [7:0] b_out_here = {b_out[3:0], b_out[7:4]};
    wire [7:0] b_oe_here = {b_oe[3:0], b_oe[7:4]};
    wire [7:0] from_b = b_oe_here & ~a_oe;
    wire [7:0] both = {chosen_b, ready_b, summary_b, summary_a};
    wire both_here = byte_address == 5'd14;
    wire [7:0] register_out = both_here ? both : chosen_b ? register_b : register_a;
    wire [7:0] loader_out = (both_here && load_register) ? both : chosen_b ? loader_b : loader_a;
    assign uio_out = load_mode ? loader_out : (a_out & ~from_b) | (b_out_here & from_b);
    assign uio_oe = load_mode ? (load_write ? 8'h00 : 8'hff) : a_oe | b_oe_here;
    assign uo_out = runtime_read ? register_out : chosen_b ? status_b : status_a;
endmodule

`default_nettype wire
