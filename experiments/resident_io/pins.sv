// SPDX-License-Identifier: Apache-2.0
// Public pins only. Each input vector carries the expected settled outputs.
`timescale 1ns/1ps
`default_nettype none

module resident_pins;
    reg clk, rst_n, ena;
    reg [7:0] ui_in, uio_in;
    wire [7:0] uo_out, uio_out, uio_oe;
    tt_um_khangelani_protocol_emulator dut (.*);

    integer fd, record, count, status, tx, rx, bit_no, phase, tick;
    string filename, capture;
    reg [47:0] vector;
    reg [7:0] expected_oe, expected_out;

    task automatic step(input [7:0] ui, input [7:0] pins);
        begin
            ui_in = ui;
            uio_in = pins;
            #5 clk = 1;
            #10 clk = 0;
            #5;
        end
    endtask

    // Independent requester. Reuse an already read-back program
    // and write TX0 after each terminal response. Never reload instructions.
    task automatic sweep_pair(input [7:0] reply, input [7:0] request, input [15:0] widths);
        begin
            ena = 1;
            step(8'he1, reply);
            if (uio_oe !== 0) $fatal(1, "TX write contention");
            ena = 0;
            repeat (2) step(0, 4);
            ena = 1;
            repeat (5) step(0, 4);
            for (bit_no = 7; bit_no >= 0; bit_no = bit_no - 1) begin
                for (phase = 0; phase < 2; phase = phase + 1) begin
                    for (tick = 0; tick < (widths[2*bit_no+phase] ? 16 : 15); tick = tick + 1) begin
                        step(0, {6'b0, request[bit_no], phase[0]});
                        expected_oe = 8'h38;
                        expected_out = {4'b0, reply[bit_no], 3'b0};
                        // Previous bit holds for the two sync and two service clocks.
                        if (phase == 0 && tick < 4) begin
                            if (bit_no == 7) begin
                                expected_oe = 8'h30;
                                expected_out = 0;
                            end else expected_out = {4'b0, reply[bit_no+1], 3'b0};
                        end
                        if (uio_oe !== expected_oe || uio_out !== expected_out ||
                            uo_out[7] !== 0 || uo_out[5] !== 1)
                            $fatal(1, "wire tx=%h rx=%h bit=%d phase=%d tick=%d",
                                   reply, request, bit_no, phase, tick);
                    end
                end
            end
            repeat (16) step(0, 0);
            if (uio_oe !== 8'h30 || uio_out !== 0) $fatal(1, "trailing release");
            repeat (8) step(0, 4);
            if (uo_out[7:5] !== 3'b101 || uio_out !== 8'h10 || uio_oe !== 8'h30)
                $fatal(1, "completion tx=%h rx=%h", reply, request);
            step(8'h63, 4);
            if (uo_out !== 1) $fatal(1, "RX invalid");
            step(8'h62, 4);
            if (uo_out !== request) $fatal(1, "RX expected=%h actual=%h", request, uo_out);
            step(8'h61, 4);
            if (uo_out !== reply) $fatal(1, "TX changed");
        end
    endtask

    initial begin
        clk = 0;
        count = 0;
        if (!$value$plusargs("vectors=%s", filename)) $fatal(1, "missing vectors");
        fd = $fopen(filename, "r");
        if (fd == 0) $fatal(1, "cannot open vectors");
        record = 0;
        if ($value$plusargs("record=%s", capture)) begin
            record = $fopen(capture, "w");
            if (record == 0) $fatal(1, "cannot write observations");
        end
        while (!$feof(fd)) begin
            status = $fscanf(fd, "%h\n", vector);
            if (status == 1) begin
                rst_n = vector[41];
                ena = vector[40];
                step(vector[39:32], vector[31:24]);
                if (record != 0)
                    $fdisplay(record, "%02h%02h%02h", uo_out, uio_out, uio_oe);
                else if ({uo_out, uio_out, uio_oe} !== vector[23:0])
                    $fatal(1, "edge %d input %h expected %h got %h %h %h",
                           count, vector[47:24], vector[23:0], uo_out, uio_out, uio_oe);
                count = count + 1;
            end else if (!$feof(fd)) $fatal(1, "invalid vector");
        end
        $fclose(fd);
        if (record != 0) $fclose(record);
        if (count == 0) $fatal(1, "no vectors");
        $display("PIN_EDGES=%0d", count);
        if ($test$plusargs("pairs")) begin
            for (tx = 0; tx < 256; tx = tx + 1)
                for (rx = 0; rx < 256; rx = rx + 1)
                    sweep_pair(tx[7:0], rx[7:0], 16'hffff);
            $display("BYTE_PAIRS=%0d", tx * rx);
            for (tx = 0; tx < 256; tx = tx + 1)
                for (rx = 0; rx < 256; rx = rx + 1)
                    sweep_pair(tx[7:0] ^ 8'ha5, rx[7:0] ^ 8'h3c, {tx[7:0], rx[7:0]});
            $display("WIDTH_SCHEDULES=%0d", tx * rx);
        end
        $finish;
    end
endmodule
`default_nettype wire
