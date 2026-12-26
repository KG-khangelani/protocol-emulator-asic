"""Induction proofs of the two-channel candidate with SymbiYosys. Inputs are free unless a task says otherwise.

v1      every v1 word except BRANCH_AT gives the same next state and outputs as the production engine
engine  every 0x23 word gives the same next state and outputs as the 0x23 engine
new     MOVE, WAIT_EVENT on all 32 events and BRANCH_AT against a small reference written from the contract
store   the same SRAM traffic and state as the A1 store, which has its own vendor-model proof
data    TX0 and TX1 change only by the loader, a live host write or a take, and the loader wins; the one
        clash left out is a take in the clock of a loader write, which `channel` shows cannot happen
serial  with CAN off and no moves, the frame unit equals the 0x23 frame unit, for any fixed configuration
queues  bounds, end marks, contents and pin ownership of the frame unit under any program and host
can     CAN rules of the frame unit: bits on the line, letting go, silence on a busy bus
channel what a move, a flag and a read do in a whole channel
merge   package pins: channel A wins, channel B is turned by four
alone_a nothing channel B does reaches channel A, once moves and shared events are not used
alone_b the same for channel B

The queue depth is one parameter. It is 8 places in `queues` (--queue-bits changes it), 16 in `serial` and
`channel`, and 4 in `can` and the three chip tasks. The chip has 64. `queues` and `can` assume that one word
asks for one thing at a time, which `new` shows of the engine.
"""
import argparse
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from experiments.frame_unit import prove as first
from experiments.frame_unit import rtl as old_rtl
from experiments.frame_unit.prove import STATE, expose, miter, ports
from experiments.two_channel import rtl

ROOT, edit = rtl.ROOT, rtl.edit
START = """
    reg started = 1'b0;
    always @(posedge clk) started <= 1'b1;
    always @* if (!started) assume (!rst_n);
"""


def plain(text, aw):
    """The same module with its queue depth written in, so that every width is a number."""
    text = re.sub(r" #\(\s*parameter integer AW = 6\) \([^\n]*", " (", text)
    text = text.replace(", parameter integer AW = 6", "").replace("#(.AW(AW)) ", "")
    return re.sub(r"\bAW\b", str(aw), text)


def add(text, body): return edit(text, "endmodule", body + "\nendmodule")
def source(name): return rtl.sources()[name]


# ------------------------------------------------------------------ engine
def against(old, pin, extra, only_new):
    bus = "{" + ", ".join(STATE) + "}"
    out = []
    for text, name, p in ((old, "old_part", pin), (source("m1_engine.v"), "new_part", "wait_pin")):
        out.append(expose(text, "m1_engine", name, "output wire [134:0] all_state",
                          f"    assign all_state = {{{bus}, {p}}};"))
    # Exact-time waiting is a pair of mode bits that no older word can set.
    extra = f"    always @* assume ({extra});\n    always @* if (started) assert (!(&a_all_state[7:6]));"
    return {"old.v": out[0], "new.v": out[1],
            "top.sv": miter(ports(out[0], "old_part"), ports(out[1], "new_part"), "top", extra=extra, only_new=only_new)}


def v1():
    return against((ROOT / "src/m1_engine.v").read_text(), "{3'b000, wait_pin}",
                   "!((instruction[31:29] == 3'b100) && (instruction[28:27] != 2'b00)) && "
                   "!((instruction[31:30] == 2'b11) && (instruction[25:24] == 2'b11))",
                   ("frame_op", "frame_word", "move_op"))


def engine():
    return against(old_rtl.engine(), "{wait_pin[4], 1'b0, wait_pin[3:0]}",
                   "!((instruction[31:27] == 5'b10001) && instruction[21]) && "
                   "!((instruction[31:30] == 2'b11) && (instruction[25:24] == 2'b11))", ("move_op",))


