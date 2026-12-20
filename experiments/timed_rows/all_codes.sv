// SPDX-License-Identifier: Apache-2.0
// Direct engine check. Observe bus writes before the edge, registers after it.
`timescale 1ns/1ps
`default_nettype none
module all_codes;
    reg clk, rst_n, ena, valid;
    reg [7:0] samples, tx0, tx1;
    reg [31:0] instruction;
    wire [7:0] pc, prefetch, value, oe, scratch, data;
    wire [15:0] left;
    wire [1:0] state;
    wire write;
    m1_engine dut (
        .clk(clk), .rst_n(rst_n), .ena(ena),
        .instruction(instruction), .instruction_valid(valid), .sampled_inputs(samples),
        .tx_payload(tx0), .tx_payload_alt(tx1),
        .pc(pc), .prefetch_pc(prefetch), .state(state), .wait_left(left),
        .gpio_value(value), .gpio_oe(oe), .scratch(scratch),
        .shift_result_write(write), .shift_result_data(data)
    );
    reg [127:0] row;
    reg [7:0] flags, result, expected_pc, expected_mode, expected_value, expected_oe, expected_scratch;
    reg [15:0] expected_left;
    integer fd, expected, scan, seen;
    string path;
    initial begin
        clk = 0;
        seen = 0;
        if (!$value$plusargs("vectors=%s",path) || !$value$plusargs("expected=%d",expected))
            $fatal(1,"usage");
        fd = $fopen(path,"r");
        if (fd == 0) $fatal(1,"file");
        while (!$feof(fd)) begin
            scan = $fscanf(fd,"%h\n",row);
            if (scan == 1) begin
                {flags,instruction,samples,tx0,tx1,result,expected_pc,expected_mode,expected_left,
                 expected_value,expected_oe,expected_scratch} = row;
                {rst_n,ena,valid} = flags[3:1];
                #5;
                if (write !== flags[0] || (write && data !== result) || prefetch !== expected_pc)
                    $fatal(1,"before %0d row %h write %b data %h prefetch %h", seen,row,write,data,prefetch);
                clk = 1;
                #5;
                if ({pc,6'd0,state,left,value,oe,scratch} !== row[55:0])
                    $fatal(1,"after %0d row %h got %h",seen,row,{pc,6'd0,state,left,value,oe,scratch});
                clk = 0;
                seen = seen+1;
                #10;
            end else if (scan != -1) $fatal(1,"malformed input");
        end
        if (seen != expected || expected <= 0) $fatal(1,"incomplete");
        $fclose(fd);
        $display("B1 CODES edges=%0d",seen);
        $finish;
    end
endmodule
`default_nettype wire
