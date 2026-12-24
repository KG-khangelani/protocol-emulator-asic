/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none
`include "m1_data_store.v"
// Digital G49 requester with arbitrary input at all unobserved data times.
// The peer never examines the DUT. Invariants below are obligations.
module arm_stream(input wire clk, input wire [7:0] fresh_byte,
                  input wire [8:0] fresh_symbol, input wire stretch, noise, interrupt);
    localparam [2:0] Idle=0, Serial=1, Gap=2, Active=3, Abort=4, Finish=5;
    reg [2:0] mode = Idle;
    reg [3:0] age = 0, pos = 0;
    reg [4:0] half = 0;
    reg [8:0] symbol;
    reg [7:0] request;
    reg held;
    `include "table.svh"
    wire odd = half[0];
    wire trailer = half == 16;
`ifdef DIRECTED
    wire [7:0] tx0 = 8'ha5, tx1 = 8'h3c;
    reg [1:0] retries = 0;
    reg serviced = 0;
    wire [8:0] pending = serviced ? Reject : Accept;
    wire [7:0] next_byte = serviced ? 8'h69 : retries == 2 ? 8'hef : 8'h12;
    wire wait_more = 0, wide = odd, garbage = 0;
    wire stop = (retries == 0 && half == 0 && age == 5) ||
                (retries == 1 && half == 15 && age == 2);
`else
    (* anyconst *) reg [7:0] tx0, tx1;
    wire [8:0] pending = fresh_symbol;
    wire [7:0] next_byte = fresh_byte;
    wire wait_more = stretch, wide = stretch, garbage = noise, stop = interrupt;
`endif
    wire cut = mode == Active && stop && (half != 0 || age >= 5) && (!trailer || age == 0);
    wire active = mode == Active && !cut;
    wire prior_sck = age == 0 ? !odd : odd;
    wire sck = cut ? prior_sck : mode == Abort ? (age < 4 && held) : active && odd;
    wire mosi = active && !trailer && odd && age == 2 ? request[7-half[4:1]] : garbage;
    wire serial_bit = mode != Serial ? 1 : pos == 0 ? 0 : pos == Last ? 1 :
                      age == 8 ? symbol[pos-1] : garbage;
    wire [7:0] pins = {serial_bit,4'b0,!active,mosi,sck};
    `include "core.svh"

    wire valid;
    wire [7:0] result;
    m1_data_store regs(
        .clk(clk), .rst_n(started), .ena(1'b1), .register_select(1'b1), .register_write(1'b0),
        .register_address(5'd2), .data_in(8'd0), .shift_result_write(write),
        .shift_result_data(rx_byte), .data_out(result), .rx_valid(valid)
    );
    always @(posedge clk) if (started) begin
        case (mode)
            Idle: if (age == 5) begin
                if (!wait_more) begin
                    mode <= Serial;
                    age <= 0;
                    pos <= 0;
                    symbol <= pending;
                end
            end else age <= age+1;
            Serial: if (age == 15) begin
                age <= 0;
                if (pos == Last) mode <= Gap;
                else pos <= pos+1;
            end else age <= age+1;
            Gap, Abort: if (age == (mode == Gap ? 5 : 7)) begin
                mode <= Active;
                half <= 0;
                age <= 0;
                request <= next_byte;
            end else age <= age+1;
            Active: if (cut) begin
                held <= prior_sck;
                mode <= Abort;
                age <= 1;
            end else if (age == 15 || (!trailer && age >= `EARLIEST && !wide)) begin
                age <= 0;
                if (trailer) mode <= Finish;
                else half <= half+1;
            end else age <= age+1;
            Finish: if (age == 3) begin
                mode <= Idle;
                age <= 0;
            end else age <= age+1;
            default: assert (0);
        endcase
    end

    wire [3:0] sent = trailer ? 8 : half[4:1]+(odd || age >= 3);
    wire [3:0] sampled = trailer ? 8 : half[4:1]+(odd && age >= 3);
    wire drives = sent != 0 && !(trailer && age >= 3);
    wire [7:0] reply = truth ? tx0 : tx1;
    wire ready = mode == Gap || (mode == Serial && pos == Last && age >= 11) ||
                 (mode == Finish && age < 2);
    wire done = mode == Finish && age == 2;
    wire [7:0] flag = ready ? 16 : done ? 32 : 0;
    always @(posedge clk) if (started) begin
        assert (state < 2);
        if (mode == Active) begin
            assert (oe == (drives ? 24 : 16));
            assert (value == (drives && reply[8-sent] ? 24 : 16));
            assert (write == (half == 15 && age == 2));
            if (write && !cut) assert (rx_byte == request);
        end else if (mode == Abort) begin
            assert (value[7:4] == 1 && oe[7:4] == 1);
            if (age >= 3) assert (oe == 16 && value == 16);
        end else assert (value == flag && oe == flag && !write);
        if (done) assert (valid && result == request);
`ifdef DIRECTED
        if (cut) retries <= retries+1;
        if (done) serviced <= 1;
        cover (mode == Abort && age == 7 && retries == 2);
        cover (done && truth && retries == 2 && valid && result == 8'hef);
        cover (done && serviced && !truth && valid && result == 8'h69);
`endif
    end

`ifdef INDUCTION
    wire [7:0] arm = truth ? Ready1 : Ready0;
    wire [7:0] base = arm+2+5*half[4:1];
    wire [7:0] tick = {pos,age};
    wire listening = pc == arm+1 && (state == 0 || (state == 1 && left >= 70 && left <= 80));
    always @(posedge clk) if (started) begin
        case (mode)
            Idle: assert (age <= 5 && pc == 0);
            Serial: begin
                assert (pos <= Last);
                if (pos == 0 && age <= 8) begin
                    if (age == 0) assert (pc == 0);
                    else if (age == 1) assert (pc == 1 && state == 0);
                    else assert (pc == 1 && state == 1 && age+left == 9);
                end else if (pos == Last && age > 8) begin
                    if (age <= 11) assert (pc == arm+age-10 && state == 0);
                    else assert (pc == arm+1 && state == 1 && left+age == 92);
                end else begin
                    case (pc)
                        `include "layers.svh"
                        default: assert (0);
                    endcase
                end
            end
            Gap: assert (age <= 5 && pc == arm+1 && state == 1 && left+age == 76);
            Active: begin
                assert (half <= 16);
                assert (((scratch ^ request) >> (8-sampled)) == 0);
                if (sampled == 8) assert (valid && result == request);
                if (age == 0) begin
                    if (half == 0) assert (listening);
                    else assert (pc == (odd ? base+2 : base-1) && state == 1 && left <= 16-`EARLIEST);
                end else if (trailer) begin
                    if (age <= 3) assert (pc == Tail+age-1 && state == 0);
                    else assert (pc == Tail+2 && state == 1 && age+left == 17);
                end else if (age == 1) assert (pc == base && state == 0);
                else if (age == 2) assert (pc == base+(odd ? 3 : 1) && state == 0);
                else begin
                    assert (pc == base+(odd ? 4 : 2));
                    if (age == 3) assert (state == 0);
                    else assert (state == 1 && age+left == 17);
                end
            end
            Abort: begin
                assert (age >= 1 && age <= 7);
                if (age >= 5) assert (listening && (state == 0 || left >= 82-age));
            end
            Finish: begin
                assert (age <= 3 && valid && result == request);
                if (age == 0) assert (pc == Tail+2 && state == 1 && left == 1);
                else assert (pc == (age == 3 ? 0 : Tail+2+age) && state == 0);
            end
        endcase
    end
`endif
endmodule
`default_nettype wire
