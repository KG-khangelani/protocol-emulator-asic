"""Induction proofs of the two-channel candidate with SymbiYosys. Inputs are free unless a task says otherwise.

v1      every word gives the same next state and outputs as the production engine, except the 0x23 families, the
        accepted MOVE and event words, and BRANCH_AT. SET from TX0 equals the v1 SET with the values filled in,
        and a named burst equals the v1 burst of that register
engine  the same against the 0x23 engine, 0x23 families included. So every unused bit still faults
new     MOVE with its waits, events 16 to 31, BRANCH_AT, SET from TX0 and the named burst against a small
        reference written from the contract
store   the same SRAM traffic and state as the A1 store plus one rule: a valid bank write leaves no error
data    TX0 and TX1 change only by the loader, a live host write or a take, and the loader wins; the one
        clash left out is a take in the clock of a loader write, which `channel` shows cannot happen
serial  with CAN off and no moves, the unit equals the 0x23 unit on every clock, for any fixed configuration,
        after the rules that the contract added are given to the 0x23 unit: see `serial`
queues  bounds, last places, end marks, contents, lost bytes and pin ownership of the unit under any program
        and host. Frames in both queues stay whole. See RULES in `queues` for what a program must not do
cutoff  a stuffed NRZI frame on a line that stopped ends within seventeen bits, and what it stored is marked bad
can     bit clock, letting go, errors and silence of the CAN rules, against a reference that sees only the line
channel what a move, a flag, a read and an open channel do in a whole channel
reset   a low rst_n, however short and also without a clock, resets the chip for the next two clocks. The other
        tasks start with one clock in reset and any state before it
merge   host commands, the choice, opening for live loading, and the package pins
live    the memory, TX0, TX1 and the configuration hold what the host wrote, in load mode and live, and the
        running program is that program
alone_a no host action and no program on channel B changes a register or a pin of channel A, once moves and
        shared events are not used
alone_b the same for channel B

The queue depth is one parameter. It is 8 places in `queues` (--queue-bits changes it), 16 in `serial` and
`channel`, and 4 elsewhere. The chip has 64. `queues` and `can` assume that one word asks for one thing at a
time, which `new` shows of the engine.
"""
import argparse
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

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
# The new words of the contract as a table of used bits, not as the conditions of the engine.
WORDS = """
    wire [31:0] w = instruction;
    wire is_take = w[26] || w[25], is_give = w[24] && !is_take, is_mark = w[26:24] == 3'd0;
    wire own_value = is_give && !w[9] && (w[23:22] == 2'd1);           // bits 7:0 are the byte
    wire [26:0] used = is_take ? 27'h62ffb00 : is_give ? {19'h1efff, own_value ? 8'hff : 8'h00} : 27'h02001ff;
    wire move_word_ok = (w[31:27] == 5'b10001) && (w[21:20] == 2'b10) && ((w[26:0] & ~used) == 27'd0) &&
                        !(is_take && ((w[26:25] == 2'b11) || (w[9:8] == 2'b11)));
    wire late_event_ok = (w[31:27] == 5'b10001) && (w[21:20] == 2'b11) && (w[26:23] <= 4'd12);     // 16 to 28
    wire at_word = (w[31:30] == 2'b11) && (w[25:24] == 2'b11);
    wire set_word = (w[31:26] == 6'd0) && (w[25:24] != 2'd0);
    wire [7:0] set_to = {(w[25:24] == 2'd3) ? tx_payload[7:4] : w[7:4], w[24] ? tx_payload[3:0] : tx_payload[7:4]};
    wire named_word = (w[31:29] == 3'b101) && w[21] && (w[4:1] == 4'b0001);
    wire [7:0] named = w[0] ? tx_payload_alt : tx_payload;
"""


def against(old, pin, left_out, only_new, more=""):
    bus = "{" + ", ".join(STATE) + "}"
    out = []
    for text, name, p in ((old, "old_part", pin), (source("m1_engine.v"), "new_part", "wait_pin")):
        out.append(expose(text, "m1_engine", name, "output wire [134:0] all_state",
                          f"    assign all_state = {{{bus}, {p}}};"))
    # Exact-time waiting is a pair of mode bits that no older word can set.
    extra = WORDS + f"""    always @* assume (!({left_out} || move_word_ok || late_event_ok || at_word));
    always @* if (started) begin
        assert (!(&a_all_state[7:6]));
        // A result counts only when it is written. A SET word has no order and no pins for it.
        if (a_shift_result_write || !set_word) assert (a_shift_result_data == b_shift_result_data);
    end
    // The older engine gets these two new forms as the plain word that they stand for.
    wire [31:0] plain_word = set_word ? {{w[31:26], 2'b00, w[23:8], set_to}} : named_word ? {{w[31:2], 2'b00}} : w;{more}"""
    top = miter(ports(out[0], "old_part"), ports(out[1], "new_part"), "top", extra=extra, only_new=only_new,
                free=("shift_result_data", "frame_word"))
    a, b = top.index("    old_part one"), top.index("    new_part two")
    one = top[a:b]
    for port, now in (("instruction", "plain_word"), ("tx_payload", "named_word ? named : tx_payload"),
                      ("tx_payload_alt", "named_word ? named : tx_payload_alt")):
        one = edit(one, f".{port}({port})", f".{port}({now})")
    # Declared before use: the instance goes behind the wires.
    return {"old.v": out[0], "new.v": out[1], "top.sv": edit(top[:a] + top[b:], extra, extra + "\n" + one)}


def v1():
    return against((old_rtl.BASE / "src/m1_engine.v").read_text(), "{3'b000, wait_pin}",
                   "((w[31:29] == 3'b100) && ((w[28] == 1'b1) || ((w[28:27] == 2'b01) && !w[21])))",
                   ("frame_op", "frame_word", "move_op"))


def engine(): return against(old_rtl.engine(), "{wait_pin[4], 1'b0, wait_pin[3:0]}", "1'b0", ("move_op",),
                                "\n    always @* if (a_frame_op) assert (a_frame_word == b_frame_word);")


