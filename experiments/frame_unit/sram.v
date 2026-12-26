/* SPDX-License-Identifier: Apache-2.0 */
// Functional stand-in for the IHP macro. Simulation only.
module RM_IHPSG13_1P_256x32_c2_bm_bist (
    input A_CLK, input A_MEN, input A_WEN, input A_REN, input [7:0] A_ADDR,
    input [31:0] A_DIN, input A_DLY, output reg [31:0] A_DOUT, input [31:0] A_BM,
    input A_BIST_CLK, input A_BIST_EN, input A_BIST_MEN, input A_BIST_WEN,
    input A_BIST_REN, input [7:0] A_BIST_ADDR, input [31:0] A_BIST_DIN, input [31:0] A_BIST_BM);
    reg [31:0] mem [0:255];
    always @(posedge A_CLK) if (A_MEN) begin
        if (A_WEN) mem[A_ADDR] <= (mem[A_ADDR] & ~A_BM) | (A_DIN & A_BM);
        else if (A_REN) A_DOUT <= mem[A_ADDR];
    end
endmodule