def new():
    """The reference keeps its own countdown and its own copy of the word, and decides pc and state."""
    return {"engine.v": add(source("m1_engine.v"), START + """
    wire go = rst_n && ena && instruction_valid && (state == Run);
    wire [31:0] w = instruction;
    wire is_move = go && (w[31:27] == 5'b10001) && (w[21:20] == 2'b10);
    wire is_event = go && (w[31:27] == 5'b10001) && (w[21] == w[20]);
    wire is_at = go && (w[31:30] == 2'b11) && (w[25:24] == 2'b11);
    wire [1:0] parts = {1'b0, w[26]} + {1'b0, w[25]} + {1'b0, w[24]};
    // Where a word goes when nothing is special, with the v1 loop rule
    wire at_end = loop_active && (pc + 8'd1 == loop_end);
    wire [7:0] following = !at_end ? pc + 8'd1 : (loop_remaining > 8'd1) ? loop_start : loop_end;
    // The reference: 0 idle, 1 waits for an event, 2 counts to an exact time
    reg [1:0] doing = 2'd0;
    reg [9:0] at_left = 10'd0;
    reg [12:0] event_left = 13'd0;
    reg [4:0] number = 5'd0;
    reg want = 1'b0;
    reg [7:0] yes = 8'd0, no = 8'd0;
    reg [15:0] pins = 16'd0;
    reg check = 1'b0, cleared = 1'b0;
    reg [7:0] pc_is = 8'd0;
    reg [1:0] state_is = 2'd0;
    wire level = (doing == 2'd1) ? events[number] : sampled_inputs[number[2:0]];
    always @(posedge clk) begin
        check <= 1'b0; cleared <= 1'b0; pins <= {gpio_value, gpio_oe};
        if (!rst_n) doing <= 2'd0;
        else if (is_move) begin
            check <= 1'b1; cleared <= (parts <= 2'd1) && !move_ok;
            state_is <= (parts > 2'd1) ? Faulted : Run;
            pc_is <= (parts > 2'd1) ? pc : move_ok ? following : w[19:12];
        end else if (is_event) begin
            check <= 1'b1; pc_is <= pc; state_is <= Run;
            if (events[{w[21], w[26:23]}] == w[22]) pc_is <= following;
            else if (w[11:0] == 12'd0) begin pc_is <= w[19:12]; cleared <= 1'b1; end
            else begin
                state_is <= Waiting; doing <= 2'd1; event_left <= {1'b0, w[11:0]};
                number <= {w[21], w[26:23]}; want <= w[22]; no <= w[19:12];
            end
        end else if (is_at) begin
            check <= 1'b1; pc_is <= pc; state_is <= Waiting; doing <= 2'd2;
            at_left <= {1'b0, w[7:0], 1'b0} + 10'd1;      // 2(d+1) clocks, and this was the first
            number <= {2'b00, w[29:27]}; want <= w[26]; yes <= w[15:8]; no <= w[23:16];
        end else if (doing != 2'd0) begin
            check <= 1'b1;
            if (ena) begin
                event_left <= event_left - 13'd1; at_left <= at_left - 10'd1;
                if ((doing == 2'd1) && (level == want)) begin
                    doing <= 2'd0; state_is <= Run; pc_is <= following;
                end else if ((doing == 2'd1) && (event_left == 13'd1)) begin
                    doing <= 2'd0; state_is <= Run; pc_is <= no; cleared <= 1'b1;
                end else if ((doing == 2'd2) && (at_left == 10'd1)) begin
                    doing <= 2'd0; state_is <= Run; pc_is <= (level == want) ? yes : no; cleared <= 1'b1;
                end
            end
        end
    end
    always @* begin
        assert (move_op == (is_move && (parts <= 2'd1)));
        assert (frame_op == (go && (w[31:27] == 5'b10011)));
        if (move_op || frame_op) assert (frame_word == w[26:0]);
        if (started && (state == Run)) assert ((shift_period == 16'd0) && (wait_left == 16'd0));
        if (is_move || is_event || is_at || (doing != 2'd0)) assert (!shift_result_write || (doing == 2'd1));
        if (check) begin
            assert ((pc == pc_is) && (state == state_is) && ({gpio_value, gpio_oe} == pins));
            if (cleared) assert (!loop_active && !shift_active && !phase_active && (wait_left == 16'd0));
        end
        // What ties the engine's own registers to the reference while it waits
        assert (doing != 2'd3);
        if (doing != 2'd0) begin
            assert (check && (state == Waiting) && wait_is_input && (shift_period == 16'd0) && (wait_level == want));
            assert (wait_timeout_jump && (wait_failure_pc == no) && (wait_pin == {doing == 2'd1, number}));
            if (doing == 2'd1) assert (!wait_timeout_skip && (wait_left == {3'd0, event_left}) && (event_left != 13'd0));
            if (doing == 2'd2) assert (wait_timeout_skip && !loop_active && !shift_active && !phase_active &&
                                       (loop_start == yes) && (wait_left == {6'd0, at_left}) && (at_left != 10'd0));
        end
    end
""")}


# -------------------------------------------------------------- data registers
def data():
    old = edit((ROOT / "src/m1_data_store.v").read_text(), "module m1_data_store", "module old_part")
    text = edit(source("m1_data_store.v"), "module m1_data_store", "module new_part")
    extra = """
    reg [7:0] tx0 = 8'd0, tx1 = 8'd0;
    wire loader = ena && register_select && register_write;
    // A stopped channel takes nothing: the channel task proves this.
    always @* assume (!(take && register_select));
    always @(posedge clk)
        if (!rst_n) begin tx0 <= 8'd0; tx1 <= 8'd0; end
        else begin
            if (loader && (register_address == 5'd1)) tx0 <= data_in;
            else if (ena && take && !take_alt) tx0 <= take_byte;
            if (loader && (register_address == 5'd4)) tx1 <= data_in;
            else if (ena && live_alt) tx1 <= live_byte;
            else if (ena && take && take_alt) tx1 <= take_byte;
        end
    always @* if (started) begin
        assert (b_tx_payload == tx0); assert (b_tx_payload_alt == tx1);
        assert (b_data_out == ((register_address == 5'd1) ? tx0 : (register_address == 5'd4) ? tx1 : a_data_out));
    end"""
    return {"old.v": old, "new.v": text,
            "top.sv": miter(ports(old, "old_part"), ports(text, "new_part"), "top", extra=extra,
                            free=("tx_payload", "tx_payload_alt", "data_out"))}


# ---------------------------------------------------------------- frame unit
OLD_CHAIN = """    always @(posedge clk)
        if (!rst_n) cfg <= 144'd0;
        else if (ena && cfg_write) cfg <= {cfg[135:0], cfg_data};
"""
NEW_CHAIN = """    always @(posedge clk)
        if (!rst_n) chain <= 152'd0;
        else if (ena && cfg_write) chain <= {chain[143:0], cfg_data};
"""
UNIT_STATE = """flags host_flag host_flag2 tstate tx_wr tx_rd tx_base tx_frames tx_sent tcnt second_half tshift thead tbit
tpre tones tend tlast has_head has_pay crc_sel tcrc_a tcrc_b level cur_bit tx_under tx_cut prev last_level rcnt rshift
rbit rones in_frame rx_done rx_err hold_valid hold head_n rx_first rcrc_a rcrc_b byte_was good_a_held good_b_held
rx_lost rx_wr rx_ok rx_rd""".split()


