"""A stand-in two-channel design for layout trials: the frame-unit candidate twice.

It is not a product. Channel b sees the uio pins rotated by four, so its logic differs
from channel a and neither copy can be merged into the other.
"""
from experiments.frame_unit import rtl

TOP = """/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// Layout trial only: two frame-unit candidates share the pins.
module tt_um_khangelani_protocol_emulator (
    input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [7:0] uio_in, output wire [7:0] uio_out,
    output wire [7:0] uio_oe, input wire ena, input wire clk, input wire rst_n
);
    // Idle code 0_1111111 with uio_in[7:1] = 0 selects the channel that loads and reports.
    reg pick;
    always @(posedge clk) begin
        if (!rst_n) pick <= 1'b0;
        else if (ena && (ui_in == 8'h7f) && (uio_in[7:1] == 7'd0)) pick <= uio_in[0];
    end
    wire [7:0] uo_a, uo_b, out_a, out_b, oe_a, oe_b;
    channel a (
        .ui_in({ui_in[7] && !pick, ui_in[6:0]}), .uo_out(uo_a), .uio_in(uio_in),
        .uio_out(out_a), .uio_oe(oe_a), .ena(ena), .clk(clk), .rst_n(rst_n)
    );
    channel b (
        .ui_in({ui_in[7] && pick, ui_in[6:0]}), .uo_out(uo_b), .uio_in({uio_in[3:0], uio_in[7:4]}),
        .uio_out(out_b), .uio_oe(oe_b), .ena(ena), .clk(clk), .rst_n(rst_n)
    );
    wire [7:0] out_r = {out_b[3:0], out_b[7:4]};
    wire [7:0] oe_r = {oe_b[3:0], oe_b[7:4]};
    assign uio_oe = oe_a | oe_r;
    assign uio_out = (out_a & oe_a) | (out_r & oe_r);
    assign uo_out = pick ? uo_b : uo_a;
endmodule

`default_nettype wire
"""


def sources():
    files = rtl.sources()
    files["channel.v"] = rtl.edit(files["project.v"], "module tt_um_khangelani_protocol_emulator (", "module channel (")
    files["project.v"] = TOP
    return files
