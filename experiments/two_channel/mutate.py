"""Break the two-channel chip on purpose, one fault at a time, and check that a proof or a test notices.

A fault counts as found only by a counterexample from reset (a proof task that ends in FAIL)
or by a failing test. A proof that merely stops going through is listed as unclear. The tests
are test_two_channel_moves.py, test_two_channel.py and the whole 0x23 suite on the new chip.
They run only when no proof has found the fault. Results are kept one file per fault, so a
stopped run goes on where it ended.
"""
import argparse
import functools
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from experiments.two_channel import chip, prove, rtl

ROOT = rtl.ROOT
F, C, T, E, D, S = ("frame_unit.v channel.v project.v m1_engine.v m1_data_store.v m1_input_sync.v").split()
# name, file, text, replacement. The engine and the data store are written by rtl.py.
CAN = [
    ("stuffing after six equal bits", F, "wire stuff_now = can ? (tones == 3'd5)", "wire stuff_now = can ? (tones == 3'd6)"),
    ("stuffed bit always zero", F, "stuff_now ? (can && !cur_bit)", "stuff_now ? 1'b0"),
    ("run of equal bits starts at zero", F, "(next_bit == cur_bit) ? tones + 3'd1 : 3'd1;", "(next_bit == cur_bit) ? tones + 3'd1 : 3'd0;"),
    ("CRC sent inverted", F, "wire crc_bit = can ? tcrc_a[0]", "wire crc_bit = can ? ~tcrc_a[0]"),
    ("low bit first", F, "wire data_bit = can ? tshift[7]", "wire data_bit = can ? tshift[0]"),
    ("filler bits sent", F, "(tbit == 5'd2) && data_bit;", "(tbit == 5'd2) && 1'b0;"),
    ("filler skipped in base frames", F, "(tbit == 5'd2) && data_bit;", "(tbit == 5'd2);"),
    ("start bit sent twice", F, "tbit <= 5'd5; tpre <= 3'd0;", "tbit <= 5'd4; tpre <= 3'd0;"),
    ("send after a short pause", F, "(quiet == 4'd11);\n    assign bus_lost", "(quiet >= 4'd3);\n    assign bus_lost"),
    ("send after ten idle bits", F, "(quiet == 4'd11);\n    assign bus_lost", "(quiet >= 4'd10);\n    assign bus_lost"),
    ("cannot join a start bit", F, "assign bus_start = hard_sync || ", "assign bus_start = "),
    ("lost arbitration ignored", F, "assign bus_lost = c_sample &&", "assign bus_lost = 1'b0 &&"),
    ("only a lost one lets go", F, "line_drive && (line_in[0] != cur_bit)", "line_drive && !line_in[0] && cur_bit"),
    ("lost arbitration not reported", F, "tstate <= TIdle; line_drive <= 1'b0; tx_under <= 1'b1;", "tstate <= TIdle; line_drive <= 1'b0;"),
    ("last bit driven one clock longer", F, "idle level\n                        tstate <= TIdle; line_drive <= 1'b0;", "idle level\n                        tstate <= TIdle;"),
    ("stuffed bit after the CRC missing", F, "if (stuff_now) begin          // a final", "if (stuff_now && !can) begin          // a final"),
    ("stuffed bit after the CRC has the wrong level", F, "line_out <= {cur_bit, !cur_bit}; end", "line_out <= {!cur_bit, cur_bit}; end"),
    ("CRC A starts at ones", F, "wire [31:0] init_a = can ? 32'd0 :", "wire [31:0] init_a ="),
    ("CRC B starts at ones", F, "wire [15:0] init_b = can ? 16'd0 :", "wire [15:0] init_b ="),
    ("waiting send survives a flush", F, "if (tx_cut || (!armed && tx_none)) begin", "if (!armed && tx_none) begin"),
    ("send with an empty queue waits for ever", F, "if (tx_cut || (!armed && tx_none)) begin", "if (tx_cut) begin"),
    ("bits sampled in the middle", F, "wire [11:0] spot = {4'd0, half} + quarter;", "wire [11:0] spot = {4'd0, half};"),
    ("no hard synchronization", F, "wire hard_sync = fall &&", "wire hard_sync = 1'b0 && fall &&"),
    ("sender follows its own edges", F, "wire own_edge = line_drive && !cur_bit;", "wire own_edge = 1'b0;"),
    ("late edges ignored", F, "wire late_edge = fall &&", "wire late_edge = 1'b0 && fall &&"),
    ("late edges correct without a limit", F, "(rcnt > quarter) ? rcnt + 12'd1 - quarter : 12'd1", "12'd1"),
    ("early edges ignored", F, "wire early = fall && (rcnt > spot);", "wire early = 1'b0;"),
    ("receiver keeps stuffed bits", F, "wire drop_bit = can ? in_frame && (rones == 3'd5)", "wire drop_bit = can ? 1'b0"),
    ("stuffing error ignored", F, "(can ? (raw == last_level) : raw)", "(can ? 1'b0 : raw)"),
    ("stuffing error does not end the frame", F, "(can && stuff_bad)};", "1'b0};"),
    ("frame starts after seven quiet bits", F, "wire bus_free = quiet >= 4'd10;", "wire bus_free = quiet >= 4'd7;"),
    ("extended frames read as base frames", F, "&& (rbit == 3'd2) && raw;", "&& (rbit == 3'd2) && 1'b0;"),
    ("length field above eight taken as it is", F, "rnext[3] ? 4'd8 : rnext[3:0]", "rnext[3:0]"),
    ("remote frame expects data", F, "(c_part == CHead) && !rnext[6] && (rnext[3:0]", "(c_part == CHead) && (rnext[3:0]"),
    ("received CRC one bit short", F, "c_left <= 4'd15;", "c_left <= 4'd14;"),
    ("last stuffed bit not awaited", F, "(c_last && (run_next != 3'd5))", "c_last"),
    ("CRC result taken after a byte", F, "can ? c_end[0] : byte_was", "byte_was"),
    ("start bit not counted for stuffing", F, "rshift <= 8'd0; rones <= 3'd1;", "rshift <= 8'd0; rones <= 3'd0;"),
    ("quiet after six bits", F, "line_drive, quiet >= 4'd7}", "line_drive, quiet >= 4'd6}"),
    ("sending event while waiting for the bus", F, "!tx_none, line_drive, quiet", "!tx_none, tx_busy, quiet"),
    ("filler skipped one byte late", F, "(tpre == 3'd2) && (tbit == 5'd2)", "(tpre == 3'd3) && (tbit == 5'd2)"),
    ("base header one byte short", F, "c_part <= CHead; c_left <= 4'd3;", "c_part <= CHead; c_left <= 4'd2;"),
    ("extended header one byte short", F, "c_long <= 1'b1; c_left <= 4'd4;", "c_long <= 1'b1; c_left <= 4'd3;"),
    ("filler bits received as ones", F, "rshift <= {rnext[3:0], 4'd0};", "rshift <= {rnext[3:0], 4'hf};"),
    ("a long quiet time wraps", F, "(quiet == 4'd11) ? 4'd11 : quiet + 4'd1;", "quiet + 4'd1;"),
    ("both pins driven", C, "one_wire ? 2'b01 : 2'b11", "2'b11"),
]
QUEUES = [
    ("take from an empty queue", F, "assign take_tx_ok = !tx_none && !tx_busy;", "assign take_tx_ok = !tx_busy;"),
    ("take while sending", F, "assign take_tx_ok = !tx_none && !tx_busy;", "assign take_tx_ok = !tx_none;"),
    ("take in the clock of a host read", F, "assign take_rx_ok = rx_any && !host_pop;", "assign take_rx_ok = rx_any;"),
    ("give in the clock of a host write", F, "run && !tx_full && !host_push;", "run && !tx_full;"),
    ("a channel without a program takes bytes", F, "run && !tx_full && !host_push;", "!tx_full && !host_push;"),
    ("a full queue takes bytes", F, "run && !tx_full && !host_push;", "run && !host_push;"),
    ("end mark from the other channel lost", F, "wire push_last = host_push ? host_last : peer_last;", "wire push_last = host_last;"),
    ("host byte in place of the other channel's", F, "wire [7:0] push_byte = host_push ? host_byte : peer_byte;", "wire [7:0] push_byte = host_byte;"),
    ("nothing passes between the channels", F, "wire tx_push = (host_push || peer_give) &&", "wire tx_push = host_push &&"),
    ("transmit queue one byte too long", F, "wire tx_full = (tx_wr - tx_base) == Depth;", "wire tx_full = (tx_wr - tx_base) == Depth + One;"),
    ("receive queue overwrites", F, "wire rx_full = ended ?", "wire rx_full = 1'b0 && ended ?"),
    ("end mark of a take from the receive queue lost", F, "        else if (ena && take_rx && take_rx_ok) took_last <= rx_front[8];\n", ""),
    ("a failed take changes the end mark", F, "else if (ena && take_tx && take_tx_ok) took_last", "else if (ena && take_tx) took_last"),
    ("given byte not visible", F, "if (rx_stream || put_give) rx_ok", "if (rx_stream) rx_ok"),
    ("a give uses the last place", F, "(in_frame ? (rx_used < Depth - One) : (rx_used != Depth))", "(rx_used != Depth)"),
    ("a give hides a received byte", F, "assign give_ok = !rx_offer &&", "assign give_ok ="),
    ("given byte loses its mark", F, "{1'b0, give_last, give_byte}", "{1'b0, 1'b0, give_byte}"),
    ("given byte marked bad", F, "{1'b0, give_last, give_byte}", "{give_last, give_last, give_byte}"),
    ("half full one byte late", F, "rx_used >= (Depth >> 1)", "rx_used > (Depth >> 1)"),
    ("event 18 sees only whole frames", F, "took_last, !tx_none,", "took_last, tx_frames != 0,"),
    ("frames from the other channel not counted", F, "((tx_push && push_last) ? One", "((tx_push && host_push && host_last) ? One"),
    ("a take gives no room back", F, "end else if (tx_take) tx_base", "end else if (unit_take) tx_base"),
    ("receiver cannot be turned off", F, "wire muted = (tx_busy && !split_pins) || rx_off;", "wire muted = tx_busy && !split_pins;"),
    ("CAN and receiver bits swapped", F, "wire can    = chain[0];", "wire can    = chain[1];"),
    ("a take reads the wrong queue", F, "assign take_byte = take_rx ? rx_front[7:0] : tx_front[7:0];", "assign take_byte = tx_front[7:0];"),
    ("a take leaves the received byte", F, "if ((host_pop || take_rx) && rx_any)", "if (host_pop && rx_any)"),
    ("bytes of an unfinished frame can be taken", F, "wire rx_any = rx_ok != rx_rd;", "wire rx_any = rx_wr != rx_rd;"),
    ("an empty queue shows an old byte", F, "assign rx_front = !rx_any ? 10'd0 :", "assign rx_front = 1'b0 ? 10'd0 :"),
    ("eight bytes wait means nine", F, "(tx_count >= 8)", "(tx_count >= 9)"),
]
LEGACY = [
    ("partial byte accepted", F, "wire odd_bits = !manchester &&", "wire odd_bits = 1'b0 &&"),
    ("overflow hidden from the CRC event", F, "good_a_held && !rx_lost, in_frame", "good_a_held, in_frame"),
    ("overflow not marked bad", F, "rx_err || rx_lost || odd_bits", "rx_err || odd_bits"),
    ("emptying does not end a send", F, "wire tx_stop = tx_none || tx_cut;", "wire tx_stop = tx_none;"),
    ("late edge loses the byte", F, "m_quiet && !(m_bit && in_frame)", "m_quiet"),
    ("receiver hears itself", F, "(tx_busy && !split_pins) || rx_off", "rx_off"),
    ("resend starts one byte late", F, "if (op_tx_rewind) tx_rd <= tx_base;", "if (op_tx_rewind) tx_rd <= tx_base + One;"),
    ("commit forgets the count of sent frames", F, "op_tx_commit ? tx_sent : ", "op_tx_commit ? One : "),
    ("drop acts on streamed bytes", F, "if (op_rx_drop && !rx_stream)", "if (op_rx_drop)"),
    ("extra bits spoil the CRC", F, "can ? c_end[0] : byte_was", "can ? c_end[0] : bit_strobe"),
    ("edge age ignored", F, "(half_in != prev) ? 12'd32 : 12'd0", "12'd0"),
    ("falling edge sample late", S, "always @(negedge clk) half_fall", "always @(posedge clk) half_fall"),
]
CHANNEL = [
    ("take fills the wrong register", C, ".take_alt(word[26])", ".take_alt(word[25])"),
    ("copy reads the queue", C, "= word[9] ? rx_result : queue_byte;", "= queue_byte;"),
    ("copy needs a waiting byte", C, "move_take ? (word[9] || (word[8] ?", "move_take ? ((word[8] ?"),
    ("copy also removes a byte", C, "(word[9:8] == 2'b00)", "!word[8]"),
    ("take looks at the wrong queue", C, "word[8] ? take_rx_ok : take_tx_ok", "word[8] ? take_tx_ok : take_rx_ok"),
    ("give sends the wrong register", C, "sampled_inputs : tx_payload;", "sampled_inputs : tx_payload_alt;"),
    ("give sends outputs, not inputs", C, "(word[23:22] == 2'd2) ? sampled_inputs", "(word[23:22] == 2'd2) ? gpio_value"),
    ("give sends the last byte for a constant", C, "(word[23:22] == 2'd1) ? word[7:0]", "(word[23:22] == 2'd1) ? rx_result"),
    ("give reaches both channels", C, ".give(give && !word[10])", ".give(give)"),
    ("local give also reaches the other channel", C, "assign peer_give = give && word[10] && ena;", "assign peer_give = give && ena;"),
    ("give to the other channel looks at this queue", C, "word[10] ? peer_ok : give_ok", "give_ok"),
    ("parity counts moves that failed", C, "else if (move_op && move_ok) parity", "else if (move_op) parity"),
    ("parity ignores takes", C, "(^(move_take ? take_byte : give_byte))", "(!move_take && ^give_byte)"),
    ("every flag word clears the parity", C, "parity <= parity && !word[8];", "parity <= 1'b0;"),
    ("no flag word clears the parity", C, "parity <= parity && !word[8];", "parity <= parity;"),
    ("flags cannot be cleared", C, "(flags & ~word[3:0]) | word[7:4]", "flags | word[7:4]"),
    ("the other channel sees f4", C, "assign flag_out = flags[3];", "assign flag_out = flags[0];"),
    ("events 21 and 22 swapped", C, "host_flag3, peer_ok, peer_flag, more_events", "host_flag3, peer_flag, peer_ok, more_events"),
    ("host flag 3 cannot be cleared", C, "(command == 4'd12)) host_flag3", "(command == 4'd13)) host_flag3"),
    ("host flag 3 not shown", C, "{tx_shown, host_flag3,", "{tx_shown, 1'b0,"),
    ("receive count wraps", C, "(rx_count > 31) ? 5'd31 : rx_count[4:0]", "rx_count[4:0]"),
    ("transmit count wraps", C, "(tx_count > 31) ? 5'd31 : tx_count[4:0]", "tx_count[4:0]"),
    ("room ends one byte early", C, "tx_count <= ({1'b1", "tx_count < ({1'b1"),
    ("exact count not exact", C, "{{(7-AW){1'b0}}, tx_count}", "{3'd0, tx_shown}"),
    ("interface ID of the old chip", C, "8'h24", "8'h23"),
    ("the loader writes both channels", C, "wire write_here = load_write && chosen;", "wire write_here = load_write;"),
    ("a byte for TX1 is also queued", C, ".host_push(host_push && !host_alt)", ".host_push(host_push)"),
    ("loading does not reset the unit", C, ".run(engine_rst_n)", ".run(rst_n && ready)"),
    ("flags survive load mode", C, "if (!engine_rst_n) begin\n            flags", "if (!rst_n) begin\n            flags"),
    ("program pins win over the unit", C, "(gpio_value & ~unit_pins) | ({6'd0, line_out} & unit_pins)", "(gpio_value & gpio_oe) | ({6'd0, line_out} & unit_pins & ~gpio_oe)"),
]
TOP = [
    ("channel B hears pins unturned", T, ".pin_in({uio_in[3:0], uio_in[7:4]})", ".pin_in(uio_in)"),
    ("channel B enables pins unturned", T, "{b_oe[3:0], b_oe[7:4]}", "b_oe"),
    ("channel B wins", T, "wire [7:0] from_b = b_oe_here & ~a_oe;", "wire [7:0] from_b = b_oe_here;"),
    ("channel B cannot drive", T, "a_oe | b_oe_here;", "a_oe;"),
    ("a reset keeps the choice", T, "if (!rst_n) chosen_b <= 1'b0;\n        else if (ena) begin", "if (ena) begin"),
    ("the loader cannot choose", T, "chosen_b <= uio_in[0];", "chosen_b <= chosen_b;"),
    ("live choice does nothing", T, "(command == 4'd10)) chosen_b <= 1'b1;", "(command == 4'd10)) chosen_b <= 1'b0;"),
    ("a new choice keeps the marks", T, "(command == 4'd6) || (command == 4'd9) || (command == 4'd10)", "(command == 4'd6)"),
    ("the host needs two programs", T, "(ready_a || ready_b)", "(ready_a && ready_b)"),
    ("host bytes reach both queues", T, ".host_push(byte_new && !chosen_b)", ".host_push(byte_new)"),
    ("a read removes a byte from both", T, ".host_pop(pop_new && chosen_b)", ".host_pop(pop_new)"),
    ("commands reach both channels", T, ".host_command(command_new && !chosen_b)", ".host_command(command_new)"),
    ("B gets its own end mark", T, ".from_peer_last(a_last)", ".from_peer_last(b_last)"),
    ("B sees its own flag", T, ".peer_flag(a_flag)", ".peer_flag(b_flag)"),
    ("A sees its own room", T, ".peer_ok(b_ok)", ".peer_ok(a_ok)"),
    ("selector 14 not in run mode", T, "both_here ? both : chosen_b ? register_b", "chosen_b ? register_b"),
    ("selector 14 swaps the channels", T, "ready_b, summary_b, summary_a}", "ready_b, summary_a, summary_b}"),
    ("a new choice keeps half a byte", T, "next_last <= 1'b0; next_alt <= 1'b0; nibble_high <= 1'b0;\n                end", "next_last <= 1'b0; next_alt <= 1'b0;\n                end"),
    ("channel A cannot be chosen again", T, "(command == 4'd9)) chosen_b <= 1'b0;", "(command == 4'd9)) chosen_b <= chosen_b;"),
    ("the loader reads A only", T, "chosen_b ? loader_b : loader_a;", "loader_a;"),
    ("the host reads A only", T, "chosen_b ? register_b : register_a;", "register_a;"),
    ("A hears itself, not B", T, ".from_peer(b_give)", ".from_peer(a_give)"),
    ("status always of A", T, "chosen_b ? status_b : status_a;", "status_a;"),
]
ENGINE = [
    ("two takes in one word", E, "wire move_bad = ", "wire move_bad = 1'b0 && "),
    ("a word with two takes also moves", E, "move_word && !move_bad;", "move_word;"),
    ("a failed move does not jump", E, "else if (move_ok) advance_pc();", "else if (1'b1) advance_pc();"),
    ("moves while the chip is disabled", E, "wire frame_run = rst_n && ena &&", "wire frame_run = rst_n &&"),
    ("events above 15 alias at once", E, "wire [4:0] event_index = {instruction[21], ", "wire [4:0] event_index = {1'b0, "),
    ("events above 15 alias while waiting", E, "wait_pin_next = {1'b1, event_index};", "wait_pin_next = {2'b10, instruction[26:23]};"),
    ("events above 15 jump", E, "(instruction[20] && !instruction[21])", "(instruction[20])"),
    ("exact choice one clock early", E, "wait_left_next = {7'd0, instruction[7:0], 1'b1};", "wait_left_next = {7'd0, instruction[7:0], 1'b0};"),
    ("exact choice acts on the first match", E, "if (wait_left == 16'd1)\n                            abort_to((latched", "if ((wait_left == 16'd1) || (latched_input == wait_level))\n                            abort_to((latched"),
    ("exact choice swaps its targets", E, "(latched_input == wait_level) ? loop_start : wait_failure_pc", "(latched_input != wait_level) ? loop_start : wait_failure_pc"),
    ("exact choice reads another pin", E, "wait_pin_next = {3'b000, instruction[29:27]};\n                                    wait_level_next = instruction[26];\n                                    wait_timeout_skip_next = 1'b1;",
     "wait_pin_next = {4'b0000, instruction[28:27]};\n                                    wait_level_next = instruction[26];\n                                    wait_timeout_skip_next = 1'b1;"),
    ("a take fills both registers", D, "if (ena && take && take_alt)", "if (ena && take)"),
    ("a take beats a live write", D, "if (ena && live_alt)", "if (ena && live_alt && !(take && take_alt))"),
    ("a take while the chip is disabled", D, "if (ena && take && !take_alt)", "if (take && !take_alt)"),
]
MUTANTS = CAN + QUEUES + LEGACY + CHANNEL + TOP + ENGINE
PROOFS = {F: ["queues"], C: ["channel"], T: ["merge"], E: ["new", "engine"], D: ["data"], S: []}
DEPTH = dict(queues=11, new=7, channel=9, merge=4)      # deep enough for most counterexamples from reset
LIMIT = 300                                             # processor seconds for one test; the slowest needs about 40


