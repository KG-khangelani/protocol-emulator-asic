/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// The rest of the chip has a synchronous reset, which needs a clock. A host may pulse
// rst_n while the clock stands still, and Tiny Tapeout holds rst_n low for a design that
// is not selected. So this part remembers a low rst_n without a clock, and keeps the chip
// in reset for the first two clocks after rst_n went high.
module clean_reset (input wire clk, input wire rst_n, output wire clean_n);
    reg [1:0] clocked;
    always @(posedge clk or negedge rst_n)
        if (!rst_n) clocked <= 2'b00;
        else clocked <= {clocked[0], 1'b1};
    assign clean_n = clocked[1];
endmodule

`default_nettype wire
