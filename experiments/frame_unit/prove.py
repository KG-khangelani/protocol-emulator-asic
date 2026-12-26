"""Induction proofs of the candidate with SymbiYosys. All inputs are free unless a task says otherwise.

engine  every v1 instruction word gives the same next state and outputs as the production engine
store   the same SRAM traffic and state as the A1 store, which has its own vendor-model proof
data    the payload registers behave as in production while no live write arrives
frame   queue bounds, pin ownership and stuffing of the frame unit under any program or host
new     what the new instructions do to the program counter
"""
import argparse
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from experiments.frame_unit import rtl

ROOT = Path(__file__).resolve().parents[2]
STATE = """gpio_oe gpio_value loop_active loop_end loop_remaining loop_start pc phase_active phase_prepared
shift_active shift_bits_done shift_msb_first shift_period shift_rx_data shift_rx_pin shift_tx_data shift_tx_pin
shift_tx_slot state wait_failure_pc wait_is_input wait_left wait_level wait_timeout_jump wait_timeout_skip""".split()


def expose(text, module, name, port, body):
    """Rename a module and add one output port that shows its state."""
    text = rtl.edit(text, f"module {module}", f"module {name}")
    head = text.index("(\n") + 2
    text = text[:head] + f"    {port},\n" + text[head:]
    return rtl.edit(text, "endmodule", body + "\nendmodule")


def ports(text, module):
    """Name, direction and width of every port. The sources use one declaration style."""
    text = text[text.index("module " + module):]
    text = re.sub(r"//.*", "", text[text.index("(\n"):text.index(");")])
    return [(n, d, w or "") for d, w, n in re.findall(r"(input|output)\s+(?:wire|reg)\s*(\[\d+:\d+\])?\s*(\w+)", text)]


def miter(old, new, name, free=(), extra="", only_new=()):
    """Two copies on shared free inputs. Outputs in only_new are left open."""
    decl, a, b, same = [], [], [], []
    for n, d, w in new:
        if d == "input":
            decl.append(f"    input wire {w} {n}"); b.append(f".{n}({n})")
        elif n in only_new: b.append(f".{n}()")
        else: b.append(f".{n}(b_{n})")
    outs = [(n, w) for n, d, w in old if d == "output"]
    a = [f".{n}({n})" if d == "input" else f".{n}(a_{n})" for n, d, w in old]
    body = "\n".join(f"    wire {w} a_{n}; wire {w} b_{n};" for n, w in outs)
    checks = "\n".join(f"            assert (a_{n} == b_{n});" for n, w in outs if n not in free)
    return (f"module {name} (\n" + ",\n".join(decl) + f"\n);\n{body}\n    old_part one ({', '.join(a)});\n"
            f"    new_part two ({', '.join(b)});\n    reg started = 1'b0;\n    always @(posedge clk) started <= 1'b1;\n"
            f"    always @* if (!started) assume (!rst_n);\n{extra}\n"
            f"    always @* if (started) begin\n{checks}\n    end\nendmodule\n")


def engine():
    prod = (rtl.BASE / "src/m1_engine.v").read_text()
    cand = rtl.engine()
    bus = "{" + ", ".join(STATE) + "}"
    width = 8 * 9 + 16 * 2 + 3 * 4 + 2 + 11      # checked by the tool when the ports are bound
    out = []
    for text, name, pin in ((prod, "old_part", "{2'b00, wait_pin}"), (cand, "new_part", "wait_pin")):
        out.append(expose(text, "m1_engine", name, f"output wire [{width + 4}:0] all_state",
                          f"    assign all_state = {{{bus}, {pin}}};"))
    extra = "    always @* assume (!((instruction[31:29] == 3'b100) && (instruction[28:27] != 2'b00)));"
    return {"old.v": out[0], "new.v": out[1],
            "top.sv": miter(ports(out[0], "old_part"), ports(out[1], "new_part"), "top", extra=extra,
                            only_new=("frame_op", "frame_word")) }


