// SPDX-License-Identifier: Apache-2.0
// Three complete tops. One enabled epoch and a common raw STOP stimulus.
// Reads are based only on the physical status at the requested deadline.
`timescale 1ns/1ps
`default_nettype none
module bank;
    reg clk, loading, start;
    reg [2:0] stop, inspect, halted;
    reg [47:0] boot [0:2];
    wire [7:0] status [0:2], gpio [0:2], oe [0:2];
    for (genvar g=0; g<3; g=g+1) begin : copies
        wire [7:0] data = loading ? boot[g][39:32] : (inspect[g] ? 8'h66 : 8'd0);
        wire [7:0] pads = loading ? boot[g][31:24] :
                          {(gpio[g][7:2] & oe[g][7:2]),stop[g],start};
        tt_um_khangelani_protocol_emulator dut (
            .clk(clk), .ena(loading ? boot[g][40] : 1'b1), .rst_n(loading ? boot[g][41] : 1'b1),
            .ui_in(data), .uo_out(status[g]), .uio_in(pads), .uio_out(gpio[g]), .uio_oe(oe[g])
        );
    end
    integer stream, edges, trials, loads, onset, width, shift, second, last, at;
    integer d, k, t, tag, when_halted [0:2];
    reg [7:0] mask [0:2], stopped_data [0:2], stopped_pc [0:2];
    reg [47:0] word;
    string path;

    task automatic step;
        begin
            #5 clk=1;
            #10 clk=0;
            #5;
            edges=edges+1;
        end
    endtask

    task automatic trial;
        begin
            if (loads<=0 || onset<0 || width<0 || last<onset+width || shift<0 || shift>1)
                $fatal(1,"bad experiment");
            loading=1; start=0; stop=0; inspect=0; halted=0;
            for (k=0; k<loads; k=k+1) begin
                for (d=0; d<3; d=d+1) begin
                    if ($fscanf(stream,"%h\n",word)!=1) $fatal(1,"short boot");
                    boot[d]=word;
                    when_halted[d]=-1;
                end
                step();
                for (d=0; d<3; d=d+1)
                    if ({status[d],gpio[d],oe[d]} !== boot[d][23:0])
                        $fatal(1,"load %0d copy %0d edge %0d",trials,d,k);
            end
            loading=0;
            for (t=-7; t<=last; t=t+1) begin
                start=(t==-1);
                for (d=0; d<3; d=d+1) begin
                    at=onset+(d==0 ? shift : 0);
                    stop[d]=(t>=at && t<at+width) || (t==second && second>=0);
                end
                step();
                for (d=0; d<3; d=d+1) begin
                    if ((t>=-1 && oe[d] !== mask[d]) || (oe[d]&3)!==0 || (gpio[d]&~oe[d])!==0)
                        $fatal(1,"invalid drive %0d copy %0d at %0d",trials,d,t);
                    if (status[d][7:5] === 3'b101) begin
                        if (!halted[d]) begin
                            when_halted[d]=t;
                            halted[d]=1;
                            stopped_pc[d]=status[d];
                            stopped_data[d]=gpio[d];
                        end
                        if (stopped_pc[d]!==status[d] || stopped_data[d]!==gpio[d])
                            $fatal(1,"unstable capture");
                    end else if (halted[d] || (status[d][7:5]!==3'b001 && status[d][7:5]!==3'b011))
                        $fatal(1,"fault or restart %0d copy %0d at %0d",trials,d,t);
                end
            end
            // No transition time, GPIO or PC of a running device is decoded.
            // These flags are a single public status observation after 'last'.
            for (d=0; d<3; d=d+1) inspect[d]=(status[d][7:5]===3'b101);
            start=0; stop=0;
            for (k=0; k<8; k=k+1) begin
                step();
                for (d=0; d<3; d=d+1) begin
                    if (oe[d]!==mask[d]) $fatal(1,"lost direction");
                    if (inspect[d]) begin
                        if (status[d][4:0]!==stopped_pc[d][4:0] || gpio[d]!==stopped_data[d])
                            $fatal(1,"read changed latched data");
                        if (k==0) stopped_pc[d]=status[d];
                        if (stopped_pc[d]!==status[d] || status[d][7]!==0)
                            $fatal(1,"unstable full PC");
                    end else if (status[d][7:5]!==3'b001 && status[d][7:5]!==3'b011)
                        $fatal(1,"late capture or fault");
                end
            end
            for (d=0; d<3; d=d+1) begin
                tag=inspect[d] ? status[d] : -1;
                $display("READ %0d %0d %0d %0d %0d %0d",trials,d,when_halted[d],tag,
                         inspect[d] ? gpio[d] : 0,oe[d]);
            end
            trials=trials+1;
        end
    endtask

    initial begin
        clk=0; loading=1; start=0; stop=0; inspect=0; trials=0; edges=0;
        mask[0]=0; mask[1]=28; mask[2]=252;
        if (!$value$plusargs("stream=%s",path)) $fatal(1,"missing stream");
        stream=$fopen(path,"r");
        if (stream==0) $fatal(1,"cannot open stream");
        while ($fscanf(stream,"%d %d %d %d %d %d\n",loads,onset,width,shift,second,last)==6)
            trial();
        if (trials==0 || !$feof(stream)) $fatal(1,"incomplete campaign");
        $fclose(stream);
        $display("CHECKED %0d %0d",trials,edges);
        $finish;
    end
endmodule
`default_nettype wire
