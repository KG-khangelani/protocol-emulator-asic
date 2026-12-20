// SPDX-License-Identifier: Apache-2.0
// Every onset from a complete public load. Verilator saves the pre-edge state
// of a quiet bank. After a missed pulse a byte-for-byte rejoin permits sharing
// the entire quiet suffix. No saved state bit is used to compute a timestamp.
#include "device.hpp"
using namespace capture;

namespace {
constexpr int horizon = 50000000;
constexpr int deadline = horizon + 8;
constexpr int first_alias = 781246;
constexpr int second_alias = 39062503;
constexpr std::array<int, 3> masks = {0, 12, 252};
using Codes = std::array<int, 3>;

// A direct address for each *observable* tuple. The slow miss maps to
// overflow and the medium miss to running. The phase copy must always hit.
int address(Codes c) {
    const int p = c[0], m = c[1], s = c[2];
    require(p >= 2 && p <= 126 && p%2 == 0, "phase symbol");
    require(m == -1 || (m >= 0 && m/128 < 4 && m%128 >= 11 && m%2 == 1), "medium symbol");
    require(s == -1 || (s >= 0 && s/128 < 64 && s%128 >= 23 && s%2 == 1), "slow symbol");
    require(m >= 0 || s >= 0, "both missed");
    const int medium = m < 0 ? 236 : (m/128)*59+(m%128-11)/2;
    const int slow = s < 0 ? 3392 : (s/128)*53+(s%128-23)/2;
    return (slow*237+medium)*63+(p-2)/2;
}

void run(VerilatedContext& context, std::istream& input, int limit, bool control) {
    std::array<std::unique_ptr<Device>, 3> bank;
    const char* names[] = {"phase63", "medium", "slow"};
    for (lane = 0; lane < 3; ++lane) bank[lane] = std::make_unique<Device>(context, names[lane], masks[lane]);
    for (int j = 0; j < 1066; ++j) {
        for (lane = 0; lane < 3; ++lane) {
            uint64_t word;
            require(bool(input >> std::hex >> word) && word < (1ULL << 42), "boot row");
            bank[lane]->boot(word);
        }
    }
    input >> std::dec;
    if (!control) for (auto& device : bank) device->expected.read(input);
    std::string trailing;
    require(!(input >> trailing) && input.eof(), "unexpected trailing data");
    for (tick = -7; tick < 0; ++tick)
        for (lane = 0; lane < 3; ++lane) bank[lane]->edge(0, tick == -1);

    int unique = 0, gaps = 0, distinct = 0;
    std::array<int, 9> medium{}, slow{};
    std::vector<bool> seen(control ? 0 : 63*237*3393);
    Codes collision{};
    for (tick = 0; tick < limit; ++tick) {
        if (!control || tick == first_alias || tick == second_alias) {
            Codes one{};
            for (lane = 0; lane < 3; ++lane) bank[lane]->before.save(bank[lane]->dut);
            // The pulse's first raw sample is sufficient on a direct hit.
            // Only a missed observation can change with later high samples.
            int last = 1, prior = -1;
            for (duration = 1; duration <= last; ++duration) {
                Codes codes{};
                for (lane = 0; lane < 3; ++lane) codes[lane] = bank[lane]->trial(!control);
                const int key = address(codes);
                if (control) {
                    require(codes[2] == -1, "alias requires slow miss");
                    if (tick == first_alias) collision = codes;
                    else require(collision == codes, "alias disappeared");
                    continue;
                }
                if (duration == 1) {
                    one = codes;
                    if (codes[1] < 0 || codes[2] < 0) { ++gaps; last = 9; }
                }
                if (codes[1] < 0) ++medium[duration-1];
                if (codes[2] < 0) ++slow[duration-1];
                for (int i = 0; i < 3; ++i)
                    require(one[i] < 0 || one[i] == codes[i], "later input changed a direct hit");
                if (key != prior) {
                    require(!seen.at(key), "two onsets with equal terminal observations");
                    seen[key] = true;
                    ++unique;
                    prior = key;
                }
                if (duration == last)
                    require(codes[1] >= 0 && codes[2] >= 0, "insufficient saturation length");
            }
            ++distinct;
        }
        for (lane = 0; lane < 3; ++lane) {
            bank[lane]->edge();
            require(!bank[lane]->stopped(), "quiet path stopped early");
        }
        if ((tick+1)%5000000 == 0) std::cout << "PROGRESS " << tick+1 << std::endl;
    }
    if (control) {
        require(distinct == 2 && limit > second_alias, "missing collision");
        std::cout << "ALIAS " << first_alias << ' ' << second_alias << ' '
                  << collision[0] << ' ' << collision[1] << ' ' << collision[2] << '\n';
    } else {
        require(unique == limit+gaps && distinct == limit, "incomplete enumeration");
        for (int i = 0; i < 9; ++i)
            std::cout << "MISSES " << i+1 << ' ' << medium[i] << ' ' << slow[i] << '\n';
        std::cout << "ENUMERATED " << distinct << ' ' << gaps << ' ' << unique << '\n';
    }
    if (limit == horizon) {
        for (; tick <= deadline; ++tick) {
            for (lane = 0; lane < 3; ++lane) {
                bank[lane]->edge();
                require(bank[lane]->stopped() == (lane == 2 && tick == deadline), "absence deadline");
            }
        }
        lane = 2;
        require(bank[2]->read() == 7+128*63, "wrong absence or slow miss");
        std::cout << "ABSENT -1 -1 7 63 " << deadline << '\n';
    }
    require(!context.gotFinish() && !context.gotError(), "unexpected model termination");
    std::cout << "CHECKED " << forks << ' ' << rejoins << ' ' << edges << '\n';
    for (auto& device : bank) device->dut.final();
}
}  // namespace

int main(int argc, char** argv) {
    try {
        require(argc == 4, "expected input file, number of onsets and control flag");
        std::ifstream input(argv[1]);
        int limit = std::stoi(argv[2]);
        require(limit > 0 && limit <= horizon, "bad horizon");
        VerilatedContext context;
        context.threads(1);
        run(context, input, limit, std::stoi(argv[3]) == 1);
        return 0;
    } catch (const std::exception& ex) {
        std::cerr << "tick " << tick << " lane " << lane << " width " << duration
                  << " failed: " << ex.what() << std::endl;
        return 1;
    }
}
