// SPDX-License-Identifier: Apache-2.0
// A peer that never reads the device to choose a stimulus. No public writes
// after loading. All selectors are passive, strictly between rising edges.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <memory>
#include <string>
#include "Vtt_um_khangelani_protocol_emulator.h"

using Device = Vtt_um_khangelani_protocol_emulator;
static std::unique_ptr<Device> chip;
static int a, b, period, decision, attempt;
static uint64_t ticks;
static char raw[1000], pins_out[1000];
static int cursor = -1;

static void require(bool ok, const char *what) {
    if (!ok) {
        std::fprintf(stderr, "mismatch %s tick %llu A=%d B=%d P=%d decision=%d attempt=%d got %02x/%02x UO=%02x\n",
                     what, static_cast<unsigned long long>(ticks), a, b, period,
                     decision, attempt, chip->uio_out, chip->uio_oe, chip->uo_out);
        std::exit(1);
    }
}

static void edge(int pins) {
    chip->uio_in = pins;
    chip->clk = 0;
    chip->eval();
    chip->clk = 1;
    chip->eval();
}

static void check(int pins, int value, int oe=0x70) {
    edge(pins);
    require(chip->ui_in == 0 && (chip->uo_out & 0xa0) == 0x20, "stopped");
    require(chip->uio_out == value && chip->uio_oe == oe, "waveform");
    if (cursor >= 0) {
        require(cursor < 1000, "overrun");
        raw[cursor] = static_cast<char>(chip->uio_in);
        pins_out[cursor++] = static_cast<char>(chip->uio_out);
    }
    ++ticks;
}

static void done(int expected) {
    chip->ui_in = 0x62;
    chip->eval();
    require(chip->uo_out == expected, "RX");
    chip->ui_in = 0x63;
    chip->eval();
    require(chip->uo_out == 1, "RX valid");
    chip->ui_in = 0;
    chip->eval();
}

static void load(const std::string &path, int length) {
    std::ifstream stream(path);
    std::string line;
    int n = 0;
    while (std::getline(stream, line)) {
        require(line.size() == 22, "load width");
        auto byte = [&line](int j) { return std::stoi(line.substr(2*j, 2), nullptr, 16); };
        chip->rst_n = byte(0) >> 1;
        chip->ena = byte(0) & 1;
        chip->ui_in = byte(1);
        edge(byte(2));
        require(chip->uo_out == byte(3) && chip->uio_oe == byte(5) &&
                (chip->ui_in >= 192 || chip->uio_out == byte(4)), "load");
        ++n;
    }
    require(n == length && n && chip->rst_n, "load count");
    chip->ui_in = 0;
    chip->ena = 1;
}

static int uart(int value, int cell) {
    return cell == 0 ? 0 : cell == 9 ? 1 : value >> (cell-1) & 1;
}

static void incoming() {
    for (int j = 0; j < 16; ++j) check(0x84, 0x40);
    const int ready = 9*period + period/2 + 4;
    for (int t = 0; t < 10*period+4; ++t) {
        int level = 1;
        if (t < 10*period) {
            level = uart(a, t/period);
            if (period == 434 && t && t%period != period/2) level ^= 1;
        }
        check(4 | (level << 7), t >= ready ? 0x50 : 0x40);
    }
}

static void request(int incoming, bool accept) {
    // P=16 uses common timing, fixed unobserved inputs, and two
    // continuations of the very same prefix for every ordered pair.
    // P=434 also challenges every offset of the wider requester.
    int last = 0;
    for (int pos = 0; pos < 9; ++pos) {
        int lo = 16, hi = 16;
        if (period == 434) {
            lo = 7 + (a + 3*b + pos + attempt) % 10;
            hi = 7 + (7*a + 9*b + 5*pos + attempt) % 10;
        }
        const int reply = pos < 8 ? 8*((a >> (7-pos)) & 1) : 0;
        const int sample = pos < 8 ? (incoming >> (7-pos)) & 1 : int(accept);
        for (int t = 0; t < lo+hi; ++t) {
            const int mosi = (t == lo+2) ? sample : (period == 434 ? 1-sample : 0);
            const bool drive = (pos != 0 || t >= 4) && (pos < 8 || t < 4);
            check(128 | (mosi << 1) | int(t >= lo), 0x50 | (t >= 4 ? reply : last), drive ? 0x78 : 0x70);
        }
        last = reply;
    }
    const int clocks = accept ? 21+period : 24;
    for (int t = 0; t < clocks; ++t) {
        const int mark = !accept || t < 20 ? 0x50 : t == 20 ? 0x60 : 0x40;
        check(t < 16 ? 0x80 : 0x84, mark);
        if (accept && t == 20) done(incoming);
    }
}

int main(int argc, char **argv) {
    if (argc != 5) return 2;
    chip = std::make_unique<Device>();
    period = std::stoi(argv[3]);
    require(period == 16 || period == 434, "period");
    load(argv[1], std::stoi(argv[2]));
    std::ofstream stream;
    if (period == 16) stream.open(argv[4], std::ios::binary);
    unsigned count = 0;
    for (int pair = 0; pair < 65536; ++pair) {
        a = pair >> 8;
        b = pair & 255;
        for (decision = period == 16 ? 0 : 1; decision <= 1; ++decision) {
            cursor = period == 16 ? 0 : -1;
            attempt = 0;
            incoming();
            request(b, decision == 0);
            int latest = b;
            if (decision) {
                attempt = 1;
                latest = period == 16 ? 0x96 : b ^ 255;
                request(latest, true);
            }
            for (int t = 0; t < 10*period; ++t) check(0x84, uart(latest, t/period)*64);
            if (period == 16) {
                // The exact G57 suffix extends eight clocks beyond the stop.
                for (int j = 0; j < 8; ++j) check(0x84, 0x40);
                require(cursor == (decision ? 985 : 673), "history length");
                stream.write(raw, cursor);
                const int start = decision ? 496 : 505;
                const int length = decision ? 256 : 160;
                for (int j = start; j < start+length; ++j)
                    stream.put((pins_out[j] >> (decision ? 3 : 6)) & 1);
                require(stream.good(), "record");
            }
            ++count;
        }
    }
    cursor = -1;
    if (period == 16) {
        stream.close();
        require(stream.good(), "close record");
    }
    for (int j = 0; j < 16; ++j) check(0x84, 0x40);
    chip->final();
    // Destroy the model while its VerilatedContext still exists.
    chip.reset();
    std::printf("PASS B2 pairs=65536 services=%u period=%d clocks=%llu\n",
                count, period, static_cast<unsigned long long>(ticks));
    return 0;
}