def slug(name): return re.sub(r"\W+", "-", name)


class Limited(unittest.TestResult):
    """Stop at the first failure. A test that does not end is a failure too."""
    def __init__(self):
        super().__init__(); self.failfast = True

    def startTest(self, test):
        super().startTest(test); signal.setitimer(signal.ITIMER_VIRTUAL, LIMIT)

    def stopTest(self, test):
        signal.setitimer(signal.ITIMER_VIRTUAL, 0); super().stopTest(test)


def tests(can):
    """Test groups, the most likely one first."""
    import test_two_channel
    import test_two_channel_legacy as legacy
    import test_two_channel_moves
    load = unittest.defaultTestLoader
    first = load.loadTestsFromTestCase(test_two_channel_moves.CanUnit), load.loadTestsFromModule(test_two_channel)
    rest = (load.loadTestsFromModule(test_two_channel_moves), load.loadTestsFromTestCase(legacy.DeepB),
            load.loadTestsFromTestCase(legacy.ShortA))
    return first + rest if can else rest + first[1:]


def one(index, out):
    """Runs in its own process."""
    name, file, old, new = MUTANTS[index] if index >= 0 else ("unchanged design", F, "", "")
    good = rtl.sources
    assert index < 0 or good()[file].count(old) == 1, (name, good()[file].count(old))

    def bad(*a, **kw):
        s = good(*a, **kw)
        if index >= 0: s[file] = s[file].replace(old, new)
        return s
    rtl.sources = bad
    folder = out / slug(name)
    shutil.rmtree(folder, ignore_errors=True)
    found, unclear, why = [], [], []
    for task in prove.TASKS if index < 0 else ["can"] if index < len(CAN) and file == F else PROOFS[file]:
        status = prove.run(task, folder, depth=DEPTH.get(task, 3) if index >= 0 else 3)[1]
        if status == "FAIL": found.append(f"proof:{task}"); break          # a counterexample from reset
        if status != "PASS": unclear.append(f"proof:{task}:{status}")      # no verdict, not a find
    if not found:
        build = chip.build

        @functools.cache
        def compiled(channels=2, depth_bits=6):
            try: return build(channels, depth_bits, out=str(folder / "chips"))
            except subprocess.CalledProcessError as e:                     # a fault that does not compile is no fault
                print(e.stderr.decode()[-2000:], flush=True); os._exit(3)
        chip.build = compiled

        def late(*_): raise TimeoutError("the test does not end")
        signal.signal(signal.SIGVTALRM, late)
        sys.path.insert(0, str(ROOT / "test"))
        for group in tests(index < len(CAN)):
            result = Limited(); group.run(result)
            bad_ones = result.failures + result.errors
            found += [f"test:{getattr(t, 'test_case', t).id()}" for t, _ in bad_ones]
            # The kind of failure is kept, so that a fault of the machine cannot pass as a find.
            why += [(["?"] + re.findall(r"^\w[\w.]*(?:Error|Exception|Exit)\b.*", text, re.M))[-1][:200] for _, text in bad_ones]
            if found: break
    shutil.rmtree(folder, ignore_errors=True)
    (out / f"{slug(name)}.json").write_text(json.dumps(dict(name=name, file=file, found=found, why=why, unclear=unclear)))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--one", type=int)
    p.add_argument("--only", nargs="*", help="part of a fault's name")
    p.add_argument("--control", action="store_true", help="also check that the unchanged design passes everything")
    a = p.parse_args()
    out = a.out.resolve()
    if a.one is not None: return one(a.one, out)
    out.mkdir(parents=True, exist_ok=True)

    def launch(i):
        name = MUTANTS[i][0] if i >= 0 else "unchanged design"
        f = out / f"{slug(name)}.json"
        if not f.exists():
            log = subprocess.run([sys.executable, "-m", "experiments.two_channel.mutate", "--one", str(i), "--out", str(out)],
                                 cwd=ROOT, capture_output=True, text=True)
            if not f.exists(): (out / f"{slug(name)}.log").write_text(log.stdout + log.stderr)
        r = json.loads(f.read_text()) if f.exists() else dict(name=name, found=None, unclear=[])
        verdict = "FOUND " if r["found"] else "MISSED" if r["found"] == [] else "ERROR "
        print(f"{verdict} {name} {r['found']} {r['unclear']}\n", end="", flush=True)  # one write, two threads print
        return r
    if a.control:
        r = launch(-1)
        if r["found"] != [] or r["unclear"]: raise SystemExit("the unchanged design does not pass")
    chosen = [i for i, m in enumerate(MUTANTS) if not a.only or any(x in m[0] for x in a.only)]
    with ThreadPoolExecutor(a.jobs) as pool: rows = list(pool.map(launch, chosen))
    (out / "report.json").write_text(json.dumps(rows, indent=1) + "\n")
    alive = [r["name"] for r in rows if not r["found"]]
    print(len(rows) - len(alive), "of", len(rows), "found; not found:", alive)
    raise SystemExit(bool(alive))


if __name__ == "__main__":
    main()