def frame_unit(aw): return plain(source("frame_unit.v"), aw)


def fixed(text, chain, *new):
    """The configuration is a fixed free value, for it changes only while the program is stopped."""
    return edit(edit(text, chain, ""), *new)


def serial():
    old = (ROOT / "experiments/frame_unit/frame_unit.v").read_text()
    old = fixed(old, OLD_CHAIN, "    reg [143:0] cfg;\n", "    wire [143:0] cfg = setting;\n")
    text = fixed(frame_unit(4), NEW_CHAIN, "    reg [151:0] chain;\n", "    wire [151:0] chain = {setting, 8'd0};\n")
    memories = [f"{m}[{i}]" for m in ("tx_mem", "rx_mem") for i in range(16)]
    bus = "{" + ", ".join(UNIT_STATE + memories) + "}"
    text = add(text, START + "    always @* if (started) assert (tstate != TArm);")
    out = [expose(t, "frame_unit", n, "input wire [143:0] setting, output wire [699:0] all_state",
                  f"    assign all_state = {bus};") for t, n in ((old, "old_part"), (text, "new_part"))]
    extra = """
    reg [143:0] was = 144'd0;
    always @(posedge clk) was <= setting;
    always @* if (started) assume (setting == was);
    // Both copies come out of reset with the same unknown bytes in their queues.
    reg awake = 1'b0;
    always @(posedge clk) awake <= started;
    always @* if (!awake) assume (!rst_n && (a_all_state[303:0] == b_all_state[303:0]));
    always @* assume (!take_tx && !take_rx && !give && !peer_give);"""
    return {"old.v": out[0], "new.v": out[1],
            "top.sv": miter(ports(out[0], "old_part"), ports(out[1], "new_part"), "top", extra=extra,
                            only_new=("one_wire", "more_events", "take_tx_ok", "take_rx_ok", "give_ok", "take_byte", "peer_ok"))}


def alone(aw):
    return fixed(frame_unit(aw), NEW_CHAIN, "    reg [151:0] chain;\n", "    (* anyconst *) reg [151:0] chain;\n")


STATIC = START + """
    // One word does one thing.
    always @* assume ({2'd0, op} + {2'd0, take_tx} + {2'd0, take_rx} + {2'd0, give} <= 3'd1);
    localparam integer N = 1 << AW;
"""


