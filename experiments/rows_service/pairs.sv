/* SPDX-License-Identifier: Apache-2.0 */
// One cold load. Every runtime reply/request pair, every half-width vector once.
// Observe the entire driven waveform from physical pin times. Read RX only at the end.
`timescale 1ns/1ps
`default_nettype none
module pairs;
    reg clk, rst_n, ena;
    reg [7:0] ui_in, uio_in;
    wire [7:0] uo_out, uio_out, uio_oe;
    tt_um_khangelani_protocol_emulator dut (.*);

    integer fd, entries, scan, expected, i, j, k, total, position, reply_bit;
    integer age, low, upper, duration;
    reg [87:0] row;
    reg [7:0] tx, rx;
    reg [15:0] widths;
    reg mosi, previous;
    string filename;
    task automatic step(input [7:0] ui, input [7:0] pins, input go);
        begin
            ui_in = ui;
            uio_in = pins;
            ena = go;
            #5 clk = 1;
            #10 clk = 0;
            #5;
        end
    endtask
    task automatic expect_pins(input [7:0] value, input [7:0] enables, input halted);
        begin
            if (uio_out !== value || uio_oe !== enables || uo_out[7] !== halted || !uo_out[5] || uo_out[7:6] == 3)
                $fatal(1,"pair %h widths %h position %d %d expected %h/%h got %h/%h status %h",
                       i, widths, position, age, value, enables, uio_out, uio_oe, uo_out);
            total = total+1;
        end
    endtask
    initial begin
        clk = 0;
        ena = 0;
        rst_n = 0;
        ui_in = 0;
        uio_in = 0;
        if (!$value$plusargs("load=%s",filename) || !$value$plusargs("count=%d",expected)) $fatal(1,"args");
        fd = $fopen(filename, "r");
        if (!fd) $fatal(1,"file");
        entries = 0;
        while (!$feof(fd)) begin
            scan = $fscanf(fd, "%h\n", row);
            if (scan == 1) begin
                rst_n = row[81];
                step(row[79:72],row[71:64],row[80]);
                if (uo_out !== row[63:56] || uio_oe !== row[47:40] ||
                    (ui_in[7:6] != 3 && uio_out !== row[55:48])) $fatal(1,"load %d", entries);
                entries = entries+1;
            end else if (scan != -1) $fatal(1,"malformed");
        end
        $fclose(fd);
        if (!expected || entries != expected || !rst_n) $fatal(1,"load count");

        total = 0;
        for (i=0; i<65536; i=i+1) begin
            tx = i[15:8];
            rx = i[7:0];
            // Odd multiplier permutes the full 16-bit ring.
            widths = (i*25773+12987) & 65535;
            step(8'he1,tx,1);
            if (uio_oe !== 0) $fatal(1,"loader");
            repeat (2) step(0,4,0);
            repeat (5) begin
                step(0,4,1);
                expect_pins(0,48,0);
            end
            previous = 0;
            for (position=0; position<8; position=position+1) begin
                low = 15+widths[2*position];
                upper = 15+widths[2*position+1];
                duration = low+upper;
                reply_bit = 7-position;
                for (age=0; age<duration; age=age+1) begin
                    mosi = rx[reply_bit] ^ (age < 29);
                    step(0,{6'b0,mosi,age >= low},1);
                    expect_pins((age >= 4 ? tx[reply_bit] : previous) ? 8 : 0,
                                (position == 0 && age < 4) ? 48 : 56,0);
                end
                previous = tx[reply_bit];
            end
            for (k=0; k<26; k=k+1) begin
                step(0,k < 16 ? 0 : 4,1);
                expect_pins(k < 4 && previous ? 8 : k >= 19 ? 16 : 0, k < 4 ? 56 : 48,k >= 20);
            end
            step(8'h62,4,1);
            if (uo_out !== rx) $fatal(1,"wrong byte %h got %h", i, uo_out);
            step(8'h63,4,1);
            if (uo_out !== 1) $fatal(1,"invalid byte %h",i);
        end
        $display("B1 PAIRS %0d clocks=%0d",i,total);
        $finish;
    end
endmodule
`default_nettype wire
