// SPDX-License-Identifier: Apache-2.0
// Simulation only: the two iCE40 cells the bench image uses, in plain two-state form.
`default_nettype none
module SB_IO #(parameter [5:0] PIN_TYPE = 6'b0) (
    inout wire PACKAGE_PIN, input wire OUTPUT_ENABLE, input wire D_OUT_0, output wire D_IN_0);
    generate if (PIN_TYPE[5:4] == 2'b10) assign PACKAGE_PIN = OUTPUT_ENABLE ? D_OUT_0 : 1'bz; endgenerate
    assign D_IN_0 = PACKAGE_PIN;
endmodule

module SB_RAM40_4K #(parameter READ_MODE = 0, parameter WRITE_MODE = 0) (
    output reg [15:0] RDATA, input wire RCLK, RCLKE, RE, input wire [10:0] RADDR,
    input wire WCLK, WCLKE, WE, input wire [10:0] WADDR, input wire [15:0] MASK, WDATA);
    reg [15:0] mem [0:255];
    always @(posedge RCLK) if (RCLKE && RE) RDATA <= mem[RADDR[7:0]];
    always @(posedge WCLK) if (WCLKE && WE) mem[WADDR[7:0]] <= (mem[WADDR[7:0]] & MASK) | (WDATA & ~MASK);
endmodule

`default_nettype wire
