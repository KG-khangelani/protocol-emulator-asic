// SPDX-License-Identifier: Apache-2.0
`default_nettype none
module payload_pair(input wire clk, input wire [7:0] pins);
    wire [49:0] x, y;
    wire [15:0] hx, hy;
    wire [64:0] fx, fy;
    wire [8:0] rx, ry;
    wire [32:0] ix, iy;
    wire [31:0] wx, wy;
    wire [7:0] vx, vy, ex, ey;

    tt_um_khangelani_protocol_emulator l(
        .clk(clk), .rst_n(1'b1), .ena(1'b1), .ui_in(8'd0), .uio_in(pins),
        .uio_out(vx), .uio_oe(ex), .uo_out(), .snapshot(x), .history_bits(hx),
        .frozen(fx), .receive(rx), .row(ix), .current_word(wx));
    tt_um_khangelani_protocol_emulator r(
        .clk(clk), .rst_n(1'b1), .ena(1'b1), .ui_in(8'd0), .uio_in(pins),
        .uio_out(vy), .uio_oe(ey), .uo_out(), .snapshot(y), .history_bits(hy),
        .frozen(fy), .receive(ry), .row(iy), .current_word(wy));

    wire fixed_equal = fx == fy && fx[0] && fx[48:41] <= fx[40:33];
    wire public_equal = ex == ey && vx == vy;
    wire at_turn = ex == 8'h70 && vx == 8'h50 && public_equal;
    wire live = x[41:40] != 3 && y[41:40] != 3;
    wire key_equal = x[49:42] == y[49:42] && x[7:0] == y[7:0];
    wire same = x == y && hx == hy && fixed_equal;
    wire valid_pair = ix[32] && iy[32];
    wire same_row = ix == iy && valid_pair && fixed_equal;
    reg past_ok = 1'b0;
    reg two_ticks = 1'b0;
    // For false lemmas only, ask for a witness matching actual control
    // programs. Neither these predicates nor any assumption limit the proof.
    wire prior_probe = 1'b0;
    wire next_fetch = 1'b0;
    reg targeted = 1'b0;
    wire attempt = targeted && next_fetch;

    always @(posedge clk) begin
        targeted <= prior_probe;
        past_ok <= 1;
        two_ticks <= past_ok;
        if (past_ok) begin
            // A common program gives the same resident word at the same PC.
            // The arrays are separate. This implication makes the premise explicit.
            if (same && wx == wy) assert (ix == iy);
            if ($past(same && ix == iy)) begin
                assert (same);
                assert (public_equal);
            end
            if (two_ticks) assert (hx == hy);

            if (live && at_turn && fixed_equal && $past(ex[3] && ey[3])) begin
                if (key_equal && hx == hy) begin
                    assert (same);
                end
            end

            // One fixed row that can release cannot also begin driving.
            if ($past(same_row && ex[3] && !ey[3]) && !ex[3] && x[41:40] != 3)
                assert (!ey[3]);
            // For the same synchronized input, a given releasing row has
            // just one successor regardless of the previous timer and scratch.
            if ($past(same_row && ex[3] && ey[3] && hx[7:0] == hy[7:0]) &&
                    !ex[3] && !ey[3] && live) assert (x[49:42] == y[49:42]);
            // Its newly driven MISO bit is fixed even with arbitrary inputs.
            if ($past(same_row && !ex[3] && !ey[3]) && ex[3] && ey[3])
                assert (vx[3] == vy[3]);

`ifdef COUNT_RX
            if (attempt && at_turn && same && valid_pair) assert (rx == ry);
`endif
`ifdef DROP_PC
            if (attempt && at_turn && x[7:0] == y[7:0] && hx == hy && valid_pair) assert (same);
`endif
`ifdef DROP_LEFT
            if (attempt && $past(x[41:40] == 1 && y[41:40] == 1 && same_row &&
                      x[49:40] == y[49:40] && x[23:0] == y[23:0] && hx == hy &&
                      x[39:24] != 0 && y[39:24] != 0 && ix[12:11] == 0 && !ix[10]))
                assert (x[41:40] == y[41:40]);
`endif
`ifdef DROP_SCRATCH
            if (attempt && $past(x[49:8] == y[49:8] && same_row && hx == hy && ix[12:8] == 5'b11100))
                assert (x[49:42] == y[49:42]);
`endif
`ifdef DROP_TX
            if (attempt && $past(fx[48:0] == fy[48:0] && fx[0] && x == y && hx == hy &&
                      ix == iy && valid_pair && ix[12:8] == 5'b11010)) assert (public_equal);
`endif
        end
    end
endmodule
`default_nettype wire
