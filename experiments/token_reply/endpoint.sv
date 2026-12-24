// SPDX-License-Identifier: Apache-2.0
// Digital IN peer. Uses only the top-level pads. Each packet in a stream
// follows the previous one without reset, host intervention or a second load.
`timescale 1ns/1ps
`default_nettype none
module endpoint;
    reg clk, loading, host;
    reg [1:0] symbol;
    reg [47:0] boot;
    wire [7:0] uo_out, uio_out, uio_oe;
    wire [7:0] ui_in = loading ? boot[39:32] : 8'd0;
    wire ena = loading ? boot[40] : 1'b1;
    wire rst_n = loading ? boot[41] : 1'b1;
    wire [7:0] uio_in = loading ? boot[31:24] :
        host ? {6'b0, symbol} : (uio_oe == 3 ? uio_out : 8'd2);
    tt_um_khangelani_protocol_emulator dut (.*);

    integer stream, count, k, p, loads, ticks, accepts, held, lo, hi;
    integer load_edges, cells, period, shift, answer;
    reg [79:0] packet;
    string path;

    task automatic step;
        begin
            #5 clk=1;
            #10 clk=0;
            #5;
            ticks = ticks + 1;
        end
    endtask

    // Independent wire template for SYNC, PID 5A, SE0, J. Signal transitions
    // lie within one clock of their ideal positions in a 19-cell response.
    function automatic [7:0] reference(input integer n);
        if      (n < 33)  reference=1;
        else if (n < 67)  reference=2;
        else if (n < 100) reference=1;
        else if (n < 134) reference=2;
        else if (n < 167) reference=1;
        else if (n < 201) reference=2;
        else if (n < 267) reference=1;
        else if (n < 333) reference=2;
        else if (n < 433) reference=1;
        else if (n < 500) reference=2;
        else if (n < 533) reference=1;
        else if (n < 600) reference=0;
        else              reference=2;
    endfunction

    task automatic score(input integer reply_tick);
        reg [7:0] want;
        begin
            step();
            if (uo_out[5] !== 1 || uo_out[7:6] === 3 ||
                (answer != 2 && uo_out[7] !== 0))
                $fatal(1, "fault or halt in trial %0d at tick %0d", count, ticks);
            if (host && uio_oe !== 0) $fatal(1, "contention in trial %0d", count);
            if (reply_tick >= 0 && reply_tick < 633) begin
                want = reference(reply_tick);
                if (uio_oe !== 3 || uio_out !== want)
                    $fatal(1, "reply %0d tick %0d got %h/%h want %h/03",
                           count,reply_tick,uio_out,uio_oe,want);
            end else if (uio_oe !== 0 || uio_out !== 0)
                $fatal(1, "unexpected drive %0d %0d %h/%h",count,ticks,uio_out,uio_oe);
        end
    endtask

    task automatic trial;
        integer width, end_j, start_j, start_reply, gap, i;
        begin
            if (load_edges > 0) begin
                loading = 1;
                for (k=0; k<load_edges; k=k+1) begin
                    if ($fscanf(stream, "%h\n", boot) != 1) $fatal(1, "short load");
                    step();
                    if ({uo_out,uio_out,uio_oe} !== boot[23:0]) $fatal(1, "load %0d step %0d",loads,k);
                end
                loads = loads + 1;
                loading = 0;
                host = 0;
                repeat (6) score(-1);
            end
            if (cells < 30 || cells > 40 || answer < 0 || answer > 2) $fatal(1, "bad stimulus");
            host = 1;
            for (k=0; k<cells; k=k+1) begin
                symbol = packet[2*k+:2];
                width = ((k+1)*period+shift)/6 - (k*period+shift)/6;
                repeat (width) score(-1);
            end
            host = 0;
            start_j = ((cells-1)*period+shift)/6;
            end_j = (cells*period+shift)/6;
            start_reply = (15*period+shift)/6 + 133 + ((cells-16)*100+1)/3;
            if (answer == 1) begin
                gap = start_reply - start_j;
                if (gap < 67 || gap > 216) $fatal(1, "turnaround out of range");
                if (gap < lo) lo = gap;
                if (gap > hi) hi = gap;
                for (i=end_j; i<start_reply+633; i=i+1) score(i-start_reply);
                accepts = accepts + 1;
            end
            // Released line, then the next packet. Includes the release edge.
            repeat (260) score(-1);
            if (answer == 2) begin
                if (uo_out[7:6] !== 2) $fatal(1, "missing failing control");
                held = held + 1;
            end
            count = count+1;
        end
    endtask

    initial begin
        clk=0; loading=1; host=0; symbol=2;
        count=0; loads=0; ticks=0; accepts=0; held=0; lo=1000; hi=0;
        if (!$value$plusargs("stream=%s",path)) $fatal(1, "missing stream");
        stream = $fopen(path,"r");
        if (stream == 0) $fatal(1, "no packet file");
        while ($fscanf(stream,"%d %d %h %d %d %d\n",load_edges,cells,packet,period,shift,answer) == 6)
            trial();
        if (count==0 || !$feof(stream)) $fatal(1,"truncated sequence");
        $fclose(stream);
        $display("CHECKED %0d %0d %0d %0d %0d %0d %0d",loads,count,accepts,held,ticks,lo,hi);
        $finish;
    end
endmodule
`default_nettype wire
