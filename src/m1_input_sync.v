/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none
module m1_input_sync (
    input wire clk, input wire rst_n, input wire [7:0] async_in,
    output reg [7:0] sampled_in, output reg [1:0] half_in
);
    reg [7:0] metastability_stage;
    reg [1:0] half_fall;
    reg [1:0] half_rise;
    always @(negedge clk) half_fall <= {async_in[2], async_in[0]};
    always @(posedge clk) begin
        if (!rst_n) begin
            half_rise <= 2'd0;
            half_in <= 2'd0;
        end else begin
            half_rise <= half_fall;
            half_in <= half_rise;
        end
    end
    always @(posedge clk) begin
        if (!rst_n) begin
            metastability_stage <= 8'd0;
            sampled_in <= 8'd0;
        end else begin
            metastability_stage <= async_in;
            sampled_in <= metastability_stage;
        end
    end
endmodule
`default_nettype wire