def queues(aw=3):
    return {"frame_unit.v": add(alone(aw), (STATIC + """
    localparam [AW:0] Zero = 0;
    wire [AW:0] tx_used = tx_wr - tx_base;
    wire [AW:0] tx_read = tx_rd - tx_base;
    // Count the end marks actually stored, from the oldest kept byte and from the next to send.
    reg [AW:0] marks, marks_sent;
    integer k;
    always @* begin
        marks = Zero; marks_sent = Zero;
        for (k = 0; k < N; k = k + 1)
            if (({1'b0, k[AW-1:0]} < tx_used) && tx_mem[tx_base[AW-1:0] + k[AW-1:0]][8]) begin
                marks = marks + 1'b1;
                if ({1'b0, k[AW-1:0]} < tx_read) marks_sent = marks_sent + 1'b1;
            end
    end
    wire live = rst_n && run && ena;
    // Bytes that enter and leave, seen from outside
    wire tx_in = live && (host_push || peer_give) && (tx_count != N) && !host_flush;
    wire tx_out = live && ((take_tx && take_tx_ok) || unit_take) && !host_flush && !op_tx_rewind;
    wire rx_in = live && ((give && give_ok) || rx_put) && !(op_rx_drop && !rx_stream);
    wire rx_out = live && ((host_pop && (rx_count != Zero)) || (take_rx && take_rx_ok));
    // One place of each queue, chosen freely, keeps what was written to it until it is given up.
    (* anyconst *) reg [AW-1:0] spot_tx, spot_rx;
    reg [8:0] kept_tx = 9'd0;
    reg [9:0] kept_rx = 10'd0;
    reg have_tx = 1'b0, have_rx = 1'b0;
    wire [AW-1:0] tx_away = spot_tx - tx_base[AW-1:0], rx_away = spot_rx - rx_rd[AW-1:0];
    reg wrote = 1'b0;                 // a byte of the arriving frame is stored
    reg mark = 1'b0;                  // reference for event 19
    always @(posedge clk) begin
        if (!rst_n || !run || host_flush && ena) have_tx <= 1'b0;
        else if (tx_in && (tx_wr[AW-1:0] == spot_tx)) begin
            have_tx <= 1'b1; kept_tx <= host_push ? {host_last, host_byte} : {peer_last, peer_byte};
        end
        if (!rst_n || !run) have_rx <= 1'b0;
        else if (rx_in && (rx_wr[AW-1:0] == spot_rx)) begin
            have_rx <= 1'b1;
            kept_rx <= (give && give_ok) ? {1'b0, give_last, give_byte} : {ended && rx_bad, ended, hold};
        end
        if (!rst_n || !run) wrote <= 1'b0;
        else if (ena) wrote <= (sync_hit || ended) ? 1'b0 : wrote || rx_put;
        if (!rst_n || !run) mark <= 1'b0;
        else if (ena && ((take_tx && take_tx_ok) || (take_rx && take_rx_ok)))
            mark <= take_tx ? tx_front[8] : rx_front[8];
    end
    always @* if (started) begin
        // Queues never overflow, and nothing is read that was not written.
        assert (tx_used <= N); assert (tx_read <= tx_used); assert (tx_count == tx_used);
        assert (rx_used <= N); assert (rx_count <= rx_used);
        assert (tx_frames == marks); assert (tx_sent == marks_sent);
        if (!tx_hold) assert (tx_read == Zero);
        if (rx_stream) assert (rx_ok == rx_wr);
        if (rx_count == Zero) assert (rx_front == 10'd0);
        if ({1'b0, tx_away} < tx_used) assert (have_tx && (tx_mem[spot_tx] == kept_tx));
        if ({1'b0, rx_away} < rx_used) assert (have_rx && (rx_mem[spot_rx] == kept_rx));
        if ((rx_count != Zero) && (rx_rd[AW-1:0] == spot_rx)) assert (rx_front == kept_rx);
        if (take_tx && take_tx_ok && (tx_rd[AW-1:0] == spot_tx)) assert (take_byte == kept_tx[7:0]);
        if (take_rx && take_rx_ok) assert (take_byte == rx_front[7:0]);
        // Who may touch a queue, and when
        if (take_tx_ok) assert ((tx_read < tx_used) && !events[5]);
        if (take_rx_ok) assert ((rx_count != Zero) && !host_pop);
        assert (peer_ok == (run && (tx_count != N) && !host_push));
        if (give && give_ok) assert (!rx_put && (rx_used < N));
        if (!in_frame && !rx_put && (rx_used < N)) assert (give_ok || rx_offer);
        assert (more_events[2] == (tx_read != tx_used));
        assert (more_events[3] == mark);
        assert (more_events[4] == (rx_used >= N / 2));
        assert (events[8] == (rx_count == Zero));
        // A frame with stored bytes always has room for its end mark, and then gets it.
        if (in_frame && wrote) assert (rx_used < N);
        if (live && ended && wrote) assert (rx_put && hold_valid);
        if (wrote || rx_put) assert (in_frame && hold_valid);
        if (rx_off) assert (!in_frame && !rx_put);
        // The unit owns the pins only while sending.
        if (line_drive) assert (tx_busy && (tstate != TArm));
        if (tstate == TArm) assert (can && (tones == 3'd0));
        assert (tones <= (can ? 3'd5 : stuff ? 3'd6 : 3'd0));
    end
    // Each pointer moves by what entered and left, and by nothing else.
    reg kept = 1'b0, was_live = 1'b0, was_run = 1'b0, was_ena = 1'b0, was_busy = 1'b0, went_in = 1'b0, went_out = 1'b0,
        got_in = 1'b0, got_out = 1'b0, flushed = 1'b0, again = 1'b0, dropped = 1'b0, shown = 1'b0, all_out = 1'b0;
    reg [AW:0] wr_was = Zero, rd_was = Zero, base_was = Zero, rxw_was = Zero, rxr_was = Zero, rxk_was = Zero;
    always @(posedge clk) begin
        was_live <= live; was_run <= rst_n && run; was_ena <= ena; was_busy <= tx_busy;
        went_in <= tx_in; went_out <= tx_out; got_in <= rx_in; got_out <= rx_out;
        flushed <= ena && host_flush; again <= op_tx_rewind; dropped <= op_rx_drop && !rx_stream;
        shown <= rx_stream || (give && give_ok); kept <= op_rx_commit; all_out <= op_tx_commit;
        wr_was <= tx_wr; rd_was <= tx_rd; base_was <= tx_base; rxw_was <= rx_wr; rxr_was <= rx_rd; rxk_was <= rx_ok;
    end
    always @* if (started) begin
        if (!was_run) assert (!line_drive && !tx_busy && (rx_count == Zero) && (tx_count == Zero));
        if (line_drive && was_ena) assert (was_busy);
        if (was_live && flushed) assert (tx_count == Zero);
        if (was_live && !flushed) begin
            assert (tx_wr == wr_was + went_in);
            assert (tx_rd == (again ? base_was : rd_was + went_out));
            if (tx_hold) assert (tx_base == (all_out ? rd_was : base_was));
        end
        if (was_live) begin
            assert (rx_rd == rxr_was + got_out);
            assert (rx_wr == (dropped ? rxk_was : rxw_was + got_in));
            // Received bytes become visible only by a keep, a give, or in stream mode.
            assert (rx_ok == (dropped ? rxk_was : shown ? rx_wr : kept ? rxw_was : rxk_was));
        end
    end
""").replace("AW", str(aw)))}


