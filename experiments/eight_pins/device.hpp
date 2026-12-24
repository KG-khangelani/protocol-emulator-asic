// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "Vchip.h"
#include "verilated_save.h"
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace capture {
inline int tick = -8, duration = 0, lane = 0;
inline uint64_t edges = 0, forks = 0, rejoins = 0;
inline void require(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

// The generated serializer includes the two SRAM banks. Use only its public
// stream interface, with a size bound checked on every save and restore.
struct Image final : VerilatedSerialize {
    void flush() override { throw std::runtime_error("snapshot too large"); }
    void save(Vchip& dut) {
        m_cp = m_bufp;
        *this << dut;
        require(size() > 0 && size()+bufferInsertSize() < bufferSize(), "snapshot length");
    }
    size_t size() const { return static_cast<size_t>(m_cp-m_bufp); }
    const uint8_t* bytes() const { return m_bufp; }
    bool same(const Image& other) const {
        return size() == other.size() && std::memcmp(bytes(), other.bytes(), size()) == 0;
    }
};

struct Restore final : VerilatedDeserialize {
    void fill() override { throw std::runtime_error("snapshot truncated"); }
    void load(Vchip& dut, const Image& image) {
        std::memcpy(m_bufp, image.bytes(), image.size());
        m_cp = m_bufp;
        m_endp = m_bufp + image.size() + bufferInsertSize();
        *this >> dut;
        require(m_cp == m_bufp+image.size(), "snapshot not consumed");
    }
};

struct Bin { int lo, first, hi, pc, count; };
struct Schedule {
    int period = 0;
    size_t index = 0;
    std::vector<Bin> bins;
    void read(std::istream& in) {
        int n;
        require(bool(in >> period >> n) && period > 0 && n > 0 && n <= 3392, "layout header");
        bins.resize(n);
        for (Bin& b : bins)
            require(bool(in >> b.lo >> b.first >> b.hi >> b.pc >> b.count), "layout row");
    }
    // Only check the arithmetic prediction *after* observing the real PC.
    void check(int answer, int delay) {
        const int t = tick % period;
        if (t == 0) index = 0;
        while (index < bins.size() && bins[index].hi < t) ++index;
        const bool wrapped = index == bins.size();
        const auto& b = bins[wrapped ? 0 : index];
        const int shifted = t - (wrapped ? period : 0);
        require(b.lo <= shifted && shifted <= b.hi, "missing partition");
        const int gap = std::max(0, b.first-shifted);
        if (duration <= gap)
            require(answer < 0 && delay < 0, "unexpected hit");
        else
            require(answer == b.pc + b.count*128 && delay == gap, "different capture");
    }
};

struct Device {
    Vchip dut;
    Image before, missed, silent;
    Restore restore;
    Schedule expected;
    const int mask;
    Device(VerilatedContext& context, const char* name, int m) : dut(&context, name), mask(m) {}
    void step() {
        dut.clk = 0;
        dut.eval();
        dut.clk = 1;
        dut.eval();
        ++edges;
    }
    void boot(uint64_t command) {
        dut.rst_n = (command >> 41) & 1;
        dut.ena = (command >> 40) & 1;
        dut.ui_in = (command >> 32) & 255;
        dut.uio_in = (command >> 24) & 255;
        step();
        require(dut.uo_out == ((command >> 16) & 255) &&
                dut.uio_out == ((command >> 8) & 255) && dut.uio_oe == (command & 255), "loader");
    }
    void edge(int stop = 0, int start = 0, int ui = 0) {
        dut.rst_n = 1;
        dut.ena = 1;
        dut.ui_in = ui;
        dut.uio_in = (dut.uio_out & dut.uio_oe) | (stop << 1) | start;
        step();
        require((dut.uio_oe & 3) == 0 && (dut.uio_out & ~dut.uio_oe) == 0, "pin ownership");
        if (tick >= -1) require(dut.uio_oe == mask, "direction");
    }
    bool stopped() {
        const int mode = dut.uo_out >> 5;
        require(mode == 1 || mode == 3 || mode == 5, "illegal engine status");
        return mode == 5;
    }
    int read() {
        const int status = dut.uo_out, data = dut.uio_out;
        require(stopped(), "premature read");
        edge(0, 0, 0x66);
        const int pc = dut.uo_out;
        require(pc < 128 && (status & 31) == (pc & 31) && data == dut.uio_out, "latched read");
        return pc + 128*(data >> 2);
    }
    int trial(bool compare) {
        ++forks;
        int delay = -1;
        for (int i = 0; i < duration+3; ++i) {
            edge(i < duration);
            if (stopped()) {
                require(i >= 3, "early HALT");
                if (delay < 0) delay = i-3;
            } else require(delay < 0, "lost HALT");
        }
        int answer = -1;
        if (delay >= 0) {
            answer = read();
        } else {
            missed.save(dut);
            restore.load(dut, before);
            for (int i = 0; i < duration+3; ++i) edge();
            silent.save(dut);
            require(missed.same(silent), "miss did not rejoin exact silent state");
            ++rejoins;
        }
        if (compare) expected.check(answer, delay);
        restore.load(dut, before);
        return answer;
    }
};

}  // namespace capture
