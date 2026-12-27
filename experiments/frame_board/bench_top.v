// SPDX-License-Identifier: Apache-2.0
`default_nettype none

// FPGA wrapper for the public Tiny Tapeout FPGA boards. The candidate is unchanged.
//
// On these boards a HAT joins the nets UI1-UIO1, UI2-UIO2 and UI3-UIO3. The candidate
// needs all of ui_in and three serial pins at once, so its serial pins go to nets that
// are not joined, and UIO1...UIO3 stay inputs that nobody drives:
//   chip uio[0] = board UIO5, chip uio[1] = UIO6, chip uio[2] = UIO4, chip uio[3] = UIO0.
// The load bus needs eight more nets than there are. So a byte to be written is first
// clocked in from UI while UIO7 is high, when the chip sees a harmless register read,
// and bytes read in load mode come back on UO.
module tt_fpga_top (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    inout  wire [7:0] uio,
    input  wire       clk,
    input  wire       rst_n
);
    wire stage;
    wire [3:0] line_in;
    wire [7:0] chip_ui = stage ? 8'ha7 : ui_in;
    wire load_mode = chip_ui[7];

    reg [7:0] staged;
    always @(posedge clk) if (stage) staged <= ui_in;

    wire [7:0] chip_uo, chip_out, chip_oe;
    wire [7:0] chip_in = load_mode ? staged : {4'd0, line_in};
    assign uo_out = (chip_ui[7:6] == 2'b10) ? chip_out : chip_uo;

    SB_IO #(.PIN_TYPE(6'b1010_01)) lines [3:0] (
        .PACKAGE_PIN({uio[0], uio[4], uio[6], uio[5]}),
        .OUTPUT_ENABLE(chip_oe[3:0] & {4{!load_mode}}),
        .D_OUT_0(chip_out[3:0]), .D_IN_0(line_in));
    SB_IO #(.PIN_TYPE(6'b0000_01)) stage_pin (.PACKAGE_PIN(uio[7]), .D_IN_0(stage));
    assign uio[3:1] = 3'bzzz;

    `CHIP chip (
        .ui_in(chip_ui), .uo_out(chip_uo), .uio_in(chip_in), .uio_out(chip_out),
        .uio_oe(chip_oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));

    wire _unused = &{1'b0, uio[3:1], chip_oe[7:4]};
endmodule

`default_nettype wire
