// SPDX-License-Identifier: Apache-2.0
// Functional observations after each rising edge, using only the top-level pins.
`timescale 1ns/1ps
`default_nettype none
module dense_public;
    reg clk, rst_n, ena;
    reg [7:0] ui_in, uio_in;
    wire [7:0] uo_out, uio_out, uio_oe;
    tt_um_khangelani_protocol_emulator dut (.*);

    integer fd, count, scan, expected;
    string vectors;
    reg [87:0] row;
    reg [63:0] seen;

    initial begin
        clk = 0;
        rst_n = 0;
        ena = 0;
        ui_in = 0;
        uio_in = 0;
        count = 0;
        if (!$value$plusargs("vectors=%s", vectors) || !$value$plusargs("expected=%d", expected))
            $fatal(1, "arguments");
        fd = $fopen(vectors, "r");
        if (!fd) $fatal(1, "open vectors");
        while (!$feof(fd)) begin
            scan = $fscanf(fd, "%h\n", row);
            if (scan == 1) begin
                if (row[87:82] != 0) $fatal(1, "bad row");
                {rst_n,ena,ui_in,uio_in} = row[81:64];
                #5 clk = 1;
                #5;
                // Read data during host writes has no defined pin value.
                seen[63:40] = {uo_out, (&ui_in[7:6]) ? 8'b0 : uio_out, uio_oe};
                if ((&ui_in[7:6]) && (uio_oe !== 0)) $fatal(1, "contention at %0d", count);
                ui_in = 8'h66;
                #1 seen[39:32] = uo_out;
                ui_in = 8'h68;
                #1 seen[31:24] = uo_out;
                ui_in = 8'h69;
                #1 seen[23:16] = uo_out;
                ui_in = 8'h62;
                #1 seen[15:8] = uo_out;
                ui_in = 8'h63;
                #1 seen[7:0] = uo_out;
                clk = 0;
                if (seen !== row[63:0])
                    $fatal(1, "edge %0d stimulus %06h expected %016h got %016h",
                           count, row[87:64], row[63:0], seen);
                count = count+1;
                #5;
            end else if (scan != -1) $fatal(1, "bad vector at %0d", count);
        end
        $fclose(fd);
        if (expected <= 0 || count != expected) $fatal(1, "wrong edge count");
        $display("DENSE PUBLIC edges=%0d", count);
        $finish;
    end
endmodule
`default_nettype wire