def store():
    out = []
    for text, name in (((ROOT / "experiments/dense_store/store.v").read_text(), "old_part"),
                       (rtl.store(), "new_part")):
        a, b = text.index("    RM_IHPSG13"), text.index("    always @(posedge clk)")
        text = text[:a] + "    assign memory_data = sram_out;\n" + text[b:]
        out.append(expose(text, "m1_program_store", name,
            "input wire [31:0] sram_out, output wire [31:0] sram_in, output wire [31:0] sram_mask,\n"
            "    output wire [7:0] sram_address, output wire sram_write, output wire [74:0] all_state",
            "    assign sram_write = program_write; assign sram_address = memory_address;\n"
            "    assign sram_in = write_data & {32{program_write}}; assign sram_mask = write_mask & {32{program_write}};\n"
            "    assign all_state = {word_zero, read_address, read_lane, read_present, load_error, program_ready,\n"
            "                        initialized_count, program_length, program_bank, 9'd0};"))
    return {"old.v": out[0], "new.v": out[1],
            "top.sv": miter(ports(out[0], "old_part"), ports(out[1], "new_part"), "top")}


def data():
    old = rtl.edit((rtl.BASE / "src/m1_data_store.v").read_text(), "module m1_data_store", "module old_part")
    new = rtl.edit(rtl.data_store(), "module m1_data_store", "module new_part")
    return {"old.v": old, "new.v": new,
            "top.sv": miter(ports(old, "old_part"), ports(new, "new_part"), "top",
                            extra="    always @* assume (!live_alt);")}


def frame():
    text = (ROOT / "experiments/frame_unit/frame_unit.v").read_text()
    return {"frame_unit.v": rtl.edit(text, "endmodule", """
    reg started = 1'b0;
    always @(posedge clk) started <= 1'b1;
    always @* if (!started) assume (!rst_n);
    wire [4:0] tx_used = tx_wr - tx_base;
    wire [4:0] tx_read = tx_rd - tx_base;
    // Count the end marks actually stored, from the oldest kept byte and from the next to send.
    reg [4:0] marks, marks_sent;
    integer k;
    always @* begin
        marks = 5'd0; marks_sent = 5'd0;
        for (k = 0; k < 16; k = k + 1) begin
            if (({1'b0, k[3:0]} < tx_used) && tx_mem[tx_base[3:0] + k[3:0]][8]) begin
                marks = marks + 5'd1;
                if ({1'b0, k[3:0]} < tx_read) marks_sent = marks_sent + 5'd1;
            end
        end
    end
    always @* if (started) begin
        // Queues never overflow, and nothing is read that was not written.
        assert (tx_used <= 5'd16);
        assert (tx_read <= tx_used);
        assert (tx_frames == marks);
        if (rx_stream) assert (rx_ok == rx_wr);   // whatever the program does
        assert (tx_sent == marks_sent);
        if (!tx_hold) assert (tx_read == 5'd0);
        assert (rx_used <= 5'd16);
        assert (rx_count <= rx_used);
        assert (!rx_count || (rx_ok != rx_rd));
        // An empty queue shows zero.
        if (rx_ok == rx_rd) assert (rx_front == 10'd0);
        // A frame with stored bytes always has room for its end mark.
        if (in_frame && wrote) assert (rx_used <= 5'd15);
        if (!line_drive || tx_busy) begin end else assert (1'b0);
        assert (tstate <= TEnd);
        // Never more than six ones in a row are counted, so a stuffed bit always follows.
        assert (tones <= 3'd6);
    end
    // tx_hold is a static setting: it changes only while the program is stopped.
    always @* if (run) assume (!cfg_write);
    reg wrote = 1'b0;
    always @(posedge clk)
        if (!rst_n || !run) wrote <= 1'b0;
        else if (ena) wrote <= (sync_hit || ended) ? 1'b0 : wrote || rx_put;
    reg was_busy = 1'b0, was_run = 1'b0, was_ena = 1'b0, was_free = 1'b0;
    reg [4:0] ok_before = 5'd0;
    reg may_show = 1'b0;
    always @(posedge clk) begin
        was_busy <= tx_busy; was_run <= rst_n && run; was_ena <= ena;
        ok_before <= rx_ok; may_show <= op_rx_commit || rx_stream;
        was_free <= rst_n && run && ena;
    end
    always @* if (started) begin
        // The unit owns the pins only while sending, and lets go when stopped.
        if (line_drive && was_ena) assert (was_busy);
        if (!was_run) assert (!line_drive && !tx_busy && (rx_count == 5'd0) && (tx_count == 5'd0));
        // Received bytes become visible only by a keep, or in stream mode.
        if (was_free && !may_show) assert (rx_ok == ok_before);
    end
endmodule""")}


