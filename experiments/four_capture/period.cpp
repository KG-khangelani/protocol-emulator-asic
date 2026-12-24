// SPDX-License-Identifier: Apache-2.0
// One complete quiet cycle per loaded device plus the startup transient.
// Only actual public observations index the two collision bitmaps.
#include "../eight_pins/device.hpp"
using namespace capture;

namespace {
constexpr int horizon = 50000000;
constexpr int warm = 8;
constexpr std::array<int, 6> periods{63, 62, 61, 239398, 59, 5};
constexpr const char* names[] = {"phase63", "phase62", "phase61", "medium",
                                 "phase59", "phase5", "shortened"};
using Boot = std::array<uint64_t, 1066>;
using Results = std::array<int, 5>;

struct Cycle {
    int period;
    std::vector<Results> columns;
    const Results& at(int t) const {
        return columns.at(t < warm ? t : warm+(t-warm)%period);
    }
    void measure(Device& device) {
        period = periods[lane];
        require(device.expected.period == period, "wrong image period");
        Image entry, end;
        int gaps = 0;
        for (tick = 0; tick < period+warm; ++tick) {
            if (tick == warm) entry.save(device.dut);
            device.before.save(device.dut);
            duration = 1;
            Results result{};
            result.fill(device.trial(true));
            if (result[0] < 0) {
                require(lane == 3, "phase copy missed");
                ++gaps;
                for (duration = 2; duration <= 5; ++duration) {
                    result[duration-1] = device.trial(true);
                    require(result[duration-2] < 0 || result[duration-1] == result[duration-2],
                            "different capture after first hit");
                }
                require(result.back() >= 0, "missing saturation");
            }
            if (tick >= period) require(result == columns.at(tick-period), "warmup mismatch");
            columns.push_back(result);
            device.edge();
            require(!device.stopped(), "quiet copy stopped");
        }
        end.save(device.dut);
        require(entry.same(end), "quiet period did not close on exact model state");
        std::cout << "CYCLE " << names[lane] << ' ' << period << ' ' << columns.size()
                  << ' ' << gaps << '\n';
    }
};

// Dense ordering of PC triples. No predicted residue, time, or halt edge
// enters these keys. A running medium adds one symbol to the four banks.
int phase(int code, int slots) {
    require(code >= 2 && code <= 2*slots && code%2 == 0, "invalid phase");
    return code/2-1;
}

int medium(int code) {
    if (code == -1) return 212;
    const int pc = code%128, count = code/128;
    require(code >= 0 && count < 4 && pc >= 12 && pc <= 116 && pc%2 == 0, "invalid medium");
    return count*53+(pc-12)/2;
}

using Bank = std::array<Cycle, 6>;
int triple(const Bank& bank, int t) {
    int prefix = 0;
    for (int i = 0; i < 3; ++i)
        prefix = prefix*periods[i]+phase(bank[i].at(t)[0], periods[i]);
    return prefix;
}

void enumerate(const Bank& bank) {
    const int p = 63*62*61;
    std::vector<bool> four(p*213), five(p*59*5);
    int four_count = 0, five_count = 0;
    std::array<int, 5> misses{};
    for (tick = 0; tick < horizon; ++tick) {
        const int prefix = triple(bank, tick);
        const auto& data = bank[3].at(tick);
        int prior = -1;
        for (int j = 0; j < 5; ++j) {
            const int key = prefix*213+medium(data[j]);
            if (data[j] == -1) ++misses[j];
            if (key != prior) {
                require(!four.at(key), "four-engine collision");
                four[key] = true;
                prior = key;
                ++four_count;
            }
        }
        const int key = (prefix*59+phase(bank[4].at(tick)[0], 59))*5+phase(bank[5].at(tick)[0], 5);
        require(!five.at(key), "five-engine collision");
        five[key] = true;
        ++five_count;
    }
    require(four_count == horizon+misses[0] && five_count == horizon, "incomplete coverage");
    std::cout << "MISSES";
    for (auto m : misses) std::cout << ' ' << m;
    std::cout << "\nFOUR " << horizon << ' ' << four_count
              << "\nFIVE " << horizon << ' ' << five_count << '\n';
}

void control(Device& device, const Bank& bank) {
    // Run the perturbed firmware up to the actual second onset. The same
    // three phase models must coincide, while the original medium differs.
    constexpr int a = 2213, b = 240479;
    int first = -1;
    for (tick = 0; tick <= b; ++tick) {
        if (tick == a || tick == b) {
            duration = 1;
            device.before.save(device.dut);
            const int answer = device.trial(false);
            if (tick == a) first = answer;
            else require(answer == first && first == 14, "missing shortened-slot alias");
        }
        device.edge();
        require(!device.stopped(), "unexpected shortened stop");
    }
    require(triple(bank, a) == triple(bank, b) && bank[3].at(a)[0] != bank[3].at(b)[0],
            "control does not distinguish schedules");
    std::cout << "ALIAS " << a << ' ' << b << ' ' << first << '\n';
}

void run(VerilatedContext& context, std::istream& in) {
    Bank bank;
    for (lane = 0; lane < 7; ++lane) {
        tick = -8;
        Device dut(context, names[lane], lane == 3 || lane == 6 ? 12 : 0);
        Boot boot;
        for (auto& word : boot) {
            require(bool(in >> std::hex >> word) && word < (1ULL << 42), "loader row");
            dut.boot(word);
        }
        in >> std::dec;
        for (tick = -7; tick < 0; ++tick) dut.edge(0, tick == -1);
        if (lane == 6) {
            control(dut, bank);
        } else {
            dut.expected.read(in);
            bank[lane].measure(dut);
        }
        dut.dut.final();
        require(!context.gotFinish() && !context.gotError(), "unexpected model termination");
    }
    std::string trailing;
    require(!(in >> trailing) && in.eof(), "unconsumed rows");
    enumerate(bank);
    std::cout << "CHECKED " << forks << ' ' << rejoins << ' ' << edges << '\n';
}
}  // namespace

int main(int argc, char** argv) {
    try {
        require(argc == 2, "expected input file");
        std::ifstream input(argv[1]);
        VerilatedContext context;
        context.threads(1);
        run(context, input);
        return 0;
    } catch (const std::exception& ex) {
        std::cerr << "tick " << tick << " lane " << lane << " width " << duration
                  << " failed: " << ex.what() << std::endl;
        return 1;
    }
}
