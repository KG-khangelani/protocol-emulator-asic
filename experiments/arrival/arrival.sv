// SPDX-License-Identifier: Apache-2.0
// A common clock and common START. No active host reads until after capture.
// The eight-copy bench drives two independent banks of three and five.
`timescale 1ns/1ps
`default_nettype none
module arrival_one;
    arrival #(.N(1)) campaign();
endmodule
module arrival_many;
    arrival #(.N(8)) campaign();
endmodule
module arrival_four;
    arrival #(.N(4)) campaign();
endmodule
module arrival #(parameter integer N=1);
    reg clk, loading, start;
    reg [N-1:0] stop, feedback, inspect;
    reg [47:0] boot [0:N-1];
    wire [7:0] uo [0:N-1], gpio [0:N-1], oe [0:N-1];
    for (genvar g=0; g<N; g=g+1) begin : monitors
        wire [7:0] ui = loading ? boot[g][39:32] : (inspect[g] ? 8'h66 : 8'd0);
        wire [5:0] readback = feedback[g] ? (gpio[g][7:2] & oe[g][7:2]) : 6'd0;
        wire [7:0] pads = loading ? boot[g][31:24] : {readback,stop[g],start};
        tt_um_khangelani_protocol_emulator dut (
            .clk(clk), .ena(loading ? boot[g][40] : 1'b1), .rst_n(loading ? boot[g][41] : 1'b1),
            .ui_in(ui), .uo_out(uo[g]), .uio_in(pads), .uio_out(gpio[g]), .uio_oe(oe[g])
        );
    end

    integer fd, trials, ticks, loads, idle, last, d, k, t, tag, fb;
    integer onset [0:N-1], width [0:N-1], expected [0:N-1], pc [0:N-1], count [0:N-1];
    reg [7:0] mask [0:N-1];
    reg [47:0] word;
    string path;

    task automatic step;
        begin
            #5 clk=1;
            #10 clk=0;
            #5;
            ticks=ticks+1;
        end
    endtask

    task automatic score(input integer index, input integer tick);
        begin
            if (tick>=-1 && oe[index] !== mask[index])
                $fatal(1,"bad direction on trial %0d lane %0d at %0d",trials,index,tick);
            if ((oe[index]&3) !== 0 || (gpio[index]&~oe[index]) !== 0)
                $fatal(1,"unowned drive on trial %0d lane %0d at %0d",trials,index,tick);
            if (inspect[index]) begin
                if (uo[index] !== pc[index][7:0] || gpio[index] !== (count[index]<<2))
                    $fatal(1,"bad PC read %0d lane %0d at %0d",trials,index,tick);
            end else if (expected[index]>=0 && tick>=expected[index]) begin
                if (uo[index] !== {3'b101,pc[index][4:0]} || gpio[index] !== (count[index]<<2))
                    $fatal(1,"no capture %0d lane %0d at %0d got %h %h",trials,index,tick,uo[index],gpio[index]);
            end else if (uo[index][7:5] !== 3'b001 && uo[index][7:5] !== 3'b011)
                $fatal(1,"early halt or fault %0d lane %0d at %0d got %h",trials,index,tick,uo[index]);
        end
    endtask

    task automatic trial;
        integer a,b,c,e,f,h;
        begin
            if (loads<1 || idle<5 || last<0) $fatal(1,"invalid length");
            inspect=0; stop=0; start=0; loading=1;
            for (d=0; d<N; d=d+1) begin
                if ($fscanf(fd,"%d %d %d %d %d %d %d\n",a,b,fb,c,e,f,h)!=7)
                    $fatal(1,"short case");
                onset[d]=a; width[d]=b; feedback[d]=fb[0]; mask[d]=c;
                expected[d]=e; pc[d]=f; count[d]=h;
                if (a<0 || b<0 || fb<0 || fb>1 || c<0 || c>252 || (c&3)!=0 ||
                    e< -1 || e>last || (e>=0 && (f<0 || f>127 || h<0 || h>63)))
                    $fatal(1,"invalid case");
            end
            for (k=0; k<loads; k=k+1) begin
                for (d=0; d<N; d=d+1) begin
                    if ($fscanf(fd,"%h\n",word)!=1) $fatal(1,"short boot");
                    boot[d]=word;
                end
                step();
                for (d=0; d<N; d=d+1)
                    if ({uo[d],gpio[d],oe[d]} !== boot[d][23:0])
                        $fatal(1,"load mismatch %0d lane %0d tick %0d",trials,d,k);
            end
            loading=0;
            for (t=-idle-1; t<=last+8; t=t+1) begin
                start=(t==-1);
                for (d=0; d<N; d=d+1) begin
                    stop[d]=(t>=onset[d] && t<onset[d]+width[d]);
                    inspect[d]=(t>last && expected[d]>=0);
                end
                step();
                for (d=0; d<N; d=d+1) score(d,t);
            end
            for (d=0; d<N; d=d+1) begin
                tag=inspect[d] ? uo[d] : -1;
                $display("READ %0d %0d %0d %0d %0d",trials,d,tag,gpio[d],oe[d]);
            end
            trials=trials+1;
        end
    endtask

    initial begin
        clk=0; loading=1; start=0; inspect=0; feedback=0; stop=0; trials=0; ticks=0;
        if (!$value$plusargs("stream=%s",path)) $fatal(1,"missing stream");
        fd=$fopen(path,"r");
        if (!fd) $fatal(1,"cannot open stream");
        while ($fscanf(fd,"%d %d %d\n",loads,idle,last)==3) trial();
        if (!trials || !$feof(fd)) $fatal(1,"incomplete stream");
        $fclose(fd);
        $display("CHECKED %0d %0d %0d",N,trials,ticks);
        $finish;
    end
endmodule
`default_nettype wire