def new():
    text = rtl.engine()
    return {"engine.v": rtl.edit(text, "endmodule", """
    reg started = 1'b0;
    reg go = 1'b0, hit = 1'b0, is_match = 1'b0, is_event = 1'b0, is_frame = 1'b0, zero = 1'b0, clean = 1'b0, jump = 1'b0, looped = 1'b0;
    reg [7:0] old_pc = 8'd0, target_m = 8'd0, target_e = 8'd0;
    reg [11:0] limit = 12'd0;
    reg [15:0] old_gpio = 16'd0;
    always @(posedge clk) begin
        started <= 1'b1;
        go <= rst_n && ena && (state == Run) && instruction_valid && (opcode == OpHalt);
        is_match <= match_word; is_event <= event_word; is_frame <= frame_send_word;
        hit <= event_word ? (event_level == instruction[22]) : match_hit;
        clean <= !instruction[21]; jump <= instruction[20]; zero <= instruction[11:0] == 12'd0; limit <= instruction[11:0];
        looped <= loop_active; old_pc <= pc; target_m <= instruction[23:16]; target_e <= instruction[19:12];
        old_gpio <= {gpio_value, gpio_oe};
    end
    always @* begin
        if (!started) assume (!rst_n);
        if (frame_op) assert (rst_n && ena && instruction_valid && (state == Run) && (instruction[31:27] == 5'b10011));
        if (go && (is_match || is_event || is_frame)) begin
            assert ({gpio_value, gpio_oe} == old_gpio);
            if (is_frame || (is_match && hit) || (is_event && clean && !jump && hit)) begin
                assert (state == Run);
                if (!looped) assert (pc == old_pc + 8'd1);
            end
            if (is_match && !hit) assert ((state == Run) && (pc == target_m) && !loop_active && !shift_active);
            if (is_event && !clean) assert (state == Faulted);
            if (is_event && clean && jump) assert ((state == Run) && (pc == target_e) && !loop_active);
            if (is_event && clean && !jump && !hit && zero) assert ((state == Run) && (pc == target_e) && !loop_active);
            if (is_event && clean && !jump && !hit && !zero)
                assert ((state == Waiting) && (pc == old_pc) && (wait_left == {4'd0, limit}) && (wait_failure_pc == target_e));
        end
    end
endmodule""")}


TASKS = dict(engine=(engine, "top", ""), store=(store, "top", ""), data=(data, "top", ""),
             frame=(frame, "frame_unit", ""), new=(new, "m1_engine", ""))


def run(name, out, change=None):
    make, top, _ = TASKS[name]
    files = make()
    if change:
        files = change(files)
    folder = out / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    for n, t in files.items(): (folder / n).write_text(t)
    (folder / "task.sby").write_text(f"""[options]
mode prove
depth 4
timeout 1500
[engines]
smtbmc bitwuzla
[script]
read -formal {' '.join(files)}
prep -top {top}
[files]
{chr(10).join(files)}
""")
    r = subprocess.run(["sby", "-f", "task.sby"], cwd=folder, capture_output=True, text=True)
    status = re.findall(r"DONE \((\w+)", r.stdout)
    return name, status[-1] if status else "ERROR", folder


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("tasks", nargs="*", default=list(TASKS))
    a = p.parse_args()
    out = a.out.resolve()
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda n: run(n, out), a.tasks))
    for r in results: print(*r)
    raise SystemExit(any(r[1] != "PASS" for r in results))


if __name__ == "__main__":
    main()
