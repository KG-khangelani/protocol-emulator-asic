// SPDX-License-Identifier: Apache-2.0
// Exercise every timer code through expiry. Explicitly test priority on
// the last clock. The oracle takes a count, never a DUT counter value.
`timescale 1ns/1ps
`default_nettype none
module durations;
    reg clk, rst_n;
    reg [31:0] row;
    reg [7:0] levels;
    wire [7:0] pc, next_pc, value, oe, scratch, data;
    wire [15:0] left;
    wire [1:0] state;
    wire write;
    m1_engine dut (
        .clk(clk), .rst_n(rst_n), .ena(1'b1), .instruction_valid(1'b1),
        .instruction(row), .sampled_inputs(levels), .tx_payload(8'd0), .tx_payload_alt(8'd0),
        .pc(pc), .prefetch_pc(next_pc), .gpio_value(value), .gpio_oe(oe),
        .scratch(scratch), .state(state), .wait_left(left),
        .shift_result_write(write), .shift_result_data(data)
    );
    integer i, n, trials, edges;
    task automatic trial(input [15:0] low, input integer count,
                         input [7:0] before_level, at_end, dest);
        integer t;
        begin
            row = {16'h8c43,low};
            rst_n = 0;
            levels = 0;
            #5 clk = 1;
            #10 clk = 0;
            #5 rst_n = 1;
            for (t=1; t <= count; t=t+1) begin
                levels = t == count ? at_end : before_level;
                #5;
                if (next_pc !== (t == count ? dest : 0) || write !== 0) $fatal(1,"prefetch %h %d",low,t);
                clk = 1;
                #5;
                if (pc !== (t == count ? dest : 0) || state !== (t == count ? 0 : 1) ||
                    left !== count-t || value !== 0 || oe !== 0 || scratch !== 0)
                    $fatal(1,"counter %h %d %d",low,t,count);
                clk = 0;
                #10;
                edges = edges+1;
            end
            trials = trials+1;
        end
    endtask
    initial begin
        clk = 0;
        trials = 0;
        edges = 0;
        for (i=0; i<1024; i=i+1) begin
            n = (i%512+1)*(i<512 ? 1 : 128);
            trial(i[15:0],n,0,1,8'h8c);
            trial(i[15:0],n,1,0,8'h43);
            trial(16'h0c00|i[15:0],n,0,1,8'h8c);
            trial(16'h0c00|i[15:0],n,0,0,8'h43);
        end
        for (i=0; i<32; i=i+1) begin
            n = (i%16+1)*(i<16 ? 1 : 8);
            // A=pin0 matches high, B=pin1 vetoes high.
            trial(16'h10e0|i[15:0],n,0,1,8'h8c);
            trial(16'h10e0|i[15:0],n,0,3,8'h43);
            trial(16'h10e0|i[15:0],n,0,0,8'h43);
            trial(16'h14e0|i[15:0],n,1,1,8'h8c);
            trial(16'h14e0|i[15:0],n,1,3,8'h43);
            trial(16'h14e0|i[15:0],n,1,0,8'h43);
        end
        $display("B1 TIMES trials=%0d edges=%0d", trials,edges);
        $finish;
    end
endmodule
`default_nettype wire
