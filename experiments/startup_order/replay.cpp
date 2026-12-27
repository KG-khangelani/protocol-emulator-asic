// SPDX-License-Identifier: Apache-2.0
// Replay recorded board pin events into the production RTL from random power-up states.
#include "Vtop.h"
#include "verilated.h"
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <memory>
#include <string>
#include <vector>

struct Event { std::string kind; int value; };

struct Board {
    VerilatedContext context;
    std::unique_ptr<Vtop> chip;
    int ui_in = 0, rst_n = 1, clk = 0, board_oe = 0, free_clock = 0;
    bool selected = false;
    // What happened in the scenario itself. "drove" means that the chip drove a shared pin.
    struct Seen {
        bool drove = false;              // before a clocked reset
        bool drove_clocked = false;      // of which after the first clock edge
        bool e7 = false;                 // ui_in was E7 at some point
        bool drove_after_e7 = false;
        bool drove_after_reset = false;  // after a clocked reset
        bool board_drove = false;        // the board drove a shared pin of the selected chip
        int edges = 0, edges_in_reset = 0, last_read = -1;
    } seen;

    explicit Board(int seed) {
        context.randReset(2);
        context.randSeed(seed);
        chip.reset(new Vtop(&context));
        settle();
    }
    // The mux holds a project's inputs low until it is selected.
    void settle() {
        chip->ena = selected;
        chip->ui_in = selected ? ui_in : 0;
        chip->uio_in = selected ? 0xff : 0;
        chip->rst_n = selected && rst_n;
        chip->clk = selected && clk;
        chip->eval();
        if (selected && board_oe) seen.board_drove = true;
        if (selected && chip->uio_oe) {
            if (seen.edges_in_reset && rst_n) seen.drove_after_reset = true;
            else { seen.drove = true; if (seen.edges) seen.drove_clocked = true; }
            if (seen.e7) seen.drove_after_e7 = true;
        }
    }
    void clock(int value) {
        if (value && !clk && selected) { seen.edges++; if (!rst_n) seen.edges_in_reset++; }
        clk = value;
        settle();
    }
    void tick() { clock(1); clock(0); }
    void apply(const Event& e) {
        if (e.kind == "ui_in") { ui_in = e.value; if (ui_in == 0xE7) seen.e7 = true; settle(); }
        else if (e.kind == "rst_n") { rst_n = e.value; settle(); }
        else if (e.kind == "clk") clock(e.value);
        else if (e.kind == "selected") { selected = e.value; settle(); }
        else if (e.kind == "run") { for (int i = 0; i < e.value; i++) tick(); }
        else if (e.kind == "read_uo_out") seen.last_read = chip->uo_out;
        else if (e.kind == "board_oe") { board_oe = e.value; settle(); }
        else if (e.kind == "free_clock") free_clock = e.value;
        else { fprintf(stderr, "unknown event %s\n", e.kind.c_str()); exit(2); }
    }

    void write(int address, int data) {
        chip->ui_in = address; chip->uio_in = data; chip->eval();
        chip->clk = 1; chip->eval(); chip->clk = 0; chip->eval();
    }
    int read(int address) { write(address, 0); write(address, 0); return chip->uio_out; }
    // Load from the state the scenario left, read back, run, and return every driven pin value.
    std::vector<int> load_and_run(const std::vector<unsigned>& words, bool& readback) {
        write(0xE5, 0);
        for (size_t w = 0; w < words.size(); w++)
            for (int b = 0; b < 4; b++) write(0xC0 | (w * 4 + b), (words[w] >> (8 * b)) & 255);
        readback = true;
        for (size_t w = 0; w < words.size(); w++)
            for (int b = 0; b < 4; b++)
                readback &= read(0x80 | (w * 4 + b)) == int((words[w] >> (8 * b)) & 255);
        write(0xE0, words.size()); write(0xE1, 0x55); write(0xE4, 0xaa);
        write(0xE7, 0xff); write(0xE7, 0xff);
        chip->ui_in = 0x67; chip->eval(); chip->ui_in = 0; chip->eval();
        std::vector<int> pins;
        for (int i = 0; i < 12000; i++) {
            chip->clk = 1; chip->eval(); chip->clk = 0; chip->eval();
            pins.push_back(chip->uio_oe << 8 | (chip->uio_out & chip->uio_oe));
        }
        return pins;
    }
};

int main(int argc, char** argv) {
    if (argc < 5) { fprintf(stderr, "replay TRACE SEEDS PINS-OUT WORD...\n"); return 2; }
    std::vector<Event> events;
    std::ifstream file(argv[1]);
    std::string kind; int value;
    size_t start = 0;
    while (file >> kind >> value) {
        if (kind == "scenario") start = events.size();
        else events.push_back({kind, value});
    }
    if (events.empty()) { fprintf(stderr, "empty trace\n"); return 2; }
    int seeds = atoi(argv[2]);
    std::vector<unsigned> words;
    for (int i = 4; i < argc; i++) words.push_back(strtoul(argv[i], nullptr, 16));
    int at_start = 0, drove = 0, clocked = 0, after_e7 = 0, after_reset = 0, readback = 0, same = 0;
    Board::Seen seen;
    std::vector<int> first;
    std::string end;
    for (int seed = 1; seed <= seeds; seed++) {
        Board board(seed * 7919);
        for (size_t i = 0; i < events.size(); i++) {
            // Judge only the scenario itself, starting with the state the board is in.
            if (i == start) { board.seen = {}; board.settle(); at_start += board.seen.drove; }
            board.apply(events[i]);
        }
        if (!board.selected) { fprintf(stderr, "the chip was never selected\n"); return 2; }
        seen = board.seen;
        drove += seen.drove; clocked += seen.drove_clocked;
        after_e7 += seen.drove_after_e7; after_reset += seen.drove_after_reset;
        end = "{\"rst_n\": " + std::to_string(board.rst_n) + ", \"free_clock\": " +
              std::to_string(board.free_clock) + ", \"ui_in\": " + std::to_string(board.ui_in) + "}";
        bool ok; std::vector<int> pins = board.load_and_run(words, ok);
        if (first.empty()) first = pins;
        readback += ok; same += pins == first;
    }
    std::ofstream out(argv[3]);
    int last = -1;
    for (size_t i = 0; i < first.size(); i++) if (first[i] != last) out << i << ' ' << (last = first[i]) << '\n';
    auto after = [](bool happened, int count) { return happened ? std::to_string(count) : "null"; };
    printf("{\"seeds\": %d, \"clock_edges_in_reset\": %d, \"driving_at_start\": %d, "
           "\"drove_before_clocked_reset\": %d, \"of_which_after_first_clock\": %d, "
           "\"drove_after_e7\": %s, \"drove_after_clocked_reset\": %s, "
           "\"board_drove_shared_pins\": %s, \"last_uo_out_read\": %d, \"end\": %s, "
           "\"readback_correct\": %d, \"runs_equal_to_first\": %d}\n",
           seeds, seen.edges_in_reset, at_start, drove, clocked, after(seen.e7, after_e7).c_str(),
           after(seen.edges_in_reset, after_reset).c_str(), seen.board_drove ? "true" : "false",
           seen.last_read, end.c_str(), readback, same);
}
