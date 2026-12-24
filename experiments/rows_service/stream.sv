/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none
// A requester chooses each half independently. Only one MOSI observation
// in each complete high half has a prescribed value. Every retry is fresh.
module stream(input wire clk, input wire [7:0] fresh, input wire extend, cut_now, free_bit);
    (* anyconst *) reg [7:0] tx0, tx1;
    localparam [1:0] Idle=0, Transfer=1, Park=2, Done=3;
    reg [1:0] mode = Idle;
    reg [4:0] half = 0;
    reg [3:0] age = 0;
    reg [7:0] request;
    reg held;
    reg [7:0] last_request;
    reg cut_last = 0;
    reg aborted = 0;
    wire trailer = half == 16;
    wire high = half[0];
    wire eligible = (half != 0 || age >= 5) && (!trailer || age == 0);
    wire cut = mode == Transfer && eligible && cut_now;
    wire active = mode == Transfer && !cut;
    wire at_cut = age == 0 ? !high : high;
    wire serial_clock = cut ? at_cut : mode == Park ? (age < 4 && held) : (active && high);
    wire [2:0] index = 7 - half[3:1];
    wire mosi = (active && high && age == 14) ? request[index] : free_bit;
    wire [7:0] pins = {5'b0, !active, mosi, serial_clock};
    `include "core.svh"

    wire [3:0] sent = trailer ? 8 : half[4:1]+(high || age >= 3);
    wire [3:0] sampled = trailer ? 8 : half[4:1]+(high && age == 15);
    wire [7:0] base = 3 + 7*half[4:1];
    wire [7:0] live = (tx0 >> (8-sent)) & 1;
    wire listening = pc == 2 && (state == 0 || (state == 1 && left >= 70 && left < 80));
    always @(posedge clk) if (started) begin
        assert (half <= 16);
        case (mode)
            Idle: begin
                assert (age <= 6 && half == 0 && !write);
                if (age == 0) assert (oe == 0 && pc == 0 && state == 0);
                else begin
                    assert (oe == 48 && value == 0);
                    if (age == 1) assert (pc == 1 && state == 0);
                    else if (age == 2) assert (pc == 2 && state == 0);
                    else assert (pc == 2 && left == 82-age && state == 1);
                end
                if (age == 6) begin
                    mode <= Transfer;
                    request <= fresh;
                    age <= 0;
                end else age <= age+1;
            end
            Transfer: begin
                assert (state < 2);
                if (!sent || (trailer && age >= 3)) assert (oe == 48 && value == 0);
                else assert (oe == 56 && value == live << 3);
                assert (write == (half == 15 && age == 14));
                if (write && !cut) assert (rx_byte == request);
                // At a new frame the lower bits may still hold the previous request.
                assert (((scratch ^ request) >> (8-sampled)) == 0);
`ifdef INDUCTION
                if (age == 0) begin
                    if (half == 0) assert (listening);
                    else begin
                        assert (pc == (high ? base+3 : base-1));
                        assert (state == 0 || (state == 1 && left == 1));
                    end
                end else if (trailer) begin
                    if (age <= 3) assert (pc == 58+age && state == 0);
                    else assert (pc == 61 && state == 1 && left == 17-age);
                end else if (high) begin
                    if (age == 1) assert (pc == base+4 && state == 0);
                    else if (age <= 13) assert (pc == base+4 && state == 1 && left == 14-age);
                    else assert (pc == base+age-9 && state == 0);
                end else begin
                    if (age <= 3) assert (pc == base+age-1 && state == 0);
                    else if (age <= 14) assert (pc == base+2 && state == 1 && left == 15-age);
                    else assert (pc == base+3 && state == 0);
                end
`endif
                if (cut) begin
                    held <= at_cut;
                    mode <= Park;
                    age <= 1;
                    aborted <= 1;
                    cut_last <= trailer;
                    last_request <= request;
                end else if (age == 15 || (!trailer && age == 14 && !extend)) begin
                    age <= 0;
                    if (trailer) mode <= Done;
                    else half <= half+1;
                end else age <= age+1;
            end
            Park: begin
                assert (age >= 1 && age <= 7 && state < 2 && !(value & 48));
                if (age >= 4) assert (oe == 48 && value == 0);
                if (age == 7) begin
                    assert (listening);
                    mode <= Transfer;
                    half <= 0;
                    age <= 0;
                    request <= fresh;
                end else age <= age+1;
            end
            Done: begin
                assert (age <= 3 && half == 16 && !write && scratch == request);
                assert (oe == 48 && value == (age >= 2 ? 16 : 0));
                assert ((state == 2) == (age == 3));
                if (age == 0) assert (pc == 61 && left == 1 && state == 1);
                if (age == 1) assert (pc == 62 && state == 0);
                if (age >= 2) assert (pc == 63);
                if (age < 3) age <= age+1;
                cover (age == 3 && !aborted && request == 8'h96 && tx0 == 8'ha5);
                cover (age == 3 && aborted && last_request != request);
            end
        endcase
        cover (cut_last && mode == Transfer && !half && age == 4 && last_request != request);
    end
endmodule
`default_nettype wire
