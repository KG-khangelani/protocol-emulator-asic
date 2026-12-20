# SPDX-License-Identifier: Apache-2.0
"""One legal public drive sequence. Error probes are intentional."""
from __future__ import annotations

from dataclasses import dataclass

from experiments.dense_store.rtl import sources
from experiments.protocol_pack.run import require

from .stage import Task, TOP, STORE, replace, vendor


@dataclass(frozen=True)
class Sample:
    ui: int
    data: int = 0
    rst: int = 1
    ena: int = 1
    check: str = ""
    want: int = 0

    def pack(self):
        # Reads are held for a second cycle to inspect the registered byte
        # before the edge. Runtime and register reads are combinational.
        channel = (1 if self.ui & 128 else 2) if self.check else 0
        return ((self.rst << 27) | (self.ena << 26) | (self.ui << 18) |
                (self.data << 10) | (channel << 8) | self.want)


def sequence():
    seq = []
    drive = seq.append

    def read(name, address, value, ena=1):
        drive(Sample(0x80 + address, ena=ena))
        drive(Sample(0x80 + address, ena=ena, check=name, want=value))

    drive(Sample(0xC0, 0xD2, rst=0))
    drive(Sample(0xC0, 0x5A))
    drive(Sample(0xC2, 0xDE, rst=0, ena=0))
    drive(Sample(0xC3, 0xC5))
    read("warm-low", 0, 0, ena=0)
    read("warm-top", 3, 0xC5)
    drive(Sample(0xC2, 0xFE))  # WAIT_PIN pin 0 high else jump to PC 254.
    read("warm-patch", 2, 0xFE)
    read("empty", 4, 0)
    for i in range(1, 255):
        if i % 8 == 0:
            drive(Sample(0xE5, i // 8))
        lane = i % 4
        data = {128: 0x99, 254: 0x6A}.get(i, i)
        drive(Sample(0xC0 + 4 * (i % 8) + lane, data))
    drive(Sample(0xA5, check="bank31", want=31))
    drive(Sample(0xA8, check="count", want=255))
    read("last", 26, 0x6A, ena=0)
    drive(Sample(0xDF, 0xB4, ena=0))
    read("guard", 31, 0)
    drive(Sample(0xA9, check="disabled-write", want=0))
    drive(Sample(0xE0, 1))
    drive(Sample(0xA0, check="short", want=1))
    read("low-after-high", 0, 0)
    read("shadow-byte", 3, 0xC5)
    drive(Sample(0xE5, 15))
    read("word127", 31, 127)
    drive(Sample(0xE5, 16))
    read("word128", 0, 0x99)
    drive(Sample(0xE5, 31))
    read("tail", 26, 0x6A)
    drive(Sample(0xE0, 255))
    drive(Sample(0x66, check="entry", want=0))
    drive(Sample(0x66, ena=0, check="branch", want=254))
    drive(Sample(0x66, check="resume", want=254))
    drive(Sample(0x66, check="fallthrough", want=255))
    drive(Sample(0, check="fault", want=0xFF))  # state 3, ready 1, PC[4:0] 31.
    drive(Sample(0x66, check="guard-pc", want=255))
    drive(Sample(0xE5, 31))
    drive(Sample(0xDC, 0x71))
    drive(Sample(0xA8, check="no-wrap", want=255))
    drive(Sample(0xA9, check="reject-guard", want=1))
    drive(Sample(0xE0, 1))
    drive(Sample(0xE5, 3))
    drive(Sample(0xC0, 0x55))
    drive(Sample(0xA0, check="blocked-length", want=0))
    drive(Sample(0xA5, check="blocked-bank", want=0))
    read("blocked-byte", 0, 0)
    for name, selector, value in (("hole", 0xC4, 2), ("bad-bank", 0xE5, 32),
                                   ("zero", 0xE0, 0), ("long", 0xE0, 1)):
        drive(Sample(0xC0, 0x83, rst=0))
        drive(Sample(0xA9, check=name + "-reset", want=0))
        drive(Sample(selector, value))
        drive(Sample(0xA9, check=name + "-error", want=1))
        drive(Sample(0xA8, check=name + "-count", want=0))
    return tuple(seq)


# Expected first *public* discrepancy. None of these mutations changes the test.
MUTANTS = {
    "stale": (STORE, b"byte_mask : 32'hffffffff;", b"byte_mask : byte_mask;",
              "warm-low", 0x5A),
    "alias": (STORE, b".A_ADDR(memory_address)", b".A_ADDR({1'b0, memory_address[6:0]})",
              "low-after-high", 0x99),
    "guard": (STORE, b" && (memory_address != 8'hff);", b";", "no-wrap", 0),
    "prefetch": (STORE, b"byte_address[4:2]} : prefetch_pc;",
                 b"byte_address[4:2]} : {1'b0, prefetch_pc[6:0]};", "fallthrough", 254),
}


def schedule(mutant=""):
    seq = sequence()
    if mutant:
        stop = MUTANTS[mutant][3]
        steps = [i for i, s in enumerate(seq) if s.check == stop]
        require(len(steps) == 1, "mutant checkpoint")
        seq = seq[:steps[0] + 1]
    return seq


def harness(seq):
    table = "\n".join(f"            9'd{i}: item = 28'h{s.pack():07x};" for i, s in enumerate(seq))
    return f"""module public_reach (input wire clk);
    reg [8:0] tick = 0;
    reg [27:0] item;
    always @* begin
        case (tick)
{table}
            default: item = 0;
        endcase
    end
    wire [7:0] uio_in, ui_in, uio_out, uio_oe, uo_out, expected;
    wire rst_n, ena;
    wire [1:0] channel;
    assign {{rst_n, ena, ui_in, uio_in, channel, expected}} = item;
    {TOP} dut (.clk(clk), .rst_n(rst_n), .ena(ena), .ui_in(ui_in),
        .uio_in(uio_in), .uio_oe(uio_oe), .uio_out(uio_out), .uo_out(uo_out));
    wire [7:0] observed = (channel == 1) ? uio_out : uo_out;
    wire matched = !channel || (observed == expected && (channel == 2 || uio_oe == 255));
    reg good = 1;
    always @(posedge clk) begin
        tick <= tick + 1;
        good <= good && matched;
    end
    always @* begin
        assert (matched);
        cover (tick == {len(seq) - 1} && good && matched);
    end
endmodule
""".encode()


def directed(kind="full", mutant=""):
    files = {**vendor(), **sources(kind)}
    if mutant:
        name, before, after, _, _ = MUTANTS[mutant]
        files[name] = replace(files[name], before, after)
    seq = schedule(mutant)
    files["public_reach.sv"] = harness(seq)
    return Task("mutant-" + mutant if mutant else "reach-" + kind, "public_reach", files,
                len(seq), "bmc" if mutant else "cover", "FAIL" if mutant else "PASS", "btor btormc")
