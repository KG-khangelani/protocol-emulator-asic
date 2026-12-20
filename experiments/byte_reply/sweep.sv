// SPDX-License-Identifier: Apache-2.0
// Reload once. Isolate a single raw data-clock disturbance on each trial.
// Select only after a visible offer and the entire stop cell. Read MISO at the requester edges.
`timescale 1ns/1ps
`default_nettype none
module byte_sweep;
    reg clk, rst_n, ena;
    reg [7:0] ui_in, uio_in;
    wire [7:0] uo_out, uio_out, uio_oe;
    tt_um_khangelani_protocol_emulator dut (.*);

    integer fd, record, entries, expected, scan;
    string file_name, observations;
    reg [87:0] row;
    integer v, j, t, first, cell_index, pos, measured, issued;
    reg [7:0] reply, request;
    reg line, mosi, sck;

    task automatic step(input [7:0] ui, input [7:0] pins, input on);
        begin
            ui_in = ui;
            uio_in = pins;
            ena = on;
            #5 clk = 1;
            #10 clk = 0;
            #5;
        end
    endtask

    initial begin
        clk = 0;
        rst_n = 0;
        ena = 0;
        ui_in = 0;
        uio_in = 0;
        if (!$value$plusargs("load=%s", file_name) || !$value$plusargs("observations=%s", observations) ||
            !$value$plusargs("count=%d", expected)) $fatal(1, "arguments");
        fd = $fopen(file_name, "r");
        record = $fopen(observations, "w");
        if (!fd || !record) $fatal(1, "files");
        entries = 0;
        while (!$feof(fd)) begin
            scan = $fscanf(fd, "%h\n", row);
            if (scan == 1) begin
                rst_n = row[81];
                step(row[79:72],row[71:64],row[80]);
                if (uo_out !== row[63:56] || uio_oe !== row[47:40] ||
                    ((ui_in[7:6] != 3) && uio_out !== row[55:48])) $fatal(1,"load %0d",entries);
                entries = entries+1;
            end else if (scan != -1) $fatal(1, "load vector");
        end
        $fclose(fd);
        if (!expected || entries != expected || !rst_n) $fatal(1, "truncated load");
        issued = 0;
        for (v=0; v<256; v=v+1) begin
            for (j=0; j<128; j=j+1) begin
                // Warm restart without a program or payload write.
                step(8'ha1,0,0);
                repeat (2) step(0,8'h84,0);
                if (uo_out !== 8'h20 || uio_oe !== 0) $fatal(1, "restart");
                t = 0;
                first = -1;
                while ((t < 166 || first < 0 || t < first+6) && t < 288) begin
                    cell_index = (t>>4)-1;
                    line = t < 16 ? 0 : t >= 144 ? 1 : v[cell_index];
                    if (t == j+16) line = !line;
                    step(0,{line,7'd4},1);
                    if (uio_out == 16 && first < 0) first = t;
                    if (uo_out[7] || !uo_out[5] || uio_out !== (first < 0 ? 0 : 16) || uio_oe !== uio_out)
                        $fatal(1, "offer v=%0d j=%0d t=%0d", v,j,t);
                    t = t+1;
                end
                if (first < 0) $fatal(1,"missing offer");
                request = v[7:0]^8'h69;
                reply = 0;
                measured = 0;
                for (t=0; t<282; t=t+1) begin
                    pos = 7-(t>>5);
                    mosi = t < 256 ? request[pos] : 0;
                    sck = t < 256 && t[4];
                    step(t == 275 ? 8'h62 : 0, {1'b1,4'b0,(t>=272),mosi,sck},1);
                    if (t == 275 && uo_out !== request) $fatal(1,"request data");
                    if ((uio_out & 8'hf7) !== (t < 275 ? 16 : t == 275 ? 32 : 0))
                        $fatal(1,"completion marker");
                    if (uio_oe !== (t < 4 || (t >= 260 && t < 275) ? 16 :
                                    t < 260 ? 24 : t == 275 ? 32 : 0)) $fatal(1,"enable");
                    if (t < 256 && t%32 == 16) begin
                        reply[pos] = uio_out[3];
                        measured = measured+1;
                    end
                end
                if (measured != 8) $fatal(1,"short reply");
                $fdisplay(record,"%02h%02h%04h%02h", v[7:0],j[7:0],first[15:0],reply);
                issued = issued+1;
            end
        end
        $fclose(record);
        $display("PASS_BYTE_SWEEP %0d", issued);
        $finish;
    end
endmodule
`default_nettype wire
