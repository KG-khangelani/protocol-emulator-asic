// SPDX-License-Identifier: Apache-2.0
`default_nettype none

// Simulation stand-in for the ports of the IHP macro that the program store uses.
module RM_IHPSG13_1P_256x32_c2_bm_bist (
    input wire A_CLK, A_MEN, A_WEN, A_REN, A_DLY,
    input wire [7:0] A_ADDR,
    input wire [31:0] A_DIN, A_BM,
    output reg [31:0] A_DOUT,
    input wire A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN,
    input wire [7:0] A_BIST_ADDR,
    input wire [31:0] A_BIST_DIN, A_BIST_BM
);
    reg [31:0] mem [0:255];
    integer i;
    initial for (i = 0; i < 256; i = i + 1) mem[i] = $urandom;
    always @(posedge A_CLK) if (A_MEN) begin
        if (A_WEN) mem[A_ADDR] <= (mem[A_ADDR] & ~A_BM) | (A_DIN & A_BM);
        else if (A_REN) A_DOUT <= mem[A_ADDR];
    end
endmodule
`default_nettype wire