def can():
    return {"frame_unit.v": add(alone(2), STATIC.replace("AW", "2") + """
    always @* assume (can && split_pins && !manchester && (half >= 8'd3));
    // A reference that sees only the line. A bit cell starts with bus_tick.
    reg [2:0] equal = 3'd0;           // equal bits in a row on the line, this one included
    reg looked = 1'b0;                // this bit was compared with the bus
    reg [3:0] ones = 4'd0;            // one-level samples in a row
    reg was = 1'b0, out_was = 1'b0, lost = 1'b0, drove = 1'b0, tick = 1'b0, spot_was = 1'b0;
    wire mismatch = c_sample && line_drive && (line_split[0] != line_out[0]);
    always @(posedge clk) begin
        was <= rst_n && run && ena; drove <= line_drive; out_was <= line_out[0]; lost <= mismatch; tick <= bus_tick;
        if (!rst_n || !run) begin ones <= 4'd0; looked <= 1'b0; end
        else if (ena) begin
            if (c_sample) ones <= !line_split[0] ? 4'd0 : (ones == 4'd11) ? 4'd11 : ones + 4'd1;
            if (bus_tick) looked <= 1'b0; else if (c_sample) looked <= 1'b1;
        end
    end
    reg [2:0] run_was = 3'd0; reg cell_was = 1'b0;
    always @(posedge clk) begin
        run_was <= equal; cell_was <= bit_edge;
    end
    always @* begin
        equal = run_was;
        if (cell_was && was) equal = (drove && (line_out[0] == out_was)) ? run_was + 3'd1 : 3'd1;
    end
    always @* if (started && run && rst_n) begin
        if (line_drive) begin
            assert (one_wire && (line_out[0] == cur_bit) && (line_out[1] != line_out[0]));
            assert ((tstate == TPay) || (tstate == TCrc) || (tstate == TEnd));
            // At most five equal bits in a row
            assert ((equal >= 3'd1) && (equal <= 3'd5));
            if (tstate != TEnd || (tones != 3'd0)) assert (tones == equal);
            if (cur_bit) assert (ones == {1'b0, equal} - {3'd0, !looked});
            else if (looked) assert (ones == 4'd0);
            // Every sent bit is compared with the bus before the next one starts.
            if (bit_edge && ena) assert (looked);
            assert (looked == (rcnt > spot));
        end
        assert (rcnt < full); assert (quiet == ones);
        // Out of step with the bus is only possible while silent.
        if (was && lost) assert (!line_drive && !tx_busy && events[10]);
        // The unit takes the line only at the start of a bit, after ten quiet ones.
        if (was && line_drive && !drove) assert ((ones >= 4'd10) && tick && !line_out[0]);
        // The level changes only at the start of a bit.
        if (was && line_drive && drove && (line_out[0] != out_was)) assert (tick);
        if (tstate == TArm) assert (!line_drive && (tones == 3'd0) && cur_bit && (tbit == 5'd5) && !(armed && tshift[7]));
        if (tx_busy && (tstate != TArm)) assert (line_drive);
        assert ((tstate != TPre) && (tstate != TSync) && (tstate != THead));
        if (rx_off) assert (!in_frame);
        if (in_frame && (c_end == 2'd0)) assert ((rones >= 3'd1) && (rones <= 3'd5));
        assert (more_events[0] == (ones >= 4'd7)); assert (more_events[1] == line_drive);
    end
""")}


# -------------------------------------------------------- channel and whole chip
MACRO = """module RM_IHPSG13_1P_256x32_c2_bm_bist (
    input A_CLK, input A_MEN, input A_WEN, input A_REN, input [7:0] A_ADDR,
    input [31:0] A_DIN, input A_DLY, output [31:0] A_DOUT, input [31:0] A_BM,
    input A_BIST_CLK, input A_BIST_EN, input A_BIST_MEN, input A_BIST_WEN,
    input A_BIST_REN, input [7:0] A_BIST_ADDR, input [31:0] A_BIST_DIN, input [31:0] A_BIST_BM);
    (* anyseq *) reg [31:0] any_word;      // the store may hold any program
    assign A_DOUT = any_word;
endmodule
"""


def parts(aw=4):
    s = rtl.sources()
    # The sample at the falling edge is a free input of its own.
    s["m1_input_sync.v"] = edit(edit(s["m1_input_sync.v"], "    reg [1:0] half_fall;", "    (* anyseq *) reg [1:0] half_fall;"),
                                "    always @(negedge clk) half_fall <= {async_in[2], async_in[0]};\n", "")
    return {n: plain(t, aw) for n, t in s.items()} | {"sram.v": MACRO}


