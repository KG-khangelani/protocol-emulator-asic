// SPDX-License-Identifier: Apache-2.0
// Only public ports. During payload transmission the scratch pin is wired
// directly back to the synchronizer. Its actual value must equal the oracle.
`timescale 1ps/1ps
`default_nettype none
module rate;
    reg clk, old;
    reg [47:0] row;
    wire [7:0] uio_oe, uio_out, uo_out;
    wire [7:0] ui_in = row[39:32];
    wire rst_n = row[41];
    wire ena = row[40];
    integer mode, fd, count;
    wire direct = uio_oe[1] && uio_out[1];
    wire sense = (mode == 1 ? direct : mode == 2 ? old : 1'b0);
    wire active = mode != 0 && rst_n && ena && ui_in == 0;
    wire [7:0] uio_in = active ? {6'b0, sense, 1'b0} : row[31:24];
    tt_um_khangelani_protocol_emulator dut (.*);
    always @(posedge clk) old <= direct;

    string path;
    initial begin
        clk=0;
        old=0;
        count=0;
        if (!$value$plusargs("mode=%d", mode) || !$value$plusargs("vectors=%s",path))
            $fatal(1, "missing parameters");
        if (mode < 0 || mode > 3) $fatal(1, "invalid mode");
        fd = $fopen(path,"r");
        if (fd == 0) $fatal(1, "missing trace");
        while ($fscanf(fd, "%h\n", row) == 1) begin
            if (mode == 0) #6250; else #4167;
            if (uio_in !== row[31:24]) $fatal(1, "readback edge %0d", count);
            clk=1;
            if (mode == 0) #12500 clk=0; else #8333 clk=0;
            if (mode == 0) #6250; else #4167;
            if ({uo_out,uio_out,uio_oe} !== row[23:0])
                $fatal(1, "edge %0d got %h %h %h expected %h",count,uo_out,uio_out,uio_oe,row[23:0]);
            count=count+1;
        end
        if (!$feof(fd) || count==0) $fatal(1, "truncated trace");
        $fclose(fd);
        $display("PIN_EDGES %0d",count);
        $finish;
    end
endmodule
`default_nettype wire
