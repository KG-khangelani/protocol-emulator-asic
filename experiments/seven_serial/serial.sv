// SPDX-License-Identifier: Apache-2.0
// The testbench uses only the public pads, including for program readback.
`timescale 1ps/1ps
`default_nettype none
module serial_public;
    reg clk, rst_n, ena;
    reg [7:0] ui_in, uio_in;
    wire [7:0] uo_out, uio_out, uio_oe;
    tt_um_khangelani_protocol_emulator dut (.*);

    integer fd, record, count, scan, sweep, pair;
    string vectors, observations;
    reg [47:0] row;
    reg [7:0] status, pins, oe, raw, valid, pc, held;

    // The pair sweep reuses a publicly read-back image. Each pair gets new
    // payload writes and two disabled idle clocks before its execution.
    task automatic step(input [7:0] ui, input [7:0] value, input active);
        begin
            ui_in = ui;
            uio_in = value;
            ena = active;
            #5000 clk = 1;
            #10000 clk = 0;
            #4998;
            if (!active || ui[7]) #2;
        end
    endtask

    task automatic batch(input [7:0] a, input [7:0] b, input integer profile);
        integer n, cell_no, k, finish;
        reg [7:0] payload, expected_data, expected_level;
        reg expected_valid;
        begin
            if (profile == 1) begin
                step(8'he1, a, 1);
                step(8'he4, b, 1);
                repeat (2) step(0, 0, 0);
                finish = 43;
            end else begin
                step(8'he1, 255, 1);
                step(8'he4, 255, 1);
                repeat (2) step(0, 2, 0);
                finish = 86;
            end
            if (uo_out !== 8'h20 || uio_oe !== 0) $fatal(1, "batch rearm");
            for (n=1; n<=finish; n=n+1) begin
                // TX starts at edge 3, P=2. RX sees its start at raw edge 5
                // with P=4. The two-stage input reaches the engine at 7.
                cell_no = profile == 1 ? (n-3)/2 : (n-5)/4;
                k = cell_no % 10;
                payload = cell_no < 10 ? a : b;
                if (n < (profile == 1 ? 3 : 5) || cell_no >= 20 || k == 9)
                    expected_level = 1;
                else if (k == 0)
                    expected_level = 0;
                else
                    expected_level = {7'b0, payload[k-1]};
                if (profile == 1) begin
                    step(0, 0, 1);
                    if (uio_out !== expected_level || uio_oe !== 1)
                        $fatal(1, "TX pair %h %h edge %0d", a, b, n);
                    expected_valid = n >= 20;
                    expected_data = 0;
                end else begin
                    step(0, expected_level << 1, 1);
                    expected_level = {7'b0, n >= (profile == 2 ? 13 : 12)};
                    if (uio_out !== expected_level || uio_oe !== expected_level)
                        $fatal(1, "RX direction %h %h edge %0d", a, b, n);
                    expected_valid = n >= 41;
                    // Payload writes invalidate RX but retain the preceding
                    // raw byte. Count across wrap as well as within a row.
                    expected_data = n < 41 ? ({a,b} == 0 ? 0 : b - 8'd1) : (n < 81 ? a : b);
                end
                if ((n < finish && (uo_out[7] !== 0 || uo_out[5] !== 1)) ||
                    (n == finish && uo_out !== 8'ha7))
                    $fatal(1, "terminal %h %h edge %0d", a, b, n);
                ui_in = 8'h62;
                #1;
                if (uo_out !== expected_data) $fatal(1, "RX pair %h %h edge %0d", a, b, n);
                if (profile != 1 && {a,b} == 2 && n == 1)
                    $display("RETAINED before=0001 after=0002 raw=%02h", uo_out);
                ui_in = 8'h63;
                #1;
                if (uo_out !== {7'b0, expected_valid}) $fatal(1, "valid pair %h %h edge %0d", a, b, n);
            end
        end
    endtask

    initial begin
        clk = 0;
        rst_n = 0;
        ena = 0;
        ui_in = 0;
        uio_in = 0;
        count = 0;
        if (!$value$plusargs("vectors=%s", vectors) ||
            !$value$plusargs("observations=%s", observations))
            $fatal(1, "missing file names");
        fd = $fopen(vectors, "r");
        record = $fopen(observations, "w");
        if (!fd || !record) $fatal(1, "file open failed");
        while (!$feof(fd)) begin
            scan = $fscanf(fd, "%h\n", row);
            if (scan == 1) begin
                // Quarter boundaries precede the integer rising edge by 1 ps.
                // Each record starts 10 ps after the previous rising edge.
                #4989 uio_in = row[31:24];
                #5000 uio_in = row[23:16];
                #1 clk = 0;
                rst_n = row[41];
                ena = row[40];
                ui_in = row[39:32];
                #4999 uio_in = row[15:8];
                #5000 uio_in = row[7:0];
                #1 clk = 1;
                #1;
                held = uo_out;
                status = held;
                // Host drives on a loader write. Check direction there, not
                // the value behind a disabled driver on an uninitialized SRAM.
                pins = ui_in[7:6] == 2'b11 ? 0 : uio_out;
                oe = uio_oe;
                raw = 0;
                valid = 0;
                pc = 0;
                if (row[42]) begin
                    ui_in = 0;
                    #1 status = uo_out;
                    ui_in = 8'h62;
                    #1 raw = uo_out;
                    ui_in = 8'h63;
                    #1 valid = uo_out;
                    ui_in = 8'h66;
                    #1 pc = uo_out;
                    ui_in = row[39:32];
                    #1;
                    if ({uo_out, uio_out, uio_oe} !== {held, pins, oe})
                        $fatal(1, "selector disturbed outputs %0d", count);
                end else begin
                    #5;
                end
                if (^{status, pins, oe, raw, valid, pc, held} === 1'bx)
                    $fatal(1, "unknown public value %0d", count);
                $fdisplay(record, "%h", {status, pins, oe, raw, valid, pc, held});
                count = count + 1;
                #4;
            end else if (!$feof(fd))
                $fatal(1, "invalid vector");
        end
        $fclose(fd);
        $fclose(record);
        if (!count) $fatal(1, "empty input");
        $display("PUBLIC edges=%0d", count);
        if ($value$plusargs("sweep=%d", sweep)) begin
            if (sweep < 1 || sweep > 3) $fatal(1, "unknown pair sweep");
            #9990 clk = 0;
            for (pair=0; pair<65536; pair=pair+1)
                batch(pair[15:8], pair[7:0], sweep);
            $display("SWEEP profile=%0d pairs=%0d", sweep, pair);
        end
        $finish;
    end
endmodule
`default_nettype wire