def channel():
    files = parts()
    files["channel.v"] = add(files["channel.v"], START + """
    // Two values from inside the frame unit
    (* hierconn *) wire \\frame.tx_hold ;
    (* hierconn *) wire [4:0] \\frame.rx_used ;
    (* hierconn *) wire [4:0] \\frame.tx_rd ;
    (* hierconn *) wire [4:0] \\frame.tx_base ;
    wire held = \\frame.tx_hold ;
    wire [4:0] rx_used_here = \\frame.rx_used ;
    // Decoded again from the instruction word, with the meanings of the contract
    wire go = engine_rst_n && ena && instruction_valid && (state == 2'b00);
    wire [31:0] w = instruction;
    wire [1:0] n_parts = {1'b0, w[26]} + {1'b0, w[25]} + {1'b0, w[24]};
    wire is_move = go && (w[31:27] == 5'b10001) && (w[21:20] == 2'b10) && (n_parts <= 2'd1);
    wire taking = is_move && (w[26] || w[25]);
    wire giving = is_move && w[24];
    wire marking = is_move && (w[26:24] == 3'd0);
    wire tx_there = unit_events[5] ? 1'b0 : more_events[2];
    wire rx_there = (rx_count != 0) && !host_pop;
    wire took = taking && (w[9] || (w[8] ? rx_there : tx_there));
    wire gave = giving && (w[10] ? peer_ok : give_ok);
    wire [7:0] got = w[9] ? rx_result : w[8] ? rx_front[7:0] : queue_byte;
    wire [7:0] put = (w[23:22] == 2'd0) ? rx_result : (w[23:22] == 2'd1) ? w[7:0] :
                     (w[23:22] == 2'd2) ? sampled_inputs : tx_payload;
    reg [7:0] tx0 = 8'd0, tx1 = 8'd0, at = 8'd0;
    reg [3:0] f = 4'd0;
    reg h3 = 1'b0, odd = 1'b0, check = 1'b0, on = 1'b0;
    reg [7:0] target = 8'd0;
    reg jumped = 1'b0, moved = 1'b0;
    reg [4:0] rx_was = 5'd0;
    reg rx_same = 1'b0, rx_more = 1'b0, rx_less = 1'b0, tx_less = 1'b0, tx_same = 1'b0;
    reg [4:0] tx_was = 5'd0;
    reg [9:0] front_is = 10'd0;
    reg front_known = 1'b0;
    always @(posedge clk) begin
        on <= engine_rst_n; check <= is_move; jumped <= (taking && !took) || (giving && !gave);
        moved <= took || gave; target <= w[19:12];
        if (!rst_n) begin tx0 <= 8'd0; tx1 <= 8'd0; end
        else if (ena) begin
            if (load_mode && write_here && load_register && (byte_address == 5'd1)) tx0 <= load_data;
            else if (took && w[25]) tx0 <= got;
            if (load_mode && write_here && load_register && (byte_address == 5'd4)) tx1 <= load_data;
            else if (host_push && host_alt) tx1 <= host_byte;
            else if (took && w[26]) tx1 <= got;
        end
        if (!engine_rst_n) begin f <= 4'd0; h3 <= 1'b0; odd <= 1'b0; end
        else if (ena) begin
            if (marking) f <= (f & ~w[3:0]) | w[7:4];
            if (marking && w[8]) odd <= 1'b0;
            if (took) odd <= odd ^ (^got);
            if (gave) odd <= odd ^ (^put);
            if (host_command && (command == 4'd11)) h3 <= 1'b1;
            if (host_command && (command == 4'd12)) h3 <= 1'b0;
        end
        // What a move does to the queues, when nothing else happens to them
        rx_was <= rx_count; tx_was <= tx_count;
        rx_more <= gave && !w[10] && !host_pop; front_is <= {1'b0, w[11], put};
        front_known <= gave && !w[10] && (rx_used_here == 0);
        rx_less <= took && (w[9:8] == 2'b01) && no_receive;
        rx_same <= engine_rst_n && ena && no_receive && !host_pop && !(took && (w[9:8] == 2'b01)) && !(gave && !w[10]);
        tx_less <= took && (w[9:8] == 2'b00) && !queue_host && !held;
        tx_same <= engine_rst_n && ena && !queue_host && !(took && (w[9:8] == 2'b00)) && !unit_events[5] && !frame_op;
    end

    wire no_receive = !unit_events[1] && !frame_op;
    wire queue_host = (host_push && !host_alt) || from_peer || (host_command && (command == 4'd6));
    wire unit0 = line_drive, unit1 = line_drive && !one_wire;
    always @* if (started) begin
        assert (tx_payload == tx0); assert (tx_payload_alt == tx1);
        assert (flags == f); assert (host_flag3 == h3); assert (parity == odd); assert (flag_out == f[3]);
        if (check && on && !jumped && engine_rst_n) assert (state == 2'b00);
        if (check && on && jumped) assert ((pc == target) && (state == 2'b00));
        assert (peer_give == (giving && w[10]));
        if (peer_give) assert ((peer_byte == put) && (peer_last == w[11]));
        assert (held || (\\frame.tx_rd == \\frame.tx_base ));
        assert ((rx_used_here <= 16) && (rx_count <= rx_used_here));
        if (rx_more) assert (rx_count != 0);
        if (front_known) assert ((rx_count == 1) && (rx_front == front_is));
        if (rx_less) assert (rx_count == rx_was - 5'd1);
        if (rx_same) assert (rx_count == rx_was);
        if (tx_less) assert (tx_count == tx_was - 5'd1);
        if (tx_same) assert (tx_count == tx_was);
        // Pins: the unit's while it drives, else the program's. A stopped channel drives nothing.
        assert (pin_oe == {gpio_oe[7:2], gpio_oe[1] || unit1, gpio_oe[0] || unit0});
        assert (pin_out == {gpio_value[7:2], unit1 ? line_out[1] : gpio_value[1], unit0 ? line_out[0] : gpio_value[0]});
        if (!on) assert (pin_oe == 8'd0);
        if (!engine_rst_n) assert (!take && !give);
        // Reads
        if (byte_address == 5'd1) assert (register_out == tx_payload);
        if (byte_address == 5'd2) assert (register_out == rx_result);
        if (byte_address == 5'd4) assert (register_out == tx_payload_alt);
        if (byte_address == 5'd6) assert (register_out == pc);
        if (byte_address == 5'd7) assert (register_out == 8'h24);
        if (byte_address == 5'd10) assert (register_out == {rx_count, rx_front[8], rx_front[9], unit_events[10]});
        if (byte_address == 5'd11) assert (register_out == {tx_count, h3, unit_events[11], unit_events[9]});
        if (byte_address == 5'd12) assert (register_out == unit_events[7:0]);
        if (byte_address == 5'd13) assert (register_out == unit_events[15:8]);
        if (byte_address == 5'd15) assert (register_out == {3'd0, tx_count});
        if (byte_address[4]) assert (register_out == rx_front[7:0]);
        assert (summary == {state[1], tx_count <= 8, rx_count != 0});
    end
    // Events 16 to 31 by number
    always @* begin
        assert (events[15:0] == unit_events); assert (events[20:16] == more_events);
        assert ((events[21] == peer_flag) && (events[22] == peer_ok) && (events[23] == host_flag3));
        assert ((events[24] == flags[0]) && (events[25] == flags[1]) && (events[26] == flags[2]) && (events[27] == flags[3]));
        assert ((events[28] == parity) && (events[31:29] == 3'd0));
    end
""")
    return files


