/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// Prototype, second version. A configurable serial frame unit beside the timing
// engine. It owns line coding, clock recovery, bit stuffing and CRC. The program
// decides what every frame means. New here: CAN bit rules, deeper queues, and
// queues that a program can use without the serial part.
// See docs/specs/two-channel.md.
module frame_unit #(parameter integer AW = 6) (   // queues hold 2**AW bytes
    input wire clk, input wire rst_n, input wire ena, input wire run,
    // Configuration chain: 19 bytes, first byte written ends at the top.
    input wire cfg_write, input wire [7:0] cfg_data, output wire [7:0] cfg_top,
    // Synchronized line inputs {rx1, rx0}
    input wire [1:0] line_same, input wire [1:0] line_split,
    // The same two receive pins half a clock earlier {split, same}
    input wire [1:0] line_half,
    output reg [1:0] line_out, output reg line_drive, output wire one_wire,
    // Program side
    input wire op, input wire [26:0] op_word,
    output wire [15:0] events, output reg [23:0] head,
    output wire [4:0] more_events,
    // Queue access for the program. A move that is not ok changes nothing.
    input wire take_tx, input wire take_rx, input wire give, input wire give_last, input wire [7:0] give_byte,
    output wire take_tx_ok, output wire take_rx_ok, output wire give_ok, output wire [7:0] take_byte,
    // The other channel's program may add to the transmit queue
    input wire peer_give, input wire peer_last, input wire [7:0] peer_byte, output wire peer_ok,
    // Host side
    input wire host_push, input wire host_last, input wire [7:0] host_byte,
    input wire host_pop, input wire host_flush, input wire host_set, input wire host_clear,
    input wire host_set2, input wire host_clear2,
    output wire [9:0] rx_front, output wire [AW:0] rx_count, output wire [AW:0] tx_count,
    output reg tx_lost
);
    localparam [AW:0] Depth = {1'b1, {AW{1'b0}}};
    localparam [AW:0] One = {{AW{1'b0}}, 1'b1};
    reg [151:0] chain;
    assign cfg_top = chain[151:144];
    wire [143:0] cfg = chain[151:8];
    wire can    = chain[0];      // CAN bit rules, and only UIO0 is driven
    wire rx_off = chain[1];      // no serial receive; the queues belong to the program
    assign one_wire = can;
    always @(posedge clk)
        if (!rst_n) chain <= 152'd0;
        else if (ena && cfg_write) chain <= {chain[143:0], cfg_data};

    wire [7:0]  half      = cfg[143:136];
    wire        manchester = cfg[128];
    wire        stuff      = cfg[129];
    wire        split_pins = cfg[130];
    wire        idle_level = cfg[131];
    wire        crc_skip   = cfg[132];
    wire        tx_hold    = cfg[133];
    wire        rx_stream  = cfg[134];
    wire [7:0]  preamble   = cfg[127:120];
    wire [7:0]  sync       = cfg[119:112];
    wire [2:0]  pre_count  = cfg[106:104];
    wire [4:0]  last_a     = cfg[100:96];   // CRC width minus one
    wire [3:0]  last_b     = cfg[111:108];
    wire [31:0] poly_a     = cfg[95:64];
    wire [31:0] good_a     = cfg[63:32];
    wire [15:0] poly_b     = cfg[31:16];
    wire [15:0] good_b     = cfg[15:0];

    function automatic [31:0] step_a(input [31:0] c, input b, input [31:0] p);
        step_a = {1'b0, c[31:1]} ^ ((c[0] ^ b) ? p : 32'd0);
    endfunction
    function automatic [15:0] step_b(input [15:0] c, input b, input [15:0] p);
        step_b = {1'b0, c[15:1]} ^ ((c[0] ^ b) ? p : 16'd0);
    endfunction
    // All-ones initial value for the configured width. CAN starts at zero.
    wire [31:0] init_a = can ? 32'd0 : 32'hffffffff >> (5'd31 - last_a);
    wire [15:0] init_b = can ? 16'd0 : 16'hffff >> (4'd15 - last_b);

    // ---------------------------------------------------------------- op
    wire op_send     = op && op_word[26];
    wire op_header   = op_word[25];
    wire op_payload  = op_word[24];
    wire [1:0] op_crc = op_word[23:22];
    // Contradictory pairs are safe: drop beats keep, and forget beats resend.
    wire op_rx_commit = op && op_word[21] && !op_word[20];
    wire op_rx_drop   = op && op_word[20];
    wire op_rx_ack    = op && op_word[17];
    wire op_host_clear = op && op_word[16];

    reg [3:0] flags;
    reg host_flag, host_flag2;
    always @(posedge clk)
        if (!rst_n || !run) begin
            flags <= 4'd0;
            host_flag <= 1'b0;
            host_flag2 <= 1'b0;
        end else if (ena) begin
            if (host_set2) host_flag2 <= 1'b1;
            else if (host_clear2) host_flag2 <= 1'b0;
            if (op) flags <= (flags | op_word[15:12]) & ~op_word[11:8]
                             | (~flags & op_word[15:12] & op_word[11:8]);
            if (host_set) host_flag <= 1'b1;
            else if (host_clear || op_host_clear) host_flag <= 1'b0;
        end

    localparam [2:0] TIdle = 3'd0, TPre = 3'd1, TSync = 3'd2, THead = 3'd3,
                     TPay = 3'd4, TCrc = 3'd5, TEnd = 3'd6, TArm = 3'd7;
    reg [2:0] tstate;
    wire tx_busy = tstate != TIdle;
    // While a frame is being sent, its start in the queue cannot move.
    wire op_tx_commit = op && op_word[19] && !tx_busy;
    wire op_tx_rewind = op && op_word[18] && !op_word[19] && tx_hold && !tx_busy;

    // ----------------------------------------------------------- tx queue
    reg [8:0] tx_mem [0:(1<<AW)-1];
    reg [AW:0] tx_wr, tx_rd, tx_base;
    // Complete frames held, and how many of them were sent but not yet forgotten
    reg [AW:0] tx_frames, tx_sent;
    reg took_last;
    // Receive queue: written, written up to the end of a frame, visible to the reader, read
    reg [AW:0] rx_wr, rx_end, rx_ok, rx_rd;
    // The last place is kept for a byte that ends a frame, so a full queue never
    // joins two frames. A byte that finds no place sets tx_lost for the host.
    assign tx_count = tx_wr - tx_base;
    wire tx_room = tx_count < Depth - One;
    wire host_room = tx_room || (host_last && (tx_count != Depth));
    wire tx_none = tx_wr == tx_rd;
    wire [AW:0] tx_wait = tx_wr - tx_rd;
    wire [8:0] tx_front = tx_mem[tx_rd[AW-1:0]];
    wire unit_take;
    assign take_tx_ok = !tx_none && !tx_busy;
    // The host goes first when both remove a received byte in the same clock.
    wire rx_any = rx_ok != rx_rd;
    assign take_rx_ok = rx_any && !host_pop;
    assign take_byte = take_rx ? rx_front[7:0] : tx_front[7:0];
    wire tx_take = unit_take || (take_tx && take_tx_ok);
    // The host goes first when both add a byte in the same clock.
    assign peer_ok = run && tx_room && !host_push;
    wire tx_push = host_push ? host_room : (peer_give && tx_room);
    wire push_last = host_push ? host_last : peer_last;
    wire [7:0] push_byte = host_push ? host_byte : peer_byte;
    wire tx_took_last = tx_take && tx_front[8];
    wire [AW:0] tx_retired = !tx_hold ? (tx_took_last ? One : {(AW+1){1'b0}}) :
                             op_tx_commit ? tx_sent : {(AW+1){1'b0}};
    always @(posedge clk) begin
        if (tx_push && ena) tx_mem[tx_wr[AW-1:0]] <= {push_last, push_byte};
        if (!rst_n || !run) took_last <= 1'b0;
        else if (ena && take_tx && take_tx_ok) took_last <= tx_front[8];
        else if (ena && take_rx && take_rx_ok) took_last <= rx_front[8];
        if (!rst_n || !run || (ena && host_flush)) begin
            tx_wr <= {(AW+1){1'b0}}; tx_rd <= {(AW+1){1'b0}}; tx_base <= {(AW+1){1'b0}};
            tx_frames <= {(AW+1){1'b0}}; tx_sent <= {(AW+1){1'b0}}; tx_lost <= 1'b0;
        end else if (ena) begin
            if (host_push && !host_room) tx_lost <= 1'b1;
            if (tx_push) tx_wr <= tx_wr + One;
            if (op_tx_rewind) tx_rd <= tx_base;
            else if (tx_take) tx_rd <= tx_rd + One;
            if (tx_hold) begin
                if (op_tx_commit) tx_base <= tx_rd;
            end else if (tx_take) tx_base <= tx_rd + One;
            tx_frames <= tx_frames + ((tx_push && push_last) ? One : {(AW+1){1'b0}}) - tx_retired;
            if (tx_hold)
                tx_sent <= op_tx_rewind ? {(AW+1){1'b0}} :
                           (op_tx_commit ? {(AW+1){1'b0}} : tx_sent) + (tx_took_last ? One : {(AW+1){1'b0}});
        end
    end

    // ------------------------------------------------------- transmitter
    reg [7:0] tcnt;
    reg second_half;
    reg [7:0] tshift, thead;
    reg [4:0] tbit;
    reg [2:0] tpre, tones, tend;
    reg tlast, has_head, has_pay;
    reg tx_first;                    // no byte after the sync byte was sent yet
    reg [1:0] crc_sel;
    reg [31:0] tcrc_a;
    reg [15:0] tcrc_b;
    reg level, cur_bit, tx_under;
    wire half_end = tcnt == half - 8'd1;
    // CAN: bits start with the receiver's bit clock, so all senders stay in step.
    // The first byte waits in TArm until the bus was idle for eleven bits, or
    // joins a start bit that another node sends after ten.
    wire bus_tick, bus_start, bus_lost;
    reg armed;
    // Emptying the queue during a send ends that frame as an underrun, so bytes
    // queued afterwards never join it.
    reg tx_cut;
    wire can_go = (tstate == TArm) && armed && !tx_cut && bus_tick && bus_start;
    wire bit_edge = can ? (tx_busy && (tstate != TArm) && bus_tick) || can_go
                        : tx_busy && half_end && second_half;
    wire stuff_now = can ? (tones == 3'd5) : stuff && (tones == 3'd6);
    wire crc_bit = can ? tcrc_a[0] : (crc_sel == 2'd1) ? ~tcrc_a[0] : ~tcrc_b[0];
    wire data_bit = can ? tshift[7] : tshift[0];     // CAN sends the high bit first
    wire next_bit = stuff_now ? (can && !cur_bit) : (tstate == TCrc) ? crc_bit : data_bit;
    // A set IDE bit in the third byte skips the four filler bits after it.
    wire tx_skip = can && (tstate == TPay) && (tpre == 3'd2) && (tbit == 5'd2) && data_bit;
    wire byte_state = (tstate == TPre) || (tstate == TSync) || (tstate == THead) || (tstate == TPay);
    wire byte_done = byte_state && (tbit[2:0] == 3'd7);
    wire crc_done = tbit == ((crc_sel == 2'd1) ? last_a : {1'b0, last_b});
    wire emit = bit_edge && (tstate != TEnd);
    wire advance = emit && !stuff_now;
    wire want_pay = advance && byte_done &&
        (((tstate == TSync) && !has_head && has_pay) || ((tstate == THead) && has_pay) ||
         ((tstate == TPay) && !tlast));
    wire tx_stop = tx_none || tx_cut;
    wire arm_take = (tstate == TArm) && !armed && !tx_stop;
    assign unit_take = (want_pay && !tx_stop) || arm_take;
    // After the last body byte: CRC or the end sequence
    wire body_done = advance && byte_done &&
        (((tstate == TSync) && !has_head && !has_pay) || ((tstate == THead) && !has_pay) ||
         ((tstate == TPay) && tlast));
    wire tx_covered = ((tstate == THead) || (tstate == TPay)) && !(crc_skip && tx_first);

    always @(posedge clk) begin
        if (!rst_n || !run) begin
            tstate <= TIdle; tcnt <= 8'd0; second_half <= 1'b0; tshift <= 8'd0;
            thead <= 8'd0; tbit <= 5'd0; tpre <= 3'd0; tones <= 3'd0; tend <= 3'd0;
            tlast <= 1'b0; has_head <= 1'b0; has_pay <= 1'b0; crc_sel <= 2'd0;
            tcrc_a <= 32'd0; tcrc_b <= 16'd0; level <= 1'b0; tx_under <= 1'b0; tx_first <= 1'b0;
            cur_bit <= 1'b0; line_out <= 2'b00; line_drive <= 1'b0; tx_cut <= 1'b0; armed <= 1'b0;
        end else if (ena) begin
            tx_cut <= tx_busy && (tx_cut || host_flush);
            if (!tx_busy) begin
                line_drive <= 1'b0;
                if (op_send) begin
                    // The first bit appears after one lead-in cell at idle level.
                    tstate <= (pre_count != 3'd0) ? TPre : TSync;
                    tshift <= (pre_count != 3'd0) ? preamble : sync;
                    tpre <= pre_count;
                    thead <= op_word[7:0]; has_head <= op_header; has_pay <= op_payload;
                    crc_sel <= op_crc; tcrc_a <= init_a; tcrc_b <= init_b;
                    tbit <= 5'd0; tones <= 3'd0; tend <= 3'd0; tlast <= 1'b0;
                    tx_under <= 1'b0; level <= idle_level; tx_first <= 1'b1;
                    tcnt <= half - 8'd2; second_half <= 1'b1;
                    if (can) begin
                        // One start bit after five filler bits. The line idles high.
                        tstate <= TArm; armed <= 1'b0; tbit <= 5'd5; tpre <= 3'd0; cur_bit <= 1'b1;
                    end
                end
            end else if (can && (tstate == TArm) && !can_go) begin
                if (tx_cut || (!armed && tx_none)) begin
                    tstate <= TIdle; tx_under <= 1'b1;
                end else if (!armed) begin
                    armed <= 1'b1; tshift <= {1'b0, tx_front[1:0], 5'd0}; tlast <= tx_front[8];
                end
            end else if (bus_lost) begin
                // Another node won, or the line does not follow: let go at once.
                tstate <= TIdle; line_drive <= 1'b0; tx_under <= 1'b1;
            end else begin
                tcnt <= half_end ? 8'd0 : tcnt + 8'd1;
                if (half_end) second_half <= !second_half;
                if (half_end && !second_half && manchester && line_drive && (tstate != TEnd || tend == 3'd0)) begin
                    line_out <= {!cur_bit, cur_bit};   // mid-cell transition
                end
                if (emit) begin
                    line_drive <= 1'b1;
                    cur_bit <= next_bit;
                    tones <= next_bit ? tones + 3'd1 : 3'd0;
                    if (can) tones <= (next_bit == cur_bit) ? tones + 3'd1 : 3'd1;
                    else if (!stuff) tones <= 3'd0;
                    if (can) line_out <= {!next_bit, next_bit};
                    else if (manchester) line_out <= {next_bit, !next_bit};
                    else begin
                        level <= level ^ !next_bit;
                        line_out <= {!(level ^ !next_bit), level ^ !next_bit};
                    end
                end
                if (advance) begin
                    tshift <= tx_skip ? {tshift[2:0], 5'd0} : can ? {tshift[6:0], 1'b0} : {1'b0, tshift[7:1]};
                    tbit <= (byte_done || (tstate == TCrc && crc_done)) ? 5'd0 : tx_skip ? 5'd7 : tbit + 5'd1;
                    if (tstate == TArm) tstate <= TPay;
                    if (tstate == TCrc) begin
                        tcrc_a <= {1'b0, tcrc_a[31:1]};
                        tcrc_b <= {1'b0, tcrc_b[15:1]};
                        if (crc_done) tstate <= TEnd;
                    end else if (tx_covered) begin
                        tcrc_a <= step_a(tcrc_a, data_bit, poly_a);
                        tcrc_b <= step_b(tcrc_b, data_bit, poly_b);
                    end
                    if (byte_done) begin
                        if ((tstate == THead) || (tstate == TPay)) tx_first <= 1'b0;
                        if (tstate == TPre) begin
                            tpre <= tpre - 3'd1;
                            if (tpre == 3'd1) begin tstate <= TSync; tshift <= sync; end
                            else tshift <= preamble;
                        end else if ((tstate == TSync) && has_head) begin
                            tstate <= THead; tshift <= thead;
                        end else if (want_pay) begin
                            tstate <= tx_stop ? TEnd : TPay;
                            tx_under <= tx_stop;
                            tshift <= tx_front[7:0]; tlast <= tx_front[8];
                            if (can && (tpre != 3'd3)) tpre <= tpre + 3'd1;
                        end else if (body_done)
                            tstate <= (crc_sel == 2'd0) ? TEnd : TCrc;
                    end
                end
                if (bit_edge && (tstate == TEnd)) begin
                    if (stuff_now) begin          // a final stuffed bit precedes the end
                        tones <= 3'd0; level <= !level; line_out <= {level, !level};
                        if (can) begin cur_bit <= !cur_bit; line_out <= {cur_bit, !cur_bit}; end
                        else if (manchester) begin cur_bit <= 1'b0; line_out <= 2'b01; end
                    end else if (can) begin       // the rest of the frame is the idle level
                        tstate <= TIdle; line_drive <= 1'b0;
                    end else begin
                        tend <= tend + 3'd1;
                        if (manchester) begin
                            line_out <= 2'b01;    // start-of-idle: three cells high
                            if (tend == 3'd3) begin tstate <= TIdle; line_drive <= 1'b0; end
                        end else begin
                            // two cells both low, one cell idle, release
                            line_out <= (tend < 3'd2) ? 2'b00 : {!idle_level, idle_level};
                            if (tend == 3'd3) begin tstate <= TIdle; line_drive <= 1'b0; end
                        end
                    end
                end
            end
        end
    end

    // ---------------------------------------------------------- receiver
    wire [1:0] line_in = split_pins ? line_split : line_same;
    wire muted = (tx_busy && !split_pins) || rx_off;
    reg prev, last_level;
    reg [11:0] rcnt;
    reg [7:0] rshift;
    reg [2:0] rbit;
    reg [2:0] rones;
    reg in_frame, rx_done, rx_err, hold_valid;
    reg [7:0] hold;
    reg [1:0] head_n;
    reg rx_first;
    reg [31:0] rcrc_a;
    reg [15:0] rcrc_b;
    wire edge_seen = line_in[0] != prev;
    wire half_in = split_pins ? line_half[1] : line_half[0];
    // The level had already changed half a clock ago, so the edge is that much older.
    wire [11:0] older = (half_in != prev) ? 12'd32 : 12'd0;
    wire [11:0] edge_at = (rcnt[11:5] == 7'd0) ? 12'd0 : rcnt - older;
    wire [11:0] full = {3'b000, half, 1'b0};
    // Manchester runs in 1/64 clocks, for half cells up to 20 clocks. A mid-cell
    // edge counts once 3/4 of a cell has passed. Each edge corrects part of the
    // phase error, an eighth while hunting and a 32nd inside a frame, rounded, so
    // jitter on single edges averages out. Edges are timed to half a clock. Quiet
    // reloads the phase. The count is offset by three clocks because an early edge puts the estimate in the future.
    localparam [11:0] Bias = 12'd192;
    wire [11:0] half_q = {half[5:0], 6'b000000};
    wire [11:0] cell_q = {half_q[10:0], 1'b0};
    wire [11:0] three_quarter = half_q + {1'b0, half_q[11:1]} + Bias;
    wire m_quiet = rcnt >= cell_q + half_q + Bias;
    wire m_bit = manchester && edge_seen && (edge_at >= three_quarter);
    wire signed [12:0] late = $signed({1'b0, edge_at}) - $signed({1'b0, cell_q + Bias});
    wire signed [12:0] keep = late - (in_frame ? ((late + 13'sd16) >>> 5) : ((late + 13'sd4) >>> 3));
    // A very early edge at a long half cell must not wrap below zero.
    wire signed [13:0] m_sum = $signed({2'b00, Bias + 12'd64 + older}) + {keep[12], keep};
    wire [11:0] m_next = m_sum[13] ? 12'd0 : m_sum[11:0];
    wire n_sample = !manchester && !can && !edge_seen && (rcnt == {4'b0000, half} - 12'd1);
    // CAN: a bit is sampled at three quarters. A falling edge pulls the bit clock
    // into step, by at most a quarter bit when it comes late. It counts only if the
    // last sample was high, and once between two samples, so ringing does no harm.
    // A sender does not follow its own late edges. Quiet counts bits in a row that
    // are high (CAN, up to eleven) or bring no change (NRZI, up to fifteen).
    reg [3:0] quiet;
    reg synced;
    wire [11:0] quarter = {5'd0, half[7:1]};
    wire [11:0] spot = {4'd0, half} + quarter;
    wire fall = can && prev && !line_in[0];
    wire own_edge = line_drive && !cur_bit;
    wire bus_free = quiet >= 4'd10;
    wire hard_sync = fall && !synced && !in_frame && bus_free && !own_edge;
    wire c_sample = can && (rcnt == spot) && !hard_sync;
    wire may_sync = fall && last_level && !synced;
    wire early = may_sync && (rcnt > spot);
    wire late_edge = may_sync && (rcnt < spot) && !own_edge;
    wire wrap = rcnt == full - 12'd1;
    assign bus_tick = can && (hard_sync || early || wrap);
    assign bus_start = hard_sync || (quiet == 4'd11);
    assign bus_lost = c_sample && line_drive && (line_in[0] != cur_bit);
    wire [2:0] run_next = (line_in[0] == last_level) ? rones + 3'd1 : 3'd1;
    // Frame position: header bytes, data bytes, fifteen CRC bits, a last stuffed bit
    localparam [1:0] CHead = 2'd0, CData = 2'd1, CCrc = 2'd2, CTail = 2'd3;
    reg [1:0] c_part;
    reg [3:0] c_left;
    reg c_long;
    reg [1:0] c_end;
    // A low bit that reads high, or a wrong bit after the header, is an error and
    // not lost arbitration. It ends the frame, so the program hears of it at once.
    wire bit_bad = bus_lost && (!cur_bit || (in_frame && (c_part != CHead)));
    // After the program has dealt with a frame, a low bit before ten quiet ones is a
    // disturbed gap. The next start bit would not count, so the program must hear of it.
    reg guard;
    wire gap_bad = c_sample && !rx_off && guard && !line_in[0] && (quiet != 4'd0);
    wire both_low = line_in == 2'b00;
    wire n_bit = n_sample && !both_low;
    wire raw = (manchester || can) ? line_in[0] : (line_in[0] == last_level);
    wire raw_strobe = (can ? c_sample : (m_bit || n_bit)) && !muted;
    wire drop_bit = can ? in_frame && (rones == 3'd5) : stuff && in_frame && (rones == 3'd6);
    wire stuff_bad = drop_bit && raw_strobe && (can ? (raw == last_level) : raw);
    wire bit_strobe = raw_strobe && !drop_bit;
    wire [7:0] rnext = can ? {rshift[6:0], raw} : {raw, rshift[7:1]};
    wire sync_hit = bit_strobe && !in_frame && (can ? (bus_free && !raw) : (rnext == sync));
    wire c_bit = can && in_frame && bit_strobe;
    wire c_ide = c_bit && (c_part == CHead) && !c_long && (c_left == 4'd1) && (rbit == 3'd2) && raw;
    wire c_last = c_bit && (c_part == CCrc) && (c_left == 4'd1);
    // Bit stuffing allows six bits without a change. After sixteen the frame was cut
    // off without an end, and rx_err is already set. The next one must not be lost.
    wire gone = stuff && raw && (quiet == 4'd15);
    wire ended = in_frame && !muted &&
                 (can ? c_end[1] : manchester ? (m_quiet && !m_bit) : (n_sample && (both_low || gone)));
    wire byte_in = bit_strobe && in_frame && (rbit == 3'd7) && !(can && c_part[1]);
    wire rx_covered = !(crc_skip && rx_first);

    // The CRC result is held from the last whole byte, so extra bits before the
    // end of a packet do not disturb it. Hubs and repeaters may add such bits.
    reg byte_was, good_a_held, good_b_held;
    wire odd_bits = !manchester && !can && (rbit != 3'd0) && !((rbit == 3'd1) && rshift[7]);

    // {bad, last, byte}. The last place is kept for the end of a frame, so
    // an overflow never joins two frames. After a loss only the end is stored,
    // and CRC A reads bad. CRC B stays, so short tokens work with a full queue.
    // In stream mode a frame that found no place at all leaves a mark for the host:
    // the bad bit on a byte of the next frame that is not its last one.
    reg [9:0] rx_mem [0:(1<<AW)-1];
    reg rx_lost, rx_missed;
    reg rx_part;                     // the first part of the arriving frame is stored
    wire [AW:0] rx_used = rx_wr - rx_rd;
    wire rx_offer = hold_valid && (byte_in || ended);
    wire rx_full = ended ? (rx_used == Depth) : (rx_lost || (rx_used >= Depth - One));
    wire rx_put = rx_offer && !rx_full;
    wire rx_bad = rx_err || rx_lost || odd_bits || (rx_stream && !good_a_held);
    // A byte from the program is visible at once, with everything before it. So it has to
    // wait while the first part of a frame is stored, and while a frame waits for the
    // program's keep or drop. It never takes the place kept for the end of an arriving frame.
    assign give_ok = !rx_offer && (rx_wr == rx_ok) &&
                     (in_frame ? !rx_part && (rx_used < Depth - One) : (rx_used != Depth));
    wire put_give = give && give_ok;
    // Zero when empty, so storage that was never written cannot reach a pin.
    assign rx_front = !rx_any ? 10'd0 : rx_mem[rx_rd[AW-1:0]];
    assign rx_count = rx_ok - rx_rd;

    always @(posedge clk) begin
        if ((rx_put || put_give) && ena)
            rx_mem[rx_wr[AW-1:0]] <= put_give ? {1'b0, give_last, give_byte} :
                                                    {ended ? rx_bad : rx_missed, ended, hold};
        if (!rst_n || !run) begin
            prev <= 1'b0; last_level <= 1'b0; rcnt <= 12'd0; rshift <= 8'hff;
            rbit <= 3'd0; rones <= 3'd7; in_frame <= 1'b0; rx_done <= 1'b0;
            rx_err <= 1'b0; hold_valid <= 1'b0; hold <= 8'd0; head_n <= 2'd0;
            rx_first <= 1'b0; rcrc_a <= 32'd0; rcrc_b <= 16'd0; head <= 24'd0;
            rx_wr <= {(AW+1){1'b0}}; rx_ok <= {(AW+1){1'b0}}; rx_rd <= {(AW+1){1'b0}}; rx_lost <= 1'b0; rx_missed <= 1'b0; rx_part <= 1'b0;
            rx_end <= {(AW+1){1'b0}}; guard <= 1'b0;
            byte_was <= 1'b0; good_a_held <= 1'b0; good_b_held <= 1'b0;
            synced <= 1'b0; quiet <= 4'd0; c_part <= CHead; c_left <= 4'd0; c_long <= 1'b0; c_end <= 2'd0;
        end else if (ena) begin
            prev <= line_in[0];
            if (can) begin
                if (hard_sync || early) rcnt <= 12'd1;
                else if (late_edge) rcnt <= (rcnt > quarter) ? rcnt + 12'd1 - quarter : 12'd1;
                else rcnt <= wrap ? 12'd0 : rcnt + 12'd1;
                if (c_sample) synced <= 1'b0;
                else if (hard_sync || early || late_edge) synced <= 1'b1;
                if (c_sample) begin
                    last_level <= line_in[0];
                    quiet <= !line_in[0] ? 4'd0 : (quiet == 4'd11) ? 4'd11 : quiet + 4'd1;
                end
            end else if (manchester)
                rcnt <= m_bit ? (m_quiet ? Bias + 12'd64 + older : m_next) : m_quiet ? rcnt : rcnt + 12'd64;
            else
                rcnt <= edge_seen ? 12'd1 : (rcnt == full - 12'd1) ? 12'd0 : rcnt + 12'd1;
            if (n_sample) begin
                last_level <= line_in[0];
                quiet <= !raw ? 4'd0 : (quiet == 4'd15) ? 4'd15 : quiet + 4'd1;
            end
            if (raw_strobe) begin
                if (can) rones <= run_next;
                else if (!raw) rones <= 3'd0;
                else if (rones != 3'd7) rones <= rones + 3'd1;
                if (stuff_bad) rx_err <= 1'b1;
            end
            // An edge that arrives just as the line counts as quiet is still data.
            if (muted || (manchester && m_quiet && !(m_bit && in_frame))) begin
                rshift <= 8'hff; rones <= 3'd7;
            end else if (bit_strobe) rshift <= rnext;
            if (op_rx_ack) rx_done <= 1'b0;
            if (in_frame && muted) rx_err <= 1'b1;       // our own send covers a part of it
            byte_was <= byte_in;
            if (sync_hit) begin
                good_a_held <= 1'b0; good_b_held <= 1'b0; rx_lost <= 1'b0;
            end else if (can ? c_end[0] : byte_was) begin
                good_a_held <= rcrc_a == good_a; good_b_held <= rcrc_b == good_b;
            end
            // CAN: the end is known from the length field. A broken stuffing rule ends it too.
            c_end <= {c_end[0], (c_last && (run_next != 3'd5)) || (raw_strobe && in_frame && (c_part == CTail)) ||
                                (can && stuff_bad) || (bit_bad && in_frame)};
            if (bit_bad || gap_bad) begin rx_err <= 1'b1; if (!in_frame) rx_done <= 1'b1; end
            guard <= !in_frame && !gap_bad && (guard || op_rx_ack);
            if (sync_hit) begin
                in_frame <= 1'b1; rx_done <= 1'b0; rx_err <= 1'b0; rbit <= 3'd0; head <= 24'd0;
                hold_valid <= 1'b0; head_n <= 2'd0; rx_first <= 1'b1;
                rcrc_a <= init_a; rcrc_b <= init_b;
                if (can) begin
                    // The start bit is the sixth bit of the first byte.
                    rbit <= 3'd6; rshift <= 8'd0; rones <= 3'd1;
                    c_part <= CHead; c_left <= 4'd3; c_long <= 1'b0; c_end <= 2'd0;
                end
            end else if (in_frame && bit_strobe) begin
                rbit <= rbit + 3'd1;
                if (c_ide) begin          // 29-bit identifier: three more bytes, four filler bits
                    rbit <= 3'd7; rshift <= {rnext[3:0], 4'd0}; c_long <= 1'b1; c_left <= 4'd4;
                end else if (can && (c_part == CCrc)) begin
                    c_left <= c_left - 4'd1;
                    if (c_last) c_part <= CTail;
                end else if (can && byte_in) begin
                    c_left <= c_left - 4'd1;
                    if (c_left == 4'd1) begin
                        c_part <= CCrc; c_left <= 4'd15;
                        if ((c_part == CHead) && !rnext[6] && (rnext[3:0] != 4'd0)) begin
                            c_part <= CData; c_left <= rnext[3] ? 4'd8 : rnext[3:0];
                        end
                    end
                end
                if (rx_covered) begin
                    rcrc_a <= step_a(rcrc_a, raw, poly_a);
                    rcrc_b <= step_b(rcrc_b, raw, poly_b);
                end
                if (byte_in) begin
                    rx_first <= 1'b0; hold <= rnext; hold_valid <= 1'b1;
                    if (head_n != 2'd3) begin
                        head_n <= head_n + 2'd1;
                        case (head_n)
                            2'd0: head[7:0] <= rnext;
                            2'd1: head[15:8] <= rnext;
                            default: head[23:16] <= rnext;
                        endcase
                    end
                end
            end
            if (ended) begin
                in_frame <= 1'b0; rx_done <= 1'b1; hold_valid <= 1'b0; rshift <= 8'hff;
                if (odd_bits) rx_err <= 1'b1;
            end
            if (ended && rx_offer && rx_full && rx_stream) rx_missed <= 1'b1;
            else if (rx_put && !ended) rx_missed <= 1'b0;
            // What is left of a frame after a drop is not a frame.
            if ((rx_offer && rx_full) || (op_rx_drop && !rx_stream && in_frame && !ended && hold_valid))
                rx_lost <= 1'b1;
            if (op_rx_drop && !rx_stream) begin rx_wr <= rx_ok; rx_end <= rx_ok; end
            else if (rx_put || put_give) begin
                rx_wr <= rx_wr + One;
                if (rx_stream || put_give || ended) rx_end <= rx_wr + One;
                if (rx_stream || put_give) rx_ok <= rx_wr + One;
            end
            if (ended || (op_rx_drop && !rx_stream)) rx_part <= 1'b0;
            else if (rx_put) rx_part <= 1'b1;
            // Only whole frames are kept. One that is still arriving stays as it is.
            if (op_rx_commit && !rx_stream) rx_ok <= rx_end;
            if ((host_pop || take_rx) && rx_any) rx_rd <= rx_rd + One;
        end
    end

    assign events = {flags, host_flag2, tx_under, host_flag, !rx_any,
                     (tx_wait >= 8), (tx_frames != tx_sent), tx_busy, rx_err,
                     good_b_held, good_a_held && !rx_lost, in_frame, rx_done};
    // 16 seven quiet bits in a row (CAN, NRZI), 17 the line is being driven, 18 bytes wait to
    // be sent, 19 the last byte taken by the program ended a frame, 20 receive queue half full
    assign more_events = {rx_used >= (Depth >> 1), took_last, !tx_none, line_drive, quiet >= 4'd7};
endmodule

`default_nettype wire