def new():
    """The reference keeps its own countdown and its own copy of the word, and decides pc, state and pins."""
    return {"engine.v": add(source("m1_engine.v"), START + WORDS + """
    wire go = rst_n && ena && instruction_valid && (state == Run);
    wire is_move = go && (w[31:27] == 5'b10001) && (w[21:20] == 2'b10);
    wire is_event = go && (w[31:27] == 5'b10001) && (w[21] == w[20]);
    wire no_event = w[21] && (w[26:23] > 4'd12);
    wire is_at = go && at_word;
    wire is_set = go && (w[31:30] == 2'b00);
    wire is_named = go && named_word && (w[20:5] >= 16'd2) && (w[27:25] != w[24:22]) && !shift_active && !phase_active;
    wire waits = is_take ? w[11] : w[8];
    // `channel` shows that a flag word always goes on.
    always @* if (is_mark) assume (move_ok);
    // Where a word goes when nothing is special, with the v1 loop rule
    wire at_end = loop_active && (pc + 8'd1 == loop_end);
    wire [7:0] following = !at_end ? pc + 8'd1 : (loop_remaining > 8'd1) ? loop_start : loop_end;
    wire [8:0] loop_after = !at_end ? {loop_active, loop_remaining} :
                            (loop_remaining > 8'd1) ? {1'b1, loop_remaining - 8'd1} : 9'd0;
    // Everything else that the engine remembers
    wire [79:0] rest = {loop_start, loop_end, phase_active, phase_prepared, shift_active, shift_bits_done, shift_msb_first,
                        shift_period, shift_rx_data, shift_rx_pin, shift_tx_data, shift_tx_pin, shift_tx_slot,
                        wait_failure_pc, wait_level, wait_pin, wait_timeout_jump, wait_timeout_skip, wait_is_input};
    // The reference: 0 idle, 1 waits for an event, 2 counts to an exact time
    reg [1:0] doing = 2'd0;
    reg [9:0] at_left = 10'd0;
    reg [12:0] event_left = 13'd0;
    reg [4:0] number = 5'd0;
    reg want = 1'b0;
    reg [7:0] yes = 8'd0, no = 8'd0;
    reg [15:0] pins = 16'd0;
    reg check = 1'b0, cleared = 1'b0, same = 1'b0, burst = 1'b0;
    reg [7:0] pc_is = 8'd0;
    reg [1:0] state_is = 2'd0;
    reg [8:0] loop_is = 9'd0;
    reg [79:0] rest_is = 84'd0;
    reg [31:0] word = 32'd0;
    reg [7:0] sent = 8'd0;
    reg slot = 1'b0;
    integer i;
    wire level = (doing == 2'd1) ? events[number] : sampled_inputs[number[2:0]];
    always @(posedge clk) begin
        check <= 1'b0; cleared <= 1'b0; same <= 1'b0; burst <= 1'b0; pins <= {gpio_value, gpio_oe};
        rest_is <= rest; loop_is <= loop_after; word <= w; sent <= named; slot <= shift_tx_slot;
        if (!rst_n) doing <= 2'd0;
        else if (is_move) begin
            check <= 1'b1; pc_is <= pc; state_is <= Run; same <= 1'b1;
            if (!move_word_ok) begin state_is <= Faulted; loop_is <= {loop_active, loop_remaining}; end
            else if (move_ok) pc_is <= following;
            else if (waits) loop_is <= {loop_active, loop_remaining};       // nothing at all changes
            else begin pc_is <= w[19:12]; cleared <= 1'b1; same <= 1'b0; end
        end else if (is_event) begin
            check <= 1'b1; pc_is <= pc; state_is <= Run;
            if (no_event) state_is <= Faulted;
            else if (events[{w[21], w[26:23]}] == w[22]) begin pc_is <= following; same <= 1'b1; end
            else if (w[11:0] == 12'd0) begin pc_is <= w[19:12]; cleared <= 1'b1; end
            else begin
                state_is <= Waiting; doing <= 2'd1; event_left <= {1'b0, w[11:0]};
                number <= {w[21], w[26:23]}; want <= w[22]; no <= w[19:12];
            end
        end else if (is_at) begin
            check <= 1'b1; pc_is <= pc; state_is <= Waiting; doing <= 2'd2;
            at_left <= {1'b0, w[7:0], 1'b0} + 10'd1;      // 2(d+1) clocks, and this was the first
            number <= {2'b00, w[29:27]}; want <= w[26]; yes <= w[15:8]; no <= w[23:16];
        end else if (is_set) begin
            check <= 1'b1; same <= 1'b1; state_is <= Run; pc_is <= following;
            if (w[29:26] != 4'd0) begin state_is <= Faulted; pc_is <= pc; loop_is <= {loop_active, loop_remaining}; end
            else for (i = 0; i < 8; i = i + 1) if (w[16 + i]) begin
                pins[i] <= w[8 + i];
                // 01 low half to pins 3 to 0, 10 high half to pins 3 to 0, 11 the whole byte
                pins[8 + i] <= (w[25:24] == 2'd0) ? w[i] : (w[25:24] == 2'd3) ? tx_payload[i] : (i > 3) ? w[i] :
                               tx_payload[(w[25:24] == 2'd2) ? i[2:0] + 3'd4 : i[2:0]];
            end
        end else if (is_named) burst <= 1'b1;
        else if (doing != 2'd0) begin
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
    wire [7:0] tx_bit = 8'd1 << word[27:25], rx_bit = 8'd1 << word[24:22];
    wire first_bit = word[28] ? sent[7] : sent[0];
    always @* begin
        assert (move_op == (is_move && move_word_ok));
        assert (frame_op == (go && (w[31:27] == 5'b10011)));
        if (move_op || frame_op) assert (frame_word == w[26:0]);
        if (started && (state == Run)) assert ((shift_period == 16'd0) && (wait_left == 16'd0) && !wait_is_input);
        if (started && (state == Waiting)) assert ((wait_left != 16'd0) && ((shift_period == 16'd0) || !wait_is_input));
        if (is_move || is_event || is_at || is_set || is_named || (doing != 2'd0)) assert (!shift_result_write);
        if (check) begin
            assert ((pc == pc_is) && (state == state_is) && ({gpio_value, gpio_oe} == pins));
            if (cleared) assert (!loop_active && !shift_active && !phase_active && (wait_left == 16'd0));
            if (same) assert ((rest == rest_is) && ({loop_active, loop_remaining} == loop_is) && (wait_left == 16'd0));
        end
        // The first clock of a named burst. The rest is the v1 burst, see the v1 task.
        if (burst) begin
            assert ((gpio_value == ((pins[15:8] & ~tx_bit) | (first_bit ? tx_bit : 8'd0))) &&
                    (gpio_oe == ((pins[7:0] & ~rx_bit) | tx_bit)));
            assert (shift_tx_data == (word[28] ? {sent[6:0], 1'b0} : {1'b0, sent[7:1]}));
            assert ((state == Waiting) && (wait_left == word[20:5]) && (shift_period == word[20:5]));
            assert (shift_active && (shift_bits_done == 3'd1) && (shift_tx_slot == slot));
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


# --------------------------------------------------- program store and data registers
def store():
    """The A1 text with one sentence of the contract at its end: a valid bank write leaves no error."""
    def bare(text, name):
        # The macro becomes ports, so both stores read the same free words.
        a, b = text.index("    RM_IHPSG13"), text.index("    always @(posedge clk)")
        return expose(text[:a] + "    assign memory_data = sram_out;\n" + text[b:], "m1_program_store", name,
            "input wire [31:0] sram_out, output wire [31:0] sram_in, output wire [31:0] sram_mask,\n"
            "    output wire [7:0] sram_address, output wire sram_write, output wire [65:0] all_state",
            "    assign sram_write = program_write; assign sram_address = memory_address;\n"
            "    assign sram_in = write_data & {32{program_write}}; assign sram_mask = write_mask & {32{program_write}};\n"
            "    assign all_state = {word_zero, read_address, read_lane, read_present, load_error, program_ready,\n"
            "                        initialized_count, program_length, program_bank};" + START + """
    always @* if (started && load_error) assert (!program_ready && (program_length == 8'd0) && (program_bank == 5'd0));""")
    old = edit((ROOT / "experiments/dense_store/store.v").read_text(),
               "                end else\n                    program_ready <= 1'b0;\n            end\n",
               "                end else\n                    program_ready <= 1'b0;\n            end\n"
               "            if (ena && load_mode && load_write && load_bank && (data_in < 8'd32)) begin\n"
               "                load_error <= 1'b0; program_bank <= data_in[4:0];\n            end\n")
    out = bare(old, "old_part"), bare(source("m1_program_store.v"), "new_part")
    return {"old.v": out[0], "new.v": out[1],
            "top.sv": miter(ports(out[0], "old_part"), ports(out[1], "new_part"), "top")}


def data():
    old = edit((old_rtl.BASE / "src/m1_data_store.v").read_text(), "module m1_data_store", "module old_part")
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
        // A read has its own address, whatever the loader writes.
        assert (b_data_out == ((read_address == 5'd1) ? tx0 : (read_address == 5'd2) ? a_rx_result :
                               (read_address == 5'd3) ? {7'd0, a_rx_valid} : (read_address == 5'd4) ? tx1 : 8'd0));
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
rx_lost rx_missed tx_first rx_wr rx_end rx_ok rx_rd""".split()


def frame_unit(aw): return plain(source("frame_unit.v"), aw)


def fixed(text, chain, *new):
    """The configuration is a fixed free value, for it changes only while the program is stopped."""
    return edit(edit(text, chain, ""), *new)


def serial():
    """The 0x23 unit gets the new rules of the contract, written in its own terms. Three change what it is told:
    a resend and a forget count only while it is idle, and the last transmit place takes only a byte that ends a
    frame. The others change what it does. Receive: the sixteenth sample in a row without a change ends a stuffed
    NRZI frame; a drop after the first whole byte of an arriving frame spoils the rest; a keep takes only whole
    frames; an own send on the same pins spoils the arriving frame; the frame's first three bytes are zero until
    they arrive; a frame that found no place leaves a mark on the next one. Send: CRC skip leaves out the first
    byte wherever it comes from; a last stuffed Manchester bit has a Manchester cell; event 7 counts only bytes
    that still wait. Then both units are equal for ever."""
    old = (ROOT / "experiments/frame_unit/frame_unit.v").read_text()
    old = fixed(old, OLD_CHAIN, "    reg [143:0] cfg;\n", "    wire [143:0] cfg = setting;\n")
    old = edit(old, "(n_sample && both_low));", "(n_sample && (both_low || (stuff && raw && (&same)))));")
    old = edit(old, "            if (rx_offer && rx_full) rx_lost <= 1'b1;\n", "            if (rx_offer && rx_full) rx_lost <= 1'b1;\n"
               "            if (op_rx_drop && !rx_stream && in_frame && (head_n != 2'd0) && !ended) rx_lost <= 1'b1;\n")
    old = edit(old, "if (op_rx_commit && !rx_stream) rx_ok <= rx_wr;", "if (op_rx_commit && !rx_stream) rx_ok <= rx_end;")
    old = edit(old, "    reg [4:0] rx_wr, rx_ok, rx_rd;\n", "    reg [4:0] rx_wr, rx_ok, rx_rd, rx_end;\n    reg rx_missed;\n")
    old = edit(old, "{ended && rx_bad, ended, hold}", "{(ended && rx_bad) || (!ended && rx_missed), ended, hold}")
    old = edit(old, "            byte_was <= byte_in;\n", "            byte_was <= byte_in;\n            if (muted && in_frame) rx_err <= 1'b1;\n"
                    "            if (sync_hit) head <= 24'd0;\n")
    old = edit(old, "    reg tx_cut;\n", "    reg tx_cut, tx_first;\n")
    old = edit(old, "(tstate == TPay) || ((tstate == THead) && !crc_skip);",
               "((tstate == TPay) || (tstate == THead)) && (!tx_first || !crc_skip);")
    old = edit(old, "tones <= 3'd0; level <= !level; line_out <= {level, !level};",
               "tones <= 3'd0; level <= !level; line_out <= manchester ? 2'b01 : {level, !level};\n"
               "                        if (manchester) cur_bit <= 1'b0;")
    old = edit(old, "(tx_count >= 5'd8)", "(tx_wr - tx_rd >= 5'd8)")
    old = add(old, """
    // Where the last frame ended that has ended
    always @(posedge clk)
        if (!rst_n || !run) rx_end <= 5'd0;
        else if (ena && op_rx_drop && !rx_stream) rx_end <= rx_ok;
        else if (ena && rx_put && (ended || rx_stream)) rx_end <= rx_wr + 5'd1;
    // No byte after the sync byte was sent yet
    always @(posedge clk)
        if (!rst_n || !run) tx_first <= 1'b0;
        else if (ena && !tx_busy && op_send) tx_first <= 1'b1;
        else if (ena && advance && byte_done && ((tstate == THead) || (tstate == TPay))) tx_first <= 1'b0;
    // A frame found no place, and no other one was stored since
    always @(posedge clk)
        if (!rst_n || !run) rx_missed <= 1'b0;
        else if (ena && rx_stream && ended && hold_valid && (rx_used == 5'd16)) rx_missed <= 1'b1;
        else if (ena && rx_put && !ended) rx_missed <= 1'b0;
    // For each of the last fifteen samples: it brought no change
    reg [14:0] same = 15'd0;
    integer i;
    reg [14:0] streak;
    always @* for (i = 0; i < 15; i = i + 1) streak[i] = &(same | (15'h7fff << i + 1));
    always @(posedge clk)
        if (!rst_n || !run) same <= 15'd0;
        else if (ena && n_sample) same <= {same[13:0], line_in[0] == last_level};""")
    text = fixed(frame_unit(4), NEW_CHAIN, "    reg [151:0] chain;\n", "    wire [151:0] chain = {setting, 8'd0};\n")
    text = add(text, START + """
    integer i;
    reg [14:0] streak;
    always @* for (i = 0; i < 15; i = i + 1) streak[i] = quiet > i;
    always @* if (started) assert ((tstate != TArm) && (hold_valid == (in_frame && (head_n != 2'd0))));""")
    memories = [f"{m}[{i}]" for m in ("tx_mem", "rx_mem") for i in range(16)]
    bus = "{" + ", ".join(["streak"] + UNIT_STATE + memories) + "}"
    out = [expose(t, "frame_unit", n, "input wire [143:0] setting, output wire [719:0] all_state",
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
    top = miter(ports(out[0], "old_part"), ports(out[1], "new_part"), "top", extra=extra,
                only_new=("one_wire", "more_events", "take_tx_ok", "take_rx_ok", "give_ok", "take_byte", "peer_ok", "tx_lost"))
    a, b = top.index("    old_part one"), top.index("    new_part two")
    one = edit(top[a:b], ".op_word(op_word)", ".op_word({op_word[26:20], op_word[19:18] & {2{!a_events[5]}}, op_word[17:0]})")
    one = edit(one, ".host_push(host_push)", ".host_push(host_push && ((a_tx_count < 5'd15) || host_last))")
    return {"old.v": out[0], "new.v": out[1], "top.sv": top[:a] + one + top[b:]}


def alone(aw):
    return fixed(frame_unit(aw), NEW_CHAIN, "    reg [151:0] chain;\n", "    (* anyconst *) reg [151:0] chain;\n")


STATIC = START + """
    // One word does one thing.
    always @* assume ({2'd0, op} + {2'd0, take_tx} + {2'd0, take_rx} + {2'd0, give} <= 3'd1);
    localparam integer N = 1 << AW;
"""


def queues(aw=3):
    """RULE for whole frames in the transmit queue: one writer, the host or the other channel, since the queue
    was emptied. Received frames stay whole whatever the program does."""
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
    // Bytes that enter and leave, seen from outside. The last transmit place takes only an end from the host.
    wire host_fits = (tx_count < N - 1) || ((tx_count == N - 1) && host_last);
    wire tx_in = live && (host_push ? host_fits : (peer_give && (tx_count < N - 1))) && !host_flush;
    wire tx_out = live && ((take_tx && take_tx_ok) || unit_take) && !host_flush && !op_tx_rewind;
    wire dropping = op_rx_drop && !rx_stream;
    wire rx_in = live && ((give && give_ok) || rx_put) && !dropping;
    wire rx_out = live && ((host_pop && (rx_count != Zero)) || (take_rx && take_rx_ok));
    // One place of each queue, chosen freely, keeps what was written to it until it is given up.
    (* anyconst *) reg [AW-1:0] spot_tx, spot_rx;
    reg [8:0] kept_tx = 9'd0;
    reg [9:0] kept_rx = 10'd0;
    reg have_tx = 1'b0, have_rx = 1'b0;
    wire [AW-1:0] tx_away = spot_tx - tx_base[AW-1:0], rx_away = spot_rx - rx_rd[AW-1:0];
    reg wrote = 1'b0;                 // a byte of the arriving frame is stored
    reg missed = 1'b0;                // reference for the mark: a whole frame found no place
    wire [AW:0] rx_whole = rx_end - rx_rd;
    reg mark = 1'b0;                  // reference for event 19
    reg lost = 1'b0;                  // reference for selector 15: a host byte found no place
    always @(posedge clk) begin
        if (!rst_n || !run || host_flush && ena) begin have_tx <= 1'b0; lost <= 1'b0; end
        else begin
            if (tx_in && (tx_wr[AW-1:0] == spot_tx)) begin
                have_tx <= 1'b1; kept_tx <= host_push ? {host_last, host_byte} : {peer_last, peer_byte};
            end
            if (ena && host_push && !host_fits) lost <= 1'b1;
        end
        if (!rst_n || !run) have_rx <= 1'b0;
        else if (rx_in && (rx_wr[AW-1:0] == spot_rx)) begin
            have_rx <= 1'b1;
            kept_rx <= (give && give_ok) ? {1'b0, give_last, give_byte} : {ended ? rx_bad : missed, ended, hold};
        end
        if (!rst_n || !run) wrote <= 1'b0;
        else if (ena) wrote <= (sync_hit || ended || dropping) ? 1'b0 : wrote || rx_put;
        if (!rst_n || !run) missed <= 1'b0;
        else if (ena && in_frame && hold_valid) missed <= ended ? missed || (rx_stream && !rx_put) : missed && !rx_put;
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
        if (rx_stream) assert ((rx_ok == rx_wr) && (rx_end == rx_wr)); else assert (!missed);
        assert ((rx_count <= rx_whole) && (rx_whole <= rx_used) && ((wrote && !rx_stream) == (rx_whole != rx_used)));
        assert ((rx_part == wrote) && (rx_missed == missed));
        if (rx_count == Zero) assert (rx_front == 10'd0);
        if ({1'b0, tx_away} < tx_used) assert (have_tx && (tx_mem[spot_tx] == kept_tx));
        if ({1'b0, rx_away} < rx_used) assert (have_rx && (rx_mem[spot_rx] == kept_rx));
        if ((rx_count != Zero) && (rx_rd[AW-1:0] == spot_rx)) assert (rx_front == kept_rx);
        if (take_tx && take_tx_ok && (tx_rd[AW-1:0] == spot_tx)) assert (take_byte == kept_tx[7:0]);
        if (take_rx && take_rx_ok) assert (take_byte == rx_front[7:0]);
        assert (tx_lost == lost);
        // Who may touch a queue, and when
        if (take_tx_ok) assert ((tx_read < tx_used) && !events[5]);
        if (take_rx_ok) assert ((rx_count != Zero) && !host_pop);
        assert (peer_ok == (run && (tx_count < N - 1) && !host_push));
        // A give waits for the unit and for a frame that is not decided, and inside a frame for its place and
        // while a part of the frame is stored.
        assert (give_ok == (!rx_offer && (rx_count == rx_used) && (in_frame ? (rx_used < N - 1) && !wrote : (rx_used < N))));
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
    reg [AW:0] wr_was = Zero, rd_was = Zero, base_was = Zero, rxw_was = Zero, rxr_was = Zero, rxk_was = Zero, rxe_was = Zero;
    always @(posedge clk) begin
        was_live <= live; was_run <= rst_n && run; was_ena <= ena; was_busy <= tx_busy;
        went_in <= tx_in; went_out <= tx_out; got_in <= rx_in; got_out <= rx_out;
        // A resend and a forget count only while nothing is sent, and forget wins.
        flushed <= ena && host_flush; again <= op && op_word[18] && !op_word[19] && tx_hold && !events[5];
        dropped <= dropping; shown <= rx_stream || (give && give_ok); kept <= op_rx_commit;
        all_out <= op && op_word[19] && !events[5];
        wr_was <= tx_wr; rd_was <= tx_rd; base_was <= tx_base; rxw_was <= rx_wr; rxr_was <= rx_rd; rxk_was <= rx_ok; rxe_was <= rx_end;
    end
    always @* if (started) begin
        if (!was_run) assert (!line_drive && !tx_busy && (rx_count == Zero) && (tx_count == Zero) && !tx_lost);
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
            // Received bytes become visible only by a keep, a give, or in stream mode. A keep takes whole frames.
            assert (rx_ok == (dropped ? rxk_was : shown ? rx_wr : kept ? rxe_was : rxk_was));
        end
    end
    // Frames stay whole. Every place remembers whose byte it holds and if that byte is the first of its frame.
    reg [N-1:0] of_frame = 0, first_rx = 0, first_tx = 0;
    reg half_read = 1'b0;             // the last byte that left belongs to a frame whose end is still inside
    reg by_host = 1'b0, by_peer = 1'b0;   // who wrote since the transmit queue was emptied
    reg open_tx = 1'b0;               // a byte of the frame that is being written is stored, and its end is not
    always @(posedge clk) begin
        if (!rst_n || !run) half_read <= 1'b0;
        else if (ena) begin
            if (rx_out) half_read <= of_frame[rx_rd[AW-1:0]] && !rx_front[8];
        end
        if (rx_in) begin
            of_frame[rx_wr[AW-1:0]] <= !(give && give_ok); first_rx[rx_wr[AW-1:0]] <= !wrote;
        end
        if (!rst_n || !run || host_flush && ena) begin by_host <= 1'b0; by_peer <= 1'b0; open_tx <= 1'b0; end
        else if (ena && (host_push || peer_give)) begin
            if (host_push) by_host <= 1'b1;
            if (peer_give) by_peer <= 1'b1;
            if (tx_in) first_tx[tx_wr[AW-1:0]] <= !open_tx;
            // A byte that ends a frame closes it, stored or not.
            open_tx <= host_push ? !host_last && (open_tx || tx_in) : tx_in ? !peer_last : open_tx;
        end
    end
    reg [N-1:0] mid_rx, mid_tx;       // a byte that some later byte of the same frame must follow
    integer j;
    wire [AW-1:0] rx_new = rx_wr[AW-1:0] - 1'b1, tx_new = tx_wr[AW-1:0] - 1'b1, rx_shown = rx_ok[AW-1:0] - 1'b1,
        rx_kept = rx_end[AW-1:0] - 1'b1;
    always @* begin
        for (j = 0; j < N; j = j + 1) begin mid_rx[j] = of_frame[j] && !rx_mem[j][8]; mid_tx[j] = !tx_mem[j][8]; end
        if (started) begin
            // The byte behind an unfinished one is the next stored byte of the same frame. A given byte is never there.
            for (j = 0; j < N; j = j + 1) if ({1'b0, j[AW-1:0] - rx_rd[AW-1:0]} + 1'b1 < rx_used)
                assert (mid_rx[j] == (of_frame[(j + 1) % N] && !first_rx[(j + 1) % N]));
            if (rx_used != Zero) assert (mid_rx[rx_new] == wrote); else assert (half_read == wrote);
            if (wrote) assert (in_frame);
            // All behind the last end is the arriving frame, so a keep never shows a part of it.
            for (j = 0; j < N; j = j + 1) if ({1'b0, j[AW-1:0] - rx_rd[AW-1:0]} < rx_used)
                if ({1'b0, j[AW-1:0] - rx_rd[AW-1:0]} >= rx_whole) assert (mid_rx[j]);
            if (!rx_stream) begin
                if (rx_whole != Zero) assert (!mid_rx[rx_kept]);
                // What a reader can see ends with the end of a frame or with a given byte.
                if (rx_count != Zero) assert (!mid_rx[rx_shown]); else assert (!half_read);
            end
            if (rx_used != Zero) assert (half_read == (of_frame[rx_rd[AW-1:0]] && !first_rx[rx_rd[AW-1:0]]));
        end
        if (started && !(by_host && by_peer)) begin
            for (j = 0; j < N; j = j + 1) if ({1'b0, j[AW-1:0] - tx_base[AW-1:0]} + 1'b1 < tx_used)
                assert (mid_tx[j] == !first_tx[(j + 1) % N]);
            // The newest byte is an end unless its frame is still being written. So the next frame never joins it.
            if (tx_used != Zero) assert (mid_tx[tx_new] == open_tx);
        end
        if (started && (tx_used == N)) assert (!mid_tx[tx_new]);
    end
""").replace("AW", str(aw)))}


def cutoff():
    """Clocks are counted from the last change of either receive pin, or from the last clock in which the unit
    sent on the pins that it hears. The sync byte needs one change, or an idle line would start a frame."""
    return {"frame_unit.v": add(alone(2), STATIC.replace("AW", "2") + """
    always @* assume (!can && !manchester && stuff && (half >= 8'd2) && (sync[7:1] != 7'h7f));
    wire live = rst_n && run && ena;
    reg [1:0] line_was = 2'd0;
    reg [4:0] bits = 5'd0;            // samples since then, at most 31
    reg [14:0] clocks = 15'd0;        // clocks since then
    wire changed = (line_in != line_was) || edge_seen;
    wire [4:0] bits_now = changed ? 5'd0 : bits;
    wire [11:0] to_go = (rcnt < half) ? half - 12'd1 - rcnt : full + half - 12'd1 - rcnt;   // to the next sample
    wire [14:0] limit = full * ({10'd0, bits} + 15'd1);
    wire [3:0] at_least = (bits == 5'd0) ? 4'd0 : (bits > 5'd16) ? 4'd15 : bits[3:0] - 4'd1;
    integer i;
    reg [3:0] ones;                   // bits without a change at the end of rshift
    always @* begin
        ones = 4'd0;
        for (i = 0; i < 8; i = i + 1) if (&(rshift | (8'hff >> i + 1))) ones = i + 1;
    end
    always @(posedge clk)
        if (!rst_n || !run) begin line_was <= 2'd0; bits <= 5'd0; clocks <= 15'd0; end
        else if (ena) begin
            line_was <= line_in;
            if (muted) begin bits <= 5'd0; clocks <= 15'd0; end
            else begin
                bits <= !n_sample ? bits_now : (bits_now == 5'd31) ? 5'd31 : bits_now + 5'd1;
                clocks <= (changed ? 15'd0 : clocks) + 15'd1;
            end
        end
    always @* if (started && rst_n && run) begin
        assert (rcnt < full); assert (prev == line_was[0]);
        if (bits < 5'd31) assert (clocks + to_go <= limit);
        assert (quiet >= at_least);
        if (bits == 5'd0) assert (1'b1);
        else begin
            // Every sample after the first one adds a bit without a change, unless both pins are low.
            if (line_was == 2'b00) assert (!in_frame);
            else if (!in_frame) assert (ones >= ((bits > 5'd8) ? 4'd8 : bits - 5'd1));
            assert (last_level == line_was[0]);
        end
        // The claim: seventeen bits after the last change there is no frame.
        if (in_frame) assert ((bits <= 5'd16) && (clocks <= full * 15'd17));
        // The claim: what such a frame stored is marked bad.
        if (!in_frame) assert ({1'b0, rones} <= ones);
        if (in_frame && !rx_err) assert ((rones != 3'd7) && ((quiet == {1'b0, rones}) || (!hold_valid && (rbit <= rones))));
        if (live && ended && !both_low && rx_put) assert (rx_bad && rx_err);
    end
""")}


def can():
    return {"frame_unit.v": add(alone(2), STATIC.replace("AW", "2") + """
    always @* assume (can && split_pins && !manchester && (half >= 8'd3));
    // A reference that sees the line, the unit's level and if a frame is arriving.
    wire heard = line_split[0];
    wire live = rst_n && run && ena;
    reg [2:0] equal = 3'd0;           // equal bits in a row on the line, this one included
    reg looked = 1'b0;                // this bit was compared with the bus
    reg [3:0] ones = 4'd0;            // one-level samples in a row
    reg was = 1'b0, out_was = 1'b0, drove = 1'b0, tick = 1'b0;
    // The bit clock. A falling edge restarts it on an idle bus. Else it corrects the clock, if the last sample was
    // high: an early edge ends the bit, a late one counts a quarter at most. Only one edge counts between two samples.
    reg [11:0] clock = 12'd0;
    reg before = 1'b0, high = 1'b0, moved = 1'b0;
    wire [11:0] quarter_bit = half >> 1, sample_at = half + quarter_bit, whole = half * 2;
    wire falls = before && !heard;
    wire own = line_drive && !line_out[0];
    wire restart = falls && !moved && !in_frame && (ones >= 4'd10) && !own;
    wire correct = falls && !restart && high && !moved && ((clock > sample_at) || ((clock < sample_at) && !own));
    wire look = (clock == sample_at) && !restart;
    wire begins = restart || (correct && (clock > sample_at)) || (clock == whole - 1);
    // The place in the frame: bits so far without stuffed ones, the start bit is the first. Bit 14 tells the long form.
    reg [6:0] place = 7'd0;
    reg long = 1'b0, broken = 1'b0;
    reg [2:0] run_in = 3'd0;          // equal samples in a row inside the frame
    wire sixth = look && in_frame && (run_in == 3'd5);
    wire header = in_frame && (place < (long ? 7'd39 : 7'd19));
    wire wrong = look && line_drive && (heard != line_out[0]);
    wire fault = wrong && (!line_out[0] || (in_frame && !header));    // not a lost arbitration
    wire starts = look && !in_frame && !rx_off && (ones >= 4'd10) && !heard;
    // From a program's "ack" on, no low bit passes in silence: it starts a frame, or it disturbs the gap.
    reg told = 1'b0, low_seen = 1'b0;
    wire low_bit = told && look && !in_frame && !rx_off && !heard && (ones != 4'd0);
    wire gap = low_bit && (ones < 4'd10);
    reg [2:0] since = 3'd0;           // clocks since such a fault
    reg inside = 1'b0, lost = 1'b0;
    always @(posedge clk) begin
        was <= live; drove <= line_drive; out_was <= line_out[0]; lost <= wrong; tick <= begins;
        if (!rst_n || !run) begin
            ones <= 4'd0; looked <= 1'b0; clock <= 12'd0; before <= 1'b0; high <= 1'b0; moved <= 1'b0;
            place <= 7'd0; long <= 1'b0; run_in <= 3'd0; broken <= 1'b0; since <= 3'd0; inside <= 1'b0;
            told <= 1'b0; low_seen <= 1'b0;
        end else if (ena) begin
            before <= heard;
            clock <= (restart || (correct && (clock > sample_at))) ? 12'd1 :
                     correct ? ((clock > quarter_bit) ? clock + 12'd1 - quarter_bit : 12'd1) :
                     (clock == whole - 1) ? 12'd0 : clock + 12'd1;
            if (look) begin
                high <= heard; moved <= 1'b0;
                ones <= !heard ? 4'd0 : (ones == 4'd11) ? 4'd11 : ones + 4'd1;
            end else if (restart || correct) moved <= 1'b1;
            if (begins) looked <= 1'b0; else if (look) looked <= 1'b1;
            if (starts) begin place <= 7'd1; long <= 1'b0; run_in <= 3'd1; end
            else if (look && in_frame) begin
                run_in <= (heard == high) ? run_in + 3'd1 : 3'd1;
                if (!sixth && (place != 7'd127)) place <= place + 7'd1;
                if (!sixth && (place == 7'd13)) long <= heard;
            end
            // Errors: a wrong bit that is not a lost arbitration, or six equal bits in a row. A new frame forgets them.
            broken <= starts ? 1'b0 : broken || fault || gap || (sixth && (heard == high));
            told <= !in_frame && !low_bit && (told || (op && op_word[17])); low_seen <= low_bit;
            since <= {since[1:0], fault}; if (fault) inside <= in_frame;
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
        // The unit's bit clock is the reference at every clock.
        assert ((rcnt == clock) && (rcnt < full) && (quiet == ones)); assert (bus_tick == begins);
        assert ((prev == before) && (last_level == high) && (synced == moved));
        // The place in the frame, and what the receiver knows about it
        if (in_frame) begin
            assert ((place >= 7'd1) && (run_in >= 3'd1));
            if (place < 7'd14) assert (!long);
            if (c_end == 2'd0) assert ((run_in == rones) && (run_in <= 3'd5));
            assert (header == (c_part == CHead));
            if (header) begin
                assert (c_long == long);
                // Five filler bits come before the start bit, and four more follow a set bit 14.
                assert ({long ? 4'd6 - c_left : 4'd3 - c_left, rbit} == place + (long ? 7'd9 : 7'd5));
                assert ((c_left != 4'd0) && (c_left <= (long ? 4'd4 : 4'd3)));
            end
        end
        // A lost bit: the line is free in the next clock, and the program sees an underrun.
        if (was && lost) assert (!line_drive && !tx_busy && events[10]);
        // Errors, and only errors, raise event 4. Losing the arbitration does not.
        assert (events[4] == broken);
        // Three clocks after a fault at the latest, the frame has ended with an error.
        if (since[0]) assert (events[4] && (inside || events[0]));
        // After an "ack" the first low bit starts a frame, or the program hears of an error at once.
        if (was && low_seen) assert (in_frame || (events[0] && events[4]));
        assert (guard == told);
        // An "ack" in the clock of a start bit is forgotten in the next one.
        if (told && in_frame) assert (rcnt == spot + 12'd1);
        // The end follows a sample at once, long before the next one.
        if (c_end[0]) assert (rcnt == spot + 12'd1);
        if (c_end[1]) assert ((rcnt == spot + 12'd2) || (rcnt <= 12'd1));
        assert ((since & (since - 3'd1)) == 3'd0);
        if (since != 3'd0) assert (!line_drive && (since[2] || !armed || !tx_busy) && !(since[0] && tx_busy));
        if (inside && since[0]) assert (in_frame && (c_end == 2'd1));
        if (inside && since[1]) assert (in_frame && c_end[1] && events[4]);
        if (inside && since[2]) assert (!in_frame && events[0] && events[4]);
        // The unit takes the line only at the start of a bit, after ten quiet ones.
        if (was && line_drive && !drove) assert ((ones >= 4'd10) && tick && !line_out[0]);
        // The level changes only at the start of a bit.
        if (was && line_drive && drove && (line_out[0] != out_was)) assert (tick);
        if (tstate == TArm) assert (!line_drive && (tones == 3'd0) && cur_bit && (tbit == 5'd5) && !(armed && tshift[7]));
        if (tx_busy && (tstate != TArm)) assert (line_drive);
        assert ((tstate != TPre) && (tstate != TSync) && (tstate != THead));
        if (rx_off) assert (!in_frame);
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
    s["reset.v"] = edit(s["reset.v"], "assign clean_n = clocked[1];", "assign clean_n = rst_n;")      # see `reset`
    return {n: plain(t, aw) for n, t in s.items()} | {"sram.v": MACRO}


def channel():
    files = parts()
    files["frame_unit.v"] = add(files["frame_unit.v"], "    wire [4:0] rx_whole = rx_end - rx_rd;")
    files["channel.v"] = add(files["channel.v"], START + """
    // Values from inside the frame unit
    (* hierconn *) wire \\frame.tx_hold ;
    (* hierconn *) wire [4:0] \\frame.rx_used ;
    (* hierconn *) wire [4:0] \\frame.rx_whole ;
    (* hierconn *) wire [4:0] \\frame.tx_rd ;
    (* hierconn *) wire [4:0] \\frame.tx_base ;
    wire held = \\frame.tx_hold ;
    wire [4:0] rx_used_here = \\frame.rx_used ;
    wire [4:0] rx_whole_here = \\frame.rx_whole ;
    // Decoded again from the instruction word, with the meanings of the contract
    wire go = engine_rst_n && ena && instruction_valid && (state == 2'b00);
    wire open = load_mode || live;                      // the loader has this channel
""" + WORDS + """
    wire is_move = go && move_word_ok;
    wire taking = is_move && is_take, giving = is_move && is_give, marking = is_move && is_mark;
    wire tx_there = unit_events[5] ? 1'b0 : more_events[2];
    wire rx_there = (rx_count != 0) && !host_pop;
    wire took = taking && (w[9] || (w[8] ? rx_there : tx_there));
    wire gave = giving && (w[10] ? peer_ok : give_ok);
    wire [7:0] got = w[9] ? rx_result : w[8] ? rx_front[7:0] : queue_byte;
    wire [63:0] sources = {tx_payload_alt, clocks, tx_payload, sampled_inputs, w[7:0], rx_result};
    wire [7:0] put = sources[{w[9], w[23:22], 3'b000} +: 8];
    wire loader = open && write_here && load_register;
    reg [7:0] tx0 = 8'd0, tx1 = 8'd0;
    reg [3:0] f = 4'd0;
    reg h3 = 1'b0, odd = 1'b0, check = 1'b0, on = 1'b0;
    reg [7:0] target = 8'd0, pc_was = 8'd0;
    reg jumped = 1'b0, waited = 1'b0;
    reg [4:0] rx_was = 5'd0;
    reg rx_same = 1'b0, rx_more = 1'b0, rx_less = 1'b0, tx_less = 1'b0, tx_same = 1'b0;
    reg [4:0] tx_was = 5'd0;
    reg [9:0] front_is = 10'd0;
    reg front_known = 1'b0;
    wire failed = (taking && !took) || (giving && !gave);
    wire waits = is_take ? w[11] : w[8];
    always @(posedge clk) begin
        on <= engine_rst_n; check <= is_move; jumped <= failed && !waits; waited <= failed && waits;
        target <= w[19:12]; pc_was <= pc;
        if (!rst_n) begin tx0 <= 8'd0; tx1 <= 8'd0; end
        else if (ena) begin
            if (loader && (load_address == 5'd1)) tx0 <= load_data;
            else if (took && w[25]) tx0 <= got;
            if (loader && (load_address == 5'd4)) tx1 <= load_data;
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
        if (marking) assert (move_ok);
        if (check && on && engine_rst_n) assert (state == 2'b00);
        if (check && on && jumped) assert ((pc == target) && (state == 2'b00));
        if (check && on && waited) assert ((pc == pc_was) && (state == 2'b00));
        assert (peer_give == (giving && w[10]));
        if (peer_give) assert ((peer_byte == put) && (peer_last == w[11]));
        assert (held || (\\frame.tx_rd == \\frame.tx_base ));
        assert ((rx_used_here <= 16) && (rx_count <= rx_whole_here) && (rx_whole_here <= rx_used_here));
        if (rx_more) assert (rx_count != 0);
        if (front_known) assert ((rx_count == 1) && (rx_front == front_is));
        if (rx_less) assert (rx_count == rx_was - 5'd1);
        if (rx_same) assert (rx_count == rx_was);
        if (tx_less) assert (tx_count == tx_was - 5'd1);
        if (tx_same) assert (tx_count == tx_was);
        // Pins: the unit's while it drives, else the program's.
        assert (pin_oe == {gpio_oe[7:2], gpio_oe[1] || unit1, gpio_oe[0] || unit0});
        assert (pin_out == {gpio_value[7:2], unit1 ? line_out[1] : gpio_value[1], unit0 ? line_out[0] : gpio_value[0]});
        // A channel that is open for loading or has no program does nothing and drives nothing, and both of its
        // queues are empty. All its events are false, but for the one that says that nothing arrived.
        assert (engine_rst_n == (rst_n && ready && !open));
        if (!engine_rst_n) assert (!take && !give && !frame_op && !peer_give && !from_peer_ok);
        if (!on) assert ((pin_oe == 8'd0) && (pc == 8'd0) && (state == 2'b00) && (rx_count == 0) && (tx_count == 0) &&
                         (events[21:0] == {peer_flag, 21'h000100}) && (events[31:23] == 9'd0) && !tx_lost);
        // Reads have their own address, whatever the loader writes.
        if (byte_address == 5'd0) assert (register_out == (live ? program_data_out : 8'd0));
        if (byte_address == 5'd1) assert (register_out == tx_payload);
        if (byte_address == 5'd2) assert (register_out == rx_result);
        if (byte_address == 5'd4) assert (register_out == tx_payload_alt);
        if (byte_address == 5'd5) assert (register_out == {3'd0, program_bank});
        if (byte_address == 5'd6) assert (register_out == pc);
        if (byte_address == 5'd7) assert (register_out == 8'h24);
        if (byte_address == 5'd8) assert (register_out == cfg_top);
        if (byte_address == 5'd9) assert (register_out == {load_error, ready, live, odd, f});
        if (byte_address == 5'd10) assert (register_out == {rx_count, rx_front[8], rx_front[9], unit_events[10]});
        if (byte_address == 5'd11) assert (register_out == {tx_count, h3, unit_events[11], unit_events[9]});
        if (byte_address == 5'd12) assert (register_out == unit_events[7:0]);
        if (byte_address == 5'd13) assert (register_out == unit_events[15:8]);
        if (byte_address == 5'd15) assert (register_out == {tx_lost, 2'd0, tx_count});
        if (byte_address[4]) assert (register_out == rx_front[7:0]);
        assert (loader_out == ((load_register && (byte_address != 5'd0)) ? register_out : program_data_out));
        assert (summary == {state[1] || live, tx_count <= 8, rx_count != 0}); assert (status_out == {state, ready, pc[4:0]});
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
# The host side once more, from the contract. `pick`, `open_*` and `place` are the choice, the channels that are
# open for live loading, and the place of the next loaded byte. `put` is any byte for the loader, in either mode.
HOST = START + """
    reg [23:0] seen = 24'd0;                            // the last three samples, the oldest on top
    reg n_was = 1'b0, c_was = 1'b0, p_was = 1'b0, second = 1'b0, ends = 1'b0, marked = 1'b0;
    reg [3:0] low = 4'd0;
    reg pick = 1'b0, open_a = 1'b0, open_b = 1'b0;
    reg [5:0] place = 6'd0;
    wire [7:0] v = seen[23:16];
    wire twice = v == seen[15:8];
    wire is_nibble = twice && (v[7:5] == 3'd1) && (v[4] != n_was);
    wire is_command = twice && (v[7:5] == 3'd2) && (v[4] != c_was);
    wire is_pop = twice && (v[7:4] == 4'd7) && (v[3] != p_was);
    wire is_byte = is_nibble && second;
    wire open_here = pick ? open_b : open_a;
    wire put = load_mode ? ui_in[6] : (is_byte && !marked && open_here);
    wire [5:0] to = load_mode ? ui_in[5:0] : place;
    wire [7:0] value_live = {v[3:0], low};
    wire [7:0] value = load_mode ? uio_in : value_live;
    always @(posedge clk) begin
        if (!rst_n || load_mode) begin
            // Load mode closes both channels and forgets everything but the choice.
            seen <= 24'd0; {n_was, c_was, p_was, second, ends, marked, open_a, open_b} <= 8'd0;
            low <= 4'd0; place <= 6'd0;
        end else if (ena) begin
            seen <= {seen[15:0], ui_in};
            if (is_nibble) begin
                n_was <= v[4]; second <= !second;
                if (!second) low <= v[3:0]; else begin ends <= 1'b0; marked <= 1'b0; end
            end
            if (is_byte && open_here) place <= marked ? value[5:0] : place[5] ? place : {1'b0, place[4:0] + 5'd1};
            if (is_command) begin
                c_was <= v[4];
                case (v[3:0])
                    4'd1: ends <= 1'b1;
                    4'd2: marked <= 1'b1;
                    4'd6, 4'd9, 4'd10, 4'd13: {second, ends, marked} <= 3'd0;
                    default: ;
                endcase
                // One channel at a time, but 15 starts every open one. To a running channel it does nothing.
                if ((v[3:0] == 4'd13) && !pick) open_a <= 1'b1;
                if ((v[3:0] == 4'd13) && pick) open_b <= 1'b1;
                if ((v[3:0] == 4'd15) || ((v[3:0] == 4'd14) && !pick)) open_a <= 1'b0;
                if ((v[3:0] == 4'd15) || ((v[3:0] == 4'd14) && pick)) open_b <= 1'b0;
            end
            if (is_pop) p_was <= v[3];
        end
        if (!rst_n) pick <= 1'b0;
        else if (ena && load_mode && (ui_in[6:0] == 7'h6e)) pick <= uio_in[0];
        else if (ena && !load_mode && is_command && ((v[3:0] == 4'd9) || (v[3:0] == 4'd10))) pick <= v[1];
    end
"""


def merge():
    files = parts(2)
    names = [("pin_in", "[7:0]"), ("events", "[31:0]"), ("frame.peer_give", ""), ("frame.pushed", "[8:0]"), ("host_push", ""),
             ("host_pop", ""), ("host_command", ""), ("write_here", ""), ("engine_rst_n", ""), ("clocks", "[23:0]")]
    wires = "\n".join(f"    (* hierconn *) wire {w} \\{c}{n} ;" for c in ("a.", "two.b.") for n, w in names)
    files["project.v"] = add(files["project.v"], HOST + wires + """
    integer i, j;
    reg stopped_a = 1'b0, stopped_b = 1'b0, was_loading = 1'b0;
    reg [23:0] count = 24'd0;                           // clocks since reset
    always @(posedge clk) begin
        stopped_a <= !rst_n || load_mode || !ready_a || open_a; stopped_b <= !rst_n || load_mode || !ready_b || open_b;
        was_loading <= load_mode; count <= !rst_n ? 24'd0 : count + {23'd0, ena};
    end
    always @* if (started) begin
        // What the host asks for reaches the chosen channel and nothing else.
        assert ((host_c == v) && (host_b == seen[15:8]) && (host_a == seen[7:0]) && (chosen_b == pick));
        assert ((nibble_seen == n_was) && (command_seen == c_was) && (pop_seen == p_was) && (nibble_high == second));
        assert ((next_last == ends) && (next_alt == marked) && (low_nibble == low));
        assert ((live_a == open_a) && (live_b == open_b) && (live_address == place));
        if (was_loading) assert (!live_a && !live_b);
        assert (\\a.host_command == (is_command && !pick)); assert (\\two.b.host_command == (is_command && pick));
        assert (\\a.host_push == (is_byte && !pick && !open_a)); assert (\\two.b.host_push == (is_byte && pick && !open_b));
        assert (\\a.host_pop == (is_pop && !pick)); assert (\\two.b.host_pop == (is_pop && pick));
        // A byte for the loader reaches the chosen channel only, with its place.
        assert (\\a.write_here == (put && !pick)); assert (\\two.b.write_here == (put && pick));
        assert ({any_register, any_address} == to); assert (any_data == value);
        // Who runs: a program, no load mode, not open. So two open channels start in one clock.
        assert (\\a.engine_rst_n == (rst_n && ready_a && !load_mode && !open_a));
        assert (\\two.b.engine_rst_n == (rst_n && ready_b && !load_mode && !open_b));
        assert ((\\a.clocks == count) && (\\two.b.clocks == count));
        if (stopped_a) assert (a_oe == 8'd0);
        if (stopped_b) assert (b_oe == 8'd0);
        // What passes between the channels
        assert ((\\a.frame.peer_give == b_give) && (\\two.b.frame.peer_give == a_give));
        if (b_give) assert (\\a.frame.pushed == {b_last, b_byte});
        if (a_give) assert (\\two.b.frame.pushed == {a_last, a_byte});
        assert ((\\a.events [21] == b_flag) && (\\two.b.events [21] == a_flag));
        assert ((\\a.events [22] == b_ok) && (\\two.b.events [22] == a_ok));
        if (!ready_b || open_b) assert (!b_ok); if (!ready_a || open_a) assert (!a_ok);
        // Reads: the chosen channel, or both in one byte
        if (!load_mode && (ui_in[6:0] == 7'h6E))
            assert (uo_out == {pick, ready_b, status_b[7] || open_b, summary_b[1:0], status_a[7] || open_a, summary_a[1:0]});
        if (!load_mode && (ui_in[6:5] != 2'b11)) assert (uo_out == (pick ? status_b : status_a));
        if (!load_mode && (ui_in[6:4] == 3'b110) && (ui_in[3:0] != 4'd14)) assert (uo_out == (pick ? register_b : register_a));
        if (load_mode && (ui_in[5:0] == 6'h2E)) assert (uio_out == {pick, ready_b, summary_b, summary_a});
        if (load_mode && (ui_in[5:0] != 6'h2E)) assert (uio_out == (pick ? loader_b : loader_a));
    end
    // Package pins: channel A wins, channel B is turned by four.
    always @* begin i = 0; j = 0; if (started) for (i = 0; i < 8; i = i + 1) begin
        j = (i + 4) % 8;
        assert (\\a.pin_in [i] == uio_in[i]); assert (\\two.b.pin_in [j] == uio_in[i]);
        if (!rst_n) assert (!uio_oe[i]);
        else if (load_mode) assert (uio_oe[i] == !ui_in[6]);
        else begin
            assert (uio_oe[i] == (a_oe[i] || b_oe[j]));
            if (a_oe[i]) assert (uio_out[i] == a_out[i]);
            else if (b_oe[j]) assert (uio_out[i] == b_out[j]);
        end
    end end
""")
    files["frame_unit.v"] = add(files["frame_unit.v"], "    wire [8:0] pushed = {peer_last, peer_byte};")
    return files


# One word of the memory, chosen freely, is real. A read of any other word gives any value.
ONE_WORD = edit(edit(MACRO, "    assign A_DOUT = any_word;", """    (* anyconst *) reg [7:0] row;
    reg [31:0] word, out;
    always @(posedge A_CLK) begin
        if (A_MEN && A_WEN && (A_ADDR == row)) word <= (word & ~A_BM) | (A_DIN & A_BM);
        out <= (A_MEN && A_REN && !A_WEN && (A_ADDR == row)) ? word : any_word;
    end
    assign A_DOUT = out;"""), "the store may hold any program", "what other words hold")


def live():
    """What one channel must hold, from the host's bytes and the loader rules of 0x23. A row is a word of the
    memory. Rows are written in order, each new one starts as zeros, and a refused byte blocks the store."""
    files = parts(2) | {"sram.v": ONE_WORD}
    inside = [("store.program_memory.row", "[7:0]"), ("store.program_memory.word", "[31:0]"), ("store.word_zero", "[31:0]"),
              ("store.initialized_count", "[7:0]"), ("store.load_error", ""), ("store.program_bank", "[4:0]"),
              ("store.program_length", "[7:0]"), ("store.read_address", "[7:0]"), ("store.read_lane", "[1:0]"),
              ("store.read_present", ""), ("store.program_memory.out", "[31:0]"), ("frame.chain", "[151:0]"),
              ("tx_payload", "[7:0]"), ("tx_payload_alt", "[7:0]"), ("instruction", "[31:0]"), ("instruction_valid", ""),
              ("engine_rst_n", ""), ("pc", "[7:0]")]
    one = """
    reg [31:0] word_X = 32'd0;
    reg [7:0] rows_X = 8'd0, length_X = 8'd0, tx0_X = 8'd0, tx1_X = 8'd0;
    reg [4:0] bank_X = 5'd0;
    reg bad_X = 1'b0, has_X = 1'b0, new0_X = 1'b0, new1_X = 1'b0, ran_X = 1'b0;
    reg [151:0] chain_X = 152'd0;
    reg [10:0] looked_X = 11'd0;
    wire put_X = ena && put && (pick == NUMBER);
    wire [7:0] row_X = {bank_X, to[4:2]};
    always @(posedge clk) begin
        ran_X <= \\C.engine_rst_n ;
        // The place of the last clock, if nothing was written there
        looked_X <= {rst_n && (load_mode || open_X) && !to[5] && !put_X, bank_X, to[4:0]};
        if (!rst_n) begin
            rows_X <= 8'd0; length_X <= 8'd0; bank_X <= 5'd0; bad_X <= 1'b0; has_X <= 1'b0; chain_X <= 152'd0;
            tx0_X <= 8'd0; tx1_X <= 8'd0; new0_X <= 1'b1; new1_X <= 1'b1;
        end else begin
            if (\\C.engine_rst_n ) begin new0_X <= 1'b0; new1_X <= 1'b0; end
            // Mark 2 to a channel that is not open sets TX1, also if it has no program.
            if (ena && is_byte && marked && !open_X && (pick == NUMBER)) tx1_X <= value_live;
            if (put_X && to[5]) case (to[4:0])
                5'd0: if (!bad_X) begin
                    bank_X <= 5'd0; bad_X <= (value == 8'd0) || (value > rows_X); has_X <= (value != 8'd0) && (value <= rows_X);
                    length_X <= (value > rows_X) ? 8'd0 : value;
                end
                5'd5: begin bank_X <= (value < 32) ? value[4:0] : 5'd0; bad_X <= value > 31; has_X <= 1'b0; length_X <= 8'd0; end
                5'd1: begin tx0_X <= value; new0_X <= 1'b1; end
                5'd4: begin tx1_X <= value; new1_X <= 1'b1; end
                5'd8: chain_X <= {chain_X[143:0], value};
                default: ;
            endcase
            else if (put_X && !bad_X) begin
                has_X <= 1'b0;
                if (row_X < rows_X) begin if (row_X == \\C.store.program_memory.row ) word_X[{to[1:0], 3'd0} +: 8] <= value; end
                else if ((row_X == rows_X) && (rows_X != 8'd255)) begin
                    rows_X <= rows_X + 8'd1;
                    if (row_X == \\C.store.program_memory.row ) word_X <= {24'd0, value} << {to[1:0], 3'd0};
                end else begin bad_X <= 1'b1; bank_X <= 5'd0; length_X <= 8'd0; end
            end
        end
    end
    wire [7:0] at_X = \\C.store.program_memory.row ;     // the chosen row
    always @* if (started) begin
        assert ((\\C.store.initialized_count == rows_X) && (\\C.store.load_error == bad_X));
        assert ((\\C.store.program_bank == bank_X) && (\\C.store.program_length == length_X) && (ready_X == has_X));
        assert (\\C.frame.chain == chain_X);
        if (new0_X) assert (\\C.tx_payload == tx0_X );
        if (new1_X) assert (\\C.tx_payload_alt == tx1_X );
        // The memory holds what the host wrote, and nothing else ever changes it.
        if (at_X < rows_X) assert (\\C.store.program_memory.word == word_X);
        if ((at_X == 8'd0) || (rows_X == 8'd0)) assert (\\C.store.word_zero == ((rows_X != 8'd0) ? word_X : 32'd0));
        if (\\C.store.read_present && (\\C.store.read_address == at_X)) assert (\\C.store.program_memory.out == word_X);
        if (\\C.store.read_present ) assert (\\C.store.read_address < rows_X);
        // The program that runs is that program, and it never waits for a word.
        if (bad_X) assert (!has_X && (length_X == 8'd0));
        assert (length_X <= rows_X);
        if (ran_X) assert ((\\C.store.read_address == \\C.pc ) && (\\C.store.read_present == (\\C.pc < rows_X)));
        else if (\\C.engine_rst_n ) assert (\\C.pc == 8'd0);
        if (\\C.engine_rst_n ) assert (\\C.instruction_valid == (\\C.pc < length_X));
        if (\\C.instruction_valid && (\\C.pc == at_X)) assert (\\C.instruction == word_X);
        // Selector 0 shows the byte at the place, one clock after the place was set.
        if (looked_X[10]) begin
            assert ((\\C.store.read_address == looked_X[9:2]) && (\\C.store.read_lane == looked_X[1:0]));
            assert (\\C.store.read_present == (looked_X[9:2] < rows_X));
            if (!load_mode && (ui_in[6:0] == 7'h60) && (pick == NUMBER) && open_X && !place[5]) begin
                if (looked_X[9:2] >= rows_X) assert (uo_out == 8'd0);
                else if (looked_X[9:2] == at_X) assert (uo_out == word_X[{looked_X[1:0], 3'd0} +: 8]);
            end
        end
    end
"""
    body = HOST
    for letter, path, number in (("a", "a.", "1'b0"), ("b", "two.b.", "1'b1")):
        body += "\n".join(f"    (* hierconn *) wire {w} \\{path}{n} ;" for n, w in inside)
        body += re.sub(r"_X\b", "_" + letter, one).replace("\\C.", "\\" + path).replace("NUMBER", number)
    body += """
    always @* if (started) begin
        assert ((host_c == v) && (host_b == seen[15:8]) && (host_a == seen[7:0]) && (chosen_b == pick));
        assert ((nibble_seen == n_was) && (command_seen == c_was) && (nibble_high == second));
        assert ((next_alt == marked) && (low_nibble == low));
        assert ((live_a == open_a) && (live_b == open_b) && (live_address == place));
    end
"""
    files["project.v"] = add(files["project.v"], body)
    return files


MODULES = {"a.": "channel.v", "a.store.": "m1_program_store.v", "a.engine.": "m1_engine.v",
           "a.data_store.": "m1_data_store.v", "a.input_sync.": "m1_input_sync.v", "a.frame.": "frame_unit.v"}
READ_PORT = "read_address read_lane read_present".split()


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


def pair(me, x, y):
    """Two whole chips, each with its own host, on the same package pins. x is the letter of the channel `me`, y of
    the other one. The two hosts do the same to `me`: the same bytes, pops, commands and loaded bytes in the same
    clocks. They may do anything to the other channel, which runs any two programs: choose it, open it, load it,
    start it with 14, or with 15 while `me` runs. Load mode stops both channels, so both hosts enter it together.
    Then every register and every pin of `me` is the same in both chips on every clock.

    One thing of `me` is shared: the read port of its store follows the loader's address. It is left out where it
    has no effect. `read_lane` only picks the byte that a host read shows. The address and its valid bit are
    compared from the first clock after `me` was open or in load mode; until then word zero has its own register."""
    files = parts(2)
    kept = [("", "clocks", "[23:0]"), ("", "live_" + x, "")]
    kept += [(k.replace("a.", me, 1), n, w) for k, f in MODULES.items() for n, w in registers(files[f]) if n not in READ_PORT]
    memory = [(me + "frame.", "tx_all", "[35:0]"), (me + "frame.", "rx_all", "[39:0]")]
    port = [(me + "store.", "read_address", "[7:0]"), (me + "store.", "read_present", "")]
    half = [(me + "input_sync.", "half_fall", "[1:0]")]
    pins = [("", x + "_out", "[7:0]"), ("", x + "_oe", "[7:0]"), (me, "instruction", "[31:0]"), (me, "instruction_valid", "")]
    told = [(me, n, "") for n in ("host_push", "host_pop", "host_command", "write_here")]
    byte = [(me, "host_alt", ""), (me, "host_last", ""), (me, "host_byte", "[7:0]")]
    load = [(me, "load_register", ""), (me, "load_address", "[4:0]"), (me, "load_data", "[7:0]")]
    more = [(me, "command", "[3:0]"), ("", "command_new", ""), ("", "command", "[3:0]"), (me + "store.program_memory.", "any_word", "[31:0]"),
            ("", y + "_give", ""), ("", y + "_oe", "[7:0]")]
    files["frame_unit.v"] = joined(files["frame_unit.v"])

    def each(what, names, when=""):
        return "\n".join(f"        {when}{what} (\\one.{p}{n} == \\two.{p}{n} );" for p, n, _ in names)
    wires = "\n".join(f"    (* hierconn *) wire {w} \\{c}.{p}{n} ;"
                      for p, n, w in kept + memory + port + half + pins + told + byte + load + more for c in ("one", "two"))
    copies = "\n".join(f"    wire [7:0] uo_{c}, out_{c}, oe_{c};\n    {CHIP} {c} (.ui_in(ui_{c}), .uo_out(uo_{c}), .uio_in(uio_in), "
                       f".uio_out(out_{c}), .uio_oe(oe_{c}), .ena(ena), .clk(clk), .rst_n(rst_n));" for c in ("one", "two"))
    files["top.sv"] = f"""module top (input wire clk, input wire rst_n, input wire ena, input wire [7:0] ui_one,
            input wire [7:0] ui_two, input wire [7:0] uio_in);
{copies}
{wires}
    reg [1:0] n = 2'd0;
    always @(posedge clk) if (n != 2'd2) n <= n + 2'd1;
    wire [31:0] w = \\one.{me}instruction ;
    // `me` was neither open nor in load mode in the last clock
    reg ran = 1'b0;
    always @(posedge clk) ran <= rst_n && !ui_one[7] && !\\one.live_{x} ;
    // The package pins that this channel drives alone
    wire [7:0] oe = \\one.{x}_oe , out = \\one.{x}_out ;
    wire [7:0] mine = {"oe" if x == "a" else "{oe[3:0], oe[7:4]} & ~(" + chr(92) + "one.a_oe | " + chr(92) + "two.a_oe )"};
    wire [7:0] level = {"out" if x == "a" else "{out[3:0], out[7:4]}"};
    always @* begin
        if (n != 2'd2) assume (!rst_n);
        assume (ui_one[7] == ui_two[7]);
        // The same actions for `me`
{each("assume", told)}
{each("assume", byte, f"if (\\one.{me}host_push ) ")}
{each("assume", load, f"if (\\one.{me}write_here ) ")}
        if (\\one.{me}host_command ) assume (\\one.command == \\two.command );
        if (\\one.live_{x} ) assume ((\\one.command_new && (\\one.command == 4'd15)) == (\\two.command_new && (\\two.command == 4'd15)));
        // The other channel gives nothing. This one gives it nothing and does not look at events 21 and 22.
        assume (!\\one.{y}_give && !\\two.{y}_give );
        assume (!((w[31:27] == 5'b10001) && (w[21:20] == 2'b10) && w[24] && w[10]));
        assume (!((w[31:27] == 5'b10001) && (w[21:20] == 2'b11) && ((w[26:23] == 4'd5) || (w[26:23] == 4'd6))));
        // The same word at the same address, and the same outside level at the falling edge
        if (\\one.{me}store.read_address == \\two.{me}store.read_address )
            assume (\\one.{me}store.program_memory.any_word == \\two.{me}store.program_memory.any_word );
{each("assume", half)}
        // Both chips come out of reset with the same unknown bytes in their queues.
        if (n == 2'd1) begin
{each("assume", memory)}
        end
    end
    always @* if (n != 2'd0) begin
{each("assert", kept + memory + pins)}
        if (ran) begin
{each("assert", port)}
        end else if (\\one.{me}engine_rst_n ) assert (\\one.{me}engine.pc == 8'd0);
        assert ((\\one.{me}engine.wait_pin != 6'd53) && (\\one.{me}engine.wait_pin != 6'd54));
        if (!rst_n) assert ((oe_one == 8'd0) && (oe_two == 8'd0));
        else if (!ui_one[7]) begin
            assert (((oe_one & mine) == mine) && ((oe_two & mine) == mine));
            assert (((out_one & mine) == (level & mine)) && ((out_two & mine) == (level & mine)));
        end
    end
endmodule
"""
    wires = f"    (* hierconn *) wire \\one.{me}engine_rst_n ;\n"
    files["top.sv"] = edit(files["top.sv"], "    reg [1:0] n = 2'd0;\n", wires + "    reg [1:0] n = 2'd0;\n")
    return files


def alone_a(): return pair("a.", "a", "b")
def alone_b(): return pair("two.b.", "b", "a")


def reset():
    """The clock and rst_n change when they like, but never both in one step."""
    return {"reset.v": source("reset.v"), "top.sv": """module top (input wire clk, input wire rst_n);
    (* gclk *) reg step;
    wire clean_n;
    clean_reset dut (.clk(clk), .rst_n(rst_n), .clean_n(clean_n));
    (* hierconn *) wire [1:0] \\dut.clocked ;
    reg known = 1'b0, clk_was, rst_was;
    reg [1:0] rises = 2'd0;                             // of the clock, since rst_n was low
    wire rise = clk && !clk_was;
    wire [1:0] now = !rst_n ? 2'd0 : rises + {1'b0, rise && (rises != 2'd2)};
    wire seen = known || !rst_n;                        // rst_n was low once
    always @(posedge step) begin clk_was <= clk; rst_was <= rst_n; rises <= now; known <= seen; end
    always @* begin
        if (clk != clk_was) assume (rst_n == rst_was);
        assert (rises != 2'd3);
        if (seen) assert (\\dut.clocked == {now == 2'd2, now != 2'd0});
        if (seen) assert (clean_n == (rst_n && (now == 2'd2)));
    end
endmodule
"""}


TASKS = dict(reset=(reset, "top"), merge=(merge, CHIP), alone_a=(alone_a, "top"), alone_b=(alone_b, "top"), live=(live, CHIP),
             v1=(v1, "top"), engine=(engine, "top"), new=(new, "m1_engine"), store=(store, "top"), data=(data, "top"),
             serial=(serial, "top"), queues=(queues, "frame_unit"), can=(can, "frame_unit"), cutoff=(cutoff, "frame_unit"),
             channel=(channel, "channel"))


def moment(files, y):
    """The pair proofs are not empty: one host writes a program byte of the open channel y through the
    commands, in the other chip y is not open, and `me` drives a pin."""
    drives = "(oe_one != 8'd0)" if y == "b" else "(mine != 8'd0)"
    cell = "two.b." if y == "b" else "a."
    files["top.sv"] = add(files["top.sv"], f"""
    (* hierconn *) wire \\one.{cell}store.program_write ;
    (* hierconn *) wire \\one.live_{y} ;
    (* hierconn *) wire \\two.live_{y} ;
    always @* cover (\\one.{cell}store.program_write && !ui_one[7] && \\one.live_{y} && !\\two.live_{y} && {drives} && ran);
""")
    return files


REACH = dict(alone_a=lambda files: moment(files, "b"), alone_b=lambda files: moment(files, "a"))


def run(name, out, change=None, mode="prove", depth=3, trace=True):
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
vcd {'on' if trace else 'off'}
multiclock {'on' if name == 'reset' else 'off'}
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
    p.add_argument("--reach", action="store_true", help="show instead that the pair proofs are not empty; about five minutes each")
    a = p.parse_args()
    if a.reach:
        found = [run(n, a.out.resolve(), REACH[n], "cover", 14) for n in REACH]
        for r in found: print(*r, flush=True)
        raise SystemExit(any(r[1] != "PASS" for r in found))
    TASKS["queues"] = (lambda: queues(a.queue_bits), "frame_unit")
    out = a.out.resolve()
    with ThreadPoolExecutor(a.jobs) as pool:
        bad = False
        for r in pool.map(lambda n: run(n, out), a.tasks):
            print(*r, flush=True); bad |= r[1] != "PASS"
    raise SystemExit(bad)


if __name__ == "__main__":
    main()