CHIP = "tt_um_khangelani_protocol_emulator"
MODULES = {"a.": "channel.v", "a.store.": "m1_program_store.v", "a.engine.": "m1_engine.v",
           "a.data_store.": "m1_data_store.v", "a.input_sync.": "m1_input_sync.v", "a.frame.": "frame_unit.v"}
LOADER_ONLY = "program_ready initialized_count load_error program_bank program_length word_zero".split()


def registers(text):
    """Name and width of every clocked register. Queue memories are listed by their joined copy."""
    text = re.sub(r"//.*", "", text)
    found = []
    for width, names in re.findall(r"\breg\s*(\[[^\]]+\])?\s*([\w ,]+?)\s*(?=;|,\s*(?:input|output)|\n\))", text):
        found += [(n.strip(), width) for n in names.split(",")]
    clocked = set(re.findall(r"(\w+)\s*(?:\[[^\]]*\])?\s*<=", text))
    return [(n, w) for n, w in found if n in clocked and "mem" not in n and "any" not in n]


def joined(text, aw=2):
    """Show each queue memory as one wire, so that two chips can be compared."""
    cells = lambda m: ", ".join(f"{m}[{i}]" for i in range(1 << aw))
    return add(text, f"    wire [{9 * 2 ** aw - 1}:0] tx_all = {{{cells('tx_mem')}}};\n"
                     f"    wire [{10 * 2 ** aw - 1}:0] rx_all = {{{cells('rx_mem')}}};")


def pair(me, other, x, y):
    """Two whole chips on the same pins. Channel `me` runs the same program in both, the other one any two programs.
    x and y are the letters of the two channels. Every register of `me` and of the host side must stay equal."""
    files = parts(2)
    kept = [("", n, w) for n, w in registers(files["project.v"])]
    kept += [(k.replace("a.", me, 1), n, w) for k, f in MODULES.items() for n, w in registers(files[f])]
    kept += [(other + "store.", n, w) for n, w in registers(files["m1_program_store.v"]) if n in LOADER_ONLY]
    memory = [(me + "frame.", "tx_all", "[35:0]"), (me + "frame.", "rx_all", "[39:0]")]
    free = [(me + "store.program_memory.", "any_word", "[31:0]"), (me + "input_sync.", "half_fall", "[1:0]")]
    pins = [("", x + "_out", "[7:0]"), ("", x + "_oe", "[7:0]")]
    more = [(me, "instruction", "[31:0]"), ("", y + "_give", ""), ("", y + "_oe", "[7:0]")]
    files["frame_unit.v"] = joined(files["frame_unit.v"])

    def each(what, names):
        return "\n".join(f"        {what} (\\one.{p}{n} == \\two.{p}{n} );" for p, n, _ in names)
    wires = "\n".join(f"    (* hierconn *) wire {w} \\{c}.{p}{n} ;"
                      for p, n, w in kept + memory + free + pins + more for c in ("one", "two"))
    copies = "\n".join(f"    wire [7:0] uo_{c}, out_{c}, oe_{c};\n    {CHIP} {c} (.ui_in(ui_in), .uo_out(uo_{c}), .uio_in(uio_in), "
                       f".uio_out(out_{c}), .uio_oe(oe_{c}), .ena(ena), .clk(clk), .rst_n(rst_n));" for c in ("one", "two"))
    files["top.sv"] = f"""module top (input wire clk, input wire rst_n, input wire ena, input wire [7:0] ui_in, input wire [7:0] uio_in);
{copies}
{wires}
    reg [1:0] n = 2'd0;
    always @(posedge clk) if (n != 2'd2) n <= n + 2'd1;
    wire [31:0] w = \\one.{me}instruction ;
    // The package pins that this channel drives alone
    wire [7:0] oe = \\one.{x}_oe , out = \\one.{x}_out ;
    wire [7:0] mine = {"oe" if x == "a" else "{oe[3:0], oe[7:4]} & ~(" + chr(92) + "one.a_oe | " + chr(92) + "two.a_oe )"};
    wire [7:0] level = {"out" if x == "a" else "{out[3:0], out[7:4]}"};
    always @* begin
        if (n != 2'd2) assume (!rst_n);
        // The other channel gives nothing. This one gives it nothing and does not look at events 21 and 22.
        assume (!\\one.{y}_give && !\\two.{y}_give );
        assume (!((w[31:27] == 5'b10001) && (w[21:20] == 2'b10) && w[24] && w[10]));
        assume (!((w[31:27] == 5'b10001) && (w[21:20] == 2'b11) && ((w[26:23] == 4'd5) || (w[26:23] == 4'd6))));
{each("assume", free)}
        // Both chips come out of reset with the same unknown bytes in their queues.
        if (n == 2'd1) begin
{each("assume", memory)}
        end
    end
    always @* if (n != 2'd0) begin
{each("assert", kept + memory + pins)}
        assert ((\\one.{me}engine.wait_pin != 6'd53) && (\\one.{me}engine.wait_pin != 6'd54));
        if (!ui_in[7]) begin
            assert (((oe_one & mine) == mine) && ((oe_two & mine) == mine));
            assert (((out_one & mine) == (level & mine)) && ((out_two & mine) == (level & mine)));
        end
    end
endmodule
"""
    return files


def alone_a(): return pair("a.", "two.b.", "a", "b")
def alone_b(): return pair("two.b.", "a.", "b", "a")


