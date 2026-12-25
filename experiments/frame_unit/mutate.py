"""Break the candidate on purpose, one fault at a time, and check that a proof or test notices."""
import argparse
import json
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from experiments.frame_unit import prove, rtl

ROOT = Path(__file__).resolve().parents[2]
F, T, E, S, D, I = "frame_unit.v project.v m1_engine.v m1_program_store.v m1_data_store.v m1_input_sync.v".split()
# name, file, text, replacement, proof tasks that read this file
MUTANTS = [
    ("stuff after five ones", F, "stuff && (tones == 3'd6)", "stuff && (tones == 3'd5)"),
    ("stuffing never sent", F, "wire stuff_now = stuff &&", "wire stuff_now = 1'b0 &&"),
    ("receiver keeps stuffed bit", F, "drop_bit = stuff && in_frame && (rones == 3'd6)", "drop_bit = 1'b0"),
    ("receiver ignores stuffing error", F, "if (drop_bit && raw && in_frame) rx_err <= 1'b1;", ""),
    ("partial byte accepted", F, "wire odd_bits = !manchester && (rbit != 3'd0) && !((rbit == 3'd1) && rshift[7]);", "wire odd_bits = 1'b0;"),
    ("one extra bit refused", F, "&& !((rbit == 3'd1) && rshift[7])", ""),
    ("extra bits spoil the CRC", F, "good_b_held, good_a_held && !rx_lost", "(rcrc_b == good_b), (rcrc_a == good_a) && !rx_lost"),
    ("overflow hidden from CRC event", F, "good_a_held && !rx_lost, in_frame", "good_a_held, in_frame"),
    ("overflow drops the end mark", F, "ended ? (rx_used == 5'd16)", "ended ? (rx_used >= 5'd15)"),
    ("overflow not marked bad", F, "rx_err || rx_lost || odd_bits", "rx_err || odd_bits"),
    ("bad CRC not marked", F, "|| (rx_stream && !good_a_held)", ""),
    ("phase wraps below zero", F, "m_sum[13] ? 12'd0 : m_sum[11:0]", "m_sum[11:0]"),
    ("commit always retires a frame", F, "op_tx_commit ? tx_sent : 5'd0", "op_tx_commit ? 5'd1 : 5'd0"),
    ("sent frame still counts as ready", F, "(tx_frames != tx_sent)", "(tx_frames != 5'd0)"),
    ("CRC A step without data", F, "(c[0] ^ b) ? p : 32'd0", "c[0] ? p : 32'd0"),
    ("CRC B step without data", F, "(c[0] ^ b) ? p : 16'd0", "c[0] ? p : 16'd0"),
    ("CRC A starts at zero", F, "32'hffffffff >> (5'd31 - last_a)", "32'h00000000 >> (5'd31 - last_a)"),
    ("CRC sent uninverted", F, "? ~tcrc_a[0] : ~tcrc_b[0]", "? tcrc_a[0] : ~tcrc_b[0]"),
    ("CRC one bit short", F, "wire crc_done = tbit ==", "wire crc_done = tbit + 5'd1 =="),
    ("first byte counted in CRC", F, "wire rx_covered = !(crc_skip && rx_first);", "wire rx_covered = 1'b1;"),
    ("emptying does not end a send", F, "tx_none || tx_cut", "tx_none"),
    ("late edge loses the byte", F, "m_quiet && !(m_bit && in_frame)", "m_quiet"),
    ("drop acts on streamed bytes", F, "op_rx_drop && !rx_stream", "op_rx_drop"),
    ("keep acts on streamed bytes", F, "op_rx_commit && !rx_stream", "op_rx_commit"),
    ("pins held after sending", F, "if (!tx_busy) begin\n                line_drive <= 1'b0;", "if (!tx_busy) begin"),
    ("receiver hears itself", F, "muted = tx_busy && !split_pins", "muted = 1'b0"),
    ("resend starts one byte late", F, "if (op_tx_rewind) tx_rd <= tx_base;", "if (op_tx_rewind) tx_rd <= tx_base + 5'd1;"),
    ("queue accepts a 17th byte", F, "tx_full = (tx_wr - tx_base) == 5'd16", "tx_full = 1'b0"),
    ("receive queue overwrites", F, "rx_full = ended ? (rx_used == 5'd16) : (rx_lost || (rx_used >= 5'd15))", "rx_full = 1'b0"),
    ("drop does nothing", F, "if (op_rx_drop && !rx_stream) rx_wr <= rx_ok;\n            else if", "if"),
    ("received data always visible", F, "if (rx_stream) rx_ok", "rx_ok"),
    ("edge age ignored", F, "(half_in != prev) ? 12'd32 : 12'd0", "12'd0"),
    ("no phase tracking", F, "((late + 13'sd16) >>> 5)", "13'sd0"),
    ("early edges count as data", F, "(edge_at >= three_quarter)", "1'b1"),
    ("short end of packet", F, "(tend < 3'd2) ? 2'b00", "(tend < 3'd1) ? 2'b00"),
    ("flags cannot toggle", F, "| (~flags & op_word[15:12] & op_word[11:8])", ""),
    ("acknowledge ignored", F, "if (op_rx_ack) rx_done <= 1'b0;", ""),
    ("third header byte lost", F, "default: head[23:16] <= rnext;", "default: ;"),
    ("underrun not reported", F, "tx_under <= tx_stop;", "tx_under <= 1'b0;"),
    ("host byte taken unstable", T, "wire host_stable = host_b == host_c;", "wire host_stable = 1'b1;"),
    ("host nibbles swapped", T, "{host_c[3:0], low_nibble}", "{low_nibble, host_c[3:0]}"),
    ("live address also queued", T, ".host_push(byte_new && !next_alt)", ".host_push(byte_new)"),
    ("unit drives one pin only", T, "{gpio_oe[7:2], 2'b11}", "{gpio_oe[7:2], 2'b01}"),
    ("wrong receive pins", T, ".line_split(sampled_inputs[3:2])", ".line_split(sampled_inputs[1:0])"),
    ("flush keeps the marks", T, "next_last <= 1'b0; next_alt <= 1'b0; nibble_high <= 1'b0;\n                end", "end"),
    ("bad frame flag not shown", T, "rx_front[8], rx_front[9]", "rx_front[8], 1'b0"),
    ("interface ID unchanged", T, "8'h23 :", "8'h22 :"),
    ("event level ignored", E, "else if (event_level == instruction[22])", "else if (event_level)"),
    ("event limit off by one", E, "wait_left_next = {4'd0, instruction[11:0]};", "wait_left_next = {4'd0, instruction[11:0]} + 16'd1;"),
    ("goto falls through", E, "else if (instruction[20])      // JUMP", "else if (1'b0)"),
    ("match mask ignored", E, "& instruction[15:8]) == 8'd0", "& 8'hff) == 8'd0"),
    ("match address ignored", E, "instruction[24] ? tx_payload_alt :", "1'b0 ? tx_payload_alt :"),
    ("v1 pin wait reads events", E, "wait_pin_next = {2'b00, instruction[29:27]};", "wait_pin_next = {2'b10, instruction[29:27]};"),
    ("frame op while disabled", E, "frame_run = rst_n && ena &&", "frame_run = rst_n &&"),
    ("store accepts holes", S, "program_access && (load_present || append);", "program_access;"),
    ("store keeps stale lanes", S, "load_present ? byte_mask : 32'hffffffff", "byte_mask"),
    ("live write hits TX0", D, "tx_payload_alt <= live_byte;", "tx_payload <= live_byte;"),
    ("falling edge sample late", I, "always @(negedge clk) half_fall", "always @(posedge clk) half_fall"),
]
PROOFS = {F: ["frame"], T: [], E: ["engine", "new"], S: ["store"], D: ["data"], I: []}


