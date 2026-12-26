// The OpenCores CAN controller with its own clock, ticked once per chip clock.
#include "Vcan_top.h"
#include "verilated.h"
double sc_time_stamp() { return 0; }
namespace {
struct Core {
  Vcan_top top;
  double ratio, phase = 0;   // controller clocks per chip clock
  int rest = 0;              // clocks until the register port may be used again
  bool open = false;
  unsigned data = 0;
  void clock() {
    top.clk_i = top.wb_clk_i = 0; top.eval();
    top.clk_i = top.wb_clk_i = 1; top.eval();
    if (open && top.wb_ack_o) {
      data = top.wb_dat_o; open = false; rest = 8;
      top.wb_cyc_i = top.wb_stb_i = top.wb_we_i = 0;
    } else if (rest) rest--;
  }
};
}
extern "C" {
void* core_new(double ratio) {
  auto* c = new Core; c->ratio = ratio;
  c->top.rx_i = 1; c->top.wb_rst_i = 1; c->top.wb_cyc_i = c->top.wb_stb_i = c->top.wb_we_i = 0;
  for (int i = 0; i < 20; i++) c->clock();
  c->top.wb_rst_i = 0;
  return c;
}
void core_free(void* p) { delete static_cast<Core*>(p); }
// Start one register access. It ends some clocks later: see bit 1 of core_tick.
void core_access(void* p, unsigned address, unsigned write, unsigned value) {
  auto* c = static_cast<Core*>(p);
  c->top.wb_adr_i = address; c->top.wb_we_i = write; c->top.wb_dat_i = value;
  c->top.wb_cyc_i = c->top.wb_stb_i = 1; c->open = true;
}
// One chip clock with this bus level. Returns TX | port busy<<1 | bus off<<2 | register value<<8.
unsigned core_tick(void* p, unsigned rx) {
  auto* c = static_cast<Core*>(p);
  c->top.rx_i = rx;
  for (c->phase += c->ratio; c->phase >= 1; c->phase -= 1) c->clock();
  return c->top.tx_o | (c->open || c->rest) << 1 | !c->top.bus_off_on << 2 | c->data << 8;
}
}