def merge():
    files = parts(2)
    files["project.v"] = add(files["project.v"], START + """
    (* hierconn *) wire [7:0] \\a.pin_in ;
    (* hierconn *) wire [7:0] \\two.b.pin_in ;
    (* hierconn *) wire [31:0] \\a.events ;
    (* hierconn *) wire [31:0] \\two.b.events ;
    (* hierconn *) wire \\a.frame.peer_give ;
    (* hierconn *) wire \\two.b.frame.peer_give ;
    (* hierconn *) wire [8:0] \\a.frame.pushed ;
    (* hierconn *) wire [8:0] \\two.b.frame.pushed ;
    integer i, j;
    reg stopped_a = 1'b0, stopped_b = 1'b0, pick = 1'b0;
    always @(posedge clk) begin
        stopped_a <= !rst_n || load_mode || !ready_a; stopped_b <= !rst_n || load_mode || !ready_b;
        // The choice: a reset, the loader, or live commands 9 and 10
        if (!rst_n) pick <= 1'b0;
        else if (ena && load_mode && (ui_in[6:0] == 7'h6E)) pick <= uio_in[0];
        else if (ena && !load_mode && (ready_a || ready_b) && command_new && ((command == 4'd9) || (command == 4'd10)))
            pick <= command == 4'd10;
    end
    always @* begin i = 0; j = 0; if (started) begin
        for (i = 0; i < 8; i = i + 1) begin
            j = (i + 4) % 8;
            assert (\\a.pin_in [i] == uio_in[i]); assert (\\two.b.pin_in [j] == uio_in[i]);
            if (load_mode) assert (uio_oe[i] == !ui_in[6]);
            else begin
                assert (uio_oe[i] == (a_oe[i] || b_oe[j]));
                if (a_oe[i]) assert (uio_out[i] == a_out[i]);
                else if (b_oe[j]) assert (uio_out[i] == b_out[j]);
            end
        end
        if (stopped_a) assert (a_oe == 8'd0);
        if (stopped_b) assert (b_oe == 8'd0);
        assert (chosen_b == pick);
        // What passes between the channels
        assert ((\\a.frame.peer_give == b_give) && (\\two.b.frame.peer_give == a_give));
        if (b_give) assert (\\a.frame.pushed == {b_last, b_byte});
        if (a_give) assert (\\two.b.frame.pushed == {a_last, a_byte});
        assert ((\\a.events [21] == b_flag) && (\\two.b.events [21] == a_flag));
        assert ((\\a.events [22] == b_ok) && (\\two.b.events [22] == a_ok));
        if (!ready_b) assert (!b_ok); if (!ready_a) assert (!a_ok);
        // Reads: the chosen channel, or both in one byte
        if (!load_mode && (ui_in[6:0] == 7'h6E))
            assert (uo_out == {pick, ready_b, status_b[7], summary_b[1:0], status_a[7], summary_a[1:0]});
        if (!load_mode && (ui_in[6:5] != 2'b11)) assert (uo_out == (pick ? status_b : status_a));
        if (!load_mode && (ui_in[6:4] == 3'b110) && (ui_in[3:0] != 4'd14)) assert (uo_out == (pick ? register_b : register_a));
        if (load_mode && (ui_in[5:0] == 6'h2E)) assert (uio_out == {pick, ready_b, summary_b, summary_a});
        if (load_mode && (ui_in[5:0] != 6'h2E)) assert (uio_out == (pick ? loader_b : loader_a));
    end end
""")
    files["frame_unit.v"] = add(files["frame_unit.v"], "    wire [8:0] pushed = {peer_last, peer_byte};")
    return files


TASKS = dict(merge=(merge, CHIP), alone_a=(alone_a, "top"), alone_b=(alone_b, "top"), v1=(v1, "top"), engine=(engine, "top"),
             new=(new, "m1_engine"), store=(first.store, "top"), data=(data, "top"),
             serial=(serial, "top"), queues=(queues, "frame_unit"), can=(can, "frame_unit"), channel=(channel, "channel"))


def run(name, out, change=None, mode="prove", depth=3):
    make, top = TASKS[name][:2]
    files = make()
    if change: files = change(files)
    folder = out / name
    folder.mkdir(parents=True)
    for n, t in files.items(): (folder / n).write_text(t)
    order = [n for n in files if n.endswith(".v")] + [n for n in files if n.endswith(".sv")]
    (folder / "task.sby").write_text(f"""[options]
mode {mode}
depth {depth}
timeout 1500
[engines]
smtbmc bitwuzla
[script]
read -formal {' '.join(order)}
prep -flatten -top {top}
[files]
{chr(10).join(files)}
""")
    r = subprocess.run(["sby", "-f", "task.sby"], cwd=folder, capture_output=True, text=True)
    status = re.findall(r"DONE \((\w+)", r.stdout)
    return name, status[-1] if status else "ERROR", folder


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("tasks", nargs="*", default=list(TASKS))
    p.add_argument("--queue-bits", type=int, default=3, help="depth of the queues task: 2**N places")
    a = p.parse_args()
    TASKS["queues"] = (lambda: queues(a.queue_bits), "frame_unit")
    out = a.out.resolve()
    with ThreadPoolExecutor(a.jobs) as pool:
        bad = False
        for r in pool.map(lambda n: run(n, out), a.tasks):
            print(*r, flush=True); bad |= r[1] != "PASS"
    raise SystemExit(bad)


if __name__ == "__main__":
    main()
