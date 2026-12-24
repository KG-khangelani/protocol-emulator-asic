// SPDX-License-Identifier: Apache-2.0
// Three independent chips, three public loaders. The only connections between
// them during runtime are digital pins and one common externally supplied clock.
`timescale 1ns/1ps
`default_nettype none

module chain;
    reg clk, loading, run_now, write_tx;
    integer selected;
    reg [47:0] boot;
    reg [1:0] lines;
    wire [7:0] value [0:2], oe [0:2], status [0:2], wire_input [0:2];
    wire [7:0] decoded = value[0] & oe[0];
    wire [7:0] verdict = value[1] & oe[1];
    assign wire_input[0] = {6'd0, lines};
    assign wire_input[1] = {6'd0, decoded[5:4]};
    assign wire_input[2] = {5'd0, decoded[6], verdict[4], decoded[4]};

    for (genvar i=0; i<3; i=i+1) begin : machine
        wire active = selected == i;
        wire reset_n = loading ? (active ? boot[41] : selected > i) : 1'b1;
        wire enable = loading ? (active && boot[40]) : run_now;
        wire [7:0] ui = loading ? (active ? boot[39:32] : 8'd0) : (write_tx ? 8'he1 : 8'd0);
        wire [7:0] idle = i == 0 ? 8'd2 : 8'd0;
        wire [7:0] pads = loading ? (active ? boot[31:24] : idle) :
                          write_tx ? 8'd0 : run_now ? wire_input[i] : idle;
        tt_um_khangelani_protocol_emulator chip (
            .clk(clk), .rst_n(reset_n), .ena(enable), .ui_in(ui), .uio_in(pads),
            .uo_out(status[i]), .uio_out(value[i]), .uio_oe(oe[i])
        );
    end

    task automatic step;
        begin
            #5 clk = 1;
            #10 clk = 0;
            #5;
        end
    endtask

    task automatic load(input integer index, input string path);
        integer fd, count;
        begin
            selected = index;
            fd = $fopen(path, "r");
            if (fd == 0) $fatal(1, "missing boot %s", path);
            count = 0;
            while ($fscanf(fd, "%h\n", boot) == 1) begin
                step();
                if ({status[index], value[index], oe[index]} !== boot[23:0])
                    $fatal(1, "load %0d at %0d", index, count);
                count = count + 1;
            end
            if (count == 0 || !$feof(fd)) $fatal(1, "broken boot");
            $fclose(fd);
            $display("LOAD %0d %0d", index, count);
        end
    endtask

    task automatic restart;
        begin
            write_tx = 1;
            run_now = 1;
            step();
            if ({oe[0],oe[1],oe[2]} !== 0) $fatal(1, "loader contention");
            write_tx = 0;
            run_now = 0;
            repeat (2) step();
            run_now = 1;
        end
    endtask

    integer fd, count, n, i, phase, accepted, trials, strobes, marks;
    reg [87:0] row;
    reg [79:0] symbols;
    reg [15:0] field;
    reg good;

    task automatic score_tick(input [1:0] next_line);
        begin
            lines = next_line;
            step();
            for (integer d=0; d<3; d=d+1) begin
                if (status[d][5] !== 1 || status[d][7:6] == 3 ||
                    oe[d] !== (d == 0 ? 240 : 48)) $fatal(1, "ownership %h %0d", field, d);
            end
            if (value[0][4]) begin
                if (strobes >= 16 || value[0][5] !== field[15-strobes])
                    $fatal(1, "data %h at %0d", field, strobes);
                strobes = strobes + 1;
            end
            if (value[1] != 0) begin
                if (value[1] !== (good ? 16 : 32)) $fatal(1, "CRC %h", field);
                marks = marks + 1;
            end
            if (value[2] != 0 && (value[2] !== (good ? 16 : 32) ||
                                  (good && (marks != 1 || value[0] != 64))))
                $fatal(1, "premature or wrong verdict %h", field);
        end
    endtask

    task automatic packet(input integer num, input integer offset);
        integer k, width;
        begin
            restart();
            strobes = 0;
            marks = 0;
            repeat (6) score_tick(2);
            for (k=0; k<n; k=k+1) begin
                width = ((k+1)*num+offset)/6 - (k*num+offset)/6;
                repeat (width) score_tick(symbols[2*k+:2]);
            end
            repeat (26) score_tick(2);
            if (strobes != 16 || marks != 1 || value[0] !== 64 || status[0][7:6] !== 2 ||
                status[1][7:6] === 2 || status[2][7:6] !== 2 || value[2] !== (good ? 16 : 32))
                $fatal(1, "packet %h %0d/6 +%0d strobes=%0d CRC=%0d line=%h result=%h",
                       field, num, offset, strobes, marks, value[0], value[2]);
            trials = trials + 1;
            if (value[2] == 16) accepted = accepted + 1;
        end
    endtask

    string prefix, path;
    initial begin
        clk = 0;
        run_now = 0;
        write_tx = 0;
        loading = 1;
        lines = 2;
        if (!$value$plusargs("root=%s", prefix)) $fatal(1, "missing root");
        load(0, {prefix, "/line.hex"});
        load(1, {prefix, "/crc.hex"});
        load(2, {prefix, "/join.hex"});
        loading = 0;
        fd = $fopen({prefix, "/wire.hex"}, "r");
        if (fd == 0) $fatal(1, "no vectors");
        count = 0;
        while ($fscanf(fd, "%h\n", row) == 1) begin
            write_tx = row[87:80] == 0;
            run_now = row[87:80] != 2;
            lines = row[73:72];
            step();
            if ({status[0],value[0],oe[0],status[1],value[1],oe[1],
                  status[2],value[2],oe[2]} !== row[71:0])
                $fatal(1, "chain edge %0d at %h %h %h / %h %h %h / %h %h %h expected %h",
                       count,status[0],value[0],oe[0],status[1],value[1],oe[1],
                       status[2],value[2],oe[2],row[71:0]);
            count = count+1;
        end
        if (count == 0 || !$feof(fd)) $fatal(1, "truncated vectors");
        $fclose(fd);
        $display("WIRE %0d", count);
        if ($value$plusargs("sweep=%s", path)) begin
            fd = $fopen(path, "r");
            if (fd == 0) $fatal(1, "no sweep");
            trials = 0;
            accepted = 0;
            count = 0;
            while ($fscanf(fd, "%d %h %h %h\n", n, symbols, field, good) == 4) begin
                if (n < 35 || n > 38 || count[15:0] !== field) $fatal(1, "bad field order");
                for (phase=0; phase<6; phase=phase+2) packet(200, phase);
                if (good) begin
                    for (phase=0; phase<6; phase=phase+1) begin
                        packet(197, phase);
                        packet(203, phase);
                    end
                end
                count = count+1;
            end
            if (count != 65536 || !$feof(fd)) $fatal(1, "short sweep");
            $fclose(fd);
            $display("SWEEP %0d %0d", trials, accepted);
        end
        $finish;
    end
endmodule
`default_nettype wire