def one(index, out):
    """Runs in its own process."""
    name, file, old, new = MUTANTS[index] if index >= 0 else ("unchanged design", F, "", "")
    good = rtl.sources
    assert index < 0 or good()[file].count(old) == 1, (name, good()[file].count(old))

    def bad():
        s = good(); s[file] = s[file].replace(old, new); return s
    rtl.sources = bad
    found, unclear = [], []
    for task in PROOFS[file] if index >= 0 else prove.TASKS:
        def change(files):
            if index < 0: return files
            hits = 0
            for n in files:
                if n not in ("old.v", "top.sv") and old in files[n]:
                    files[n] = files[n].replace(old, new); hits += 1
            assert hits == 1, (name, task)
            return files
        status = prove.run(task, out / str(index), change)[1]
        if status == "FAIL": found.append(f"proof:{task}")            # a counterexample
        elif status != "PASS": unclear.append(f"proof:{task}:{status}")   # no verdict, not a find
    sys.path.insert(0, str(ROOT / "test"))
    import test_frame_unit
    result = unittest.TestResult(); result.failfast = True
    unittest.defaultTestLoader.loadTestsFromModule(test_frame_unit).run(result)
    found += [f"test:{getattr(t, 'test_case', t).id().split('.')[-1]}" for t, _ in result.failures + result.errors]
    (out / f"{index}.json").write_text(json.dumps(dict(name=name, file=file, found=found, unclear=unclear)))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--one", type=int)
    p.add_argument("--only", type=int, nargs="*")
    a = p.parse_args()
    out = a.out.resolve()
    if a.one is not None:
        return one(a.one, out)
    out.mkdir(parents=True)

    def launch(i):
        subprocess.run([sys.executable, "-m", "experiments.frame_unit.mutate", "--one", str(i), "--out", str(out)],
                       cwd=ROOT, timeout=900, capture_output=True)
        f = out / f"{i}.json"
        r = json.loads(f.read_text()) if f.exists() else dict(name=MUTANTS[i][0], file=MUTANTS[i][1], found=None, unclear=[])
        print("FOUND " if r["found"] else "MISSED" if r["found"] == [] else "ERROR ", i, r["name"], r["found"], r["unclear"], flush=True)
        return r
    control = launch(-1)                     # the unchanged design must pass every proof and test
    if control["found"] != [] or control["unclear"]: raise SystemExit("the unchanged design does not pass")
    with ThreadPoolExecutor(a.jobs) as pool:
        rows = list(pool.map(launch, a.only if a.only is not None else range(len(MUTANTS))))
    (out / "report.json").write_text(json.dumps([control] + rows, indent=1) + "\n")
    alive = [r["name"] for r in rows if not r["found"]]
    print(len(rows) - len(alive), "of", len(rows), "found; not found:", alive)
    raise SystemExit(bool(alive))


if __name__ == "__main__":
    main()
