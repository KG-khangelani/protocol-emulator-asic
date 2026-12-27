// Pins of the bench image, for sim.py. The FPGA pads and the controller share each net:
// a net that nobody drives takes the level of its pull.
#include "Vtt_fpga_top.h"
#include "verilated.h"
double sc_time_stamp() { return 0; }
extern "C" {
void* top_new() { auto* t = new Vtt_fpga_top; t->clk = 0; t->rst_n = 0; t->uio = 0; t->ui_in = 0xa7; t->eval(); return t; }
void top_free(void* p) { delete static_cast<Vtt_fpga_top*>(p); }
// host and host_oe: what the controller drives on uio. pull: level when released.
// Returns uo | uio level << 8 | FPGA output enables << 16 | nets where both drive different levels << 24.
unsigned top_eval(void* p, unsigned ui, unsigned host, unsigned host_oe, unsigned pull, unsigned clk, unsigned rst_n) {
  auto* t = static_cast<Vtt_fpga_top*>(p);
  t->ui_in = ui; t->rst_n = rst_n; t->clk = clk;
  unsigned level = 0, oe = 0, fight = 0;
  for (int pass = 0; pass < 3; pass++) {
    oe = t->uio__en; unsigned out = t->uio__out;
    fight = oe & host_oe & (out ^ host);
    level = (oe & out) | (~oe & host_oe & host) | (~oe & ~host_oe & pull);
    t->uio = level & 255; t->eval();
    if (t->uio__en == oe && ((t->uio__out ^ out) & oe) == 0) break;
  }
  return t->uo_out | (level & 255) << 8 | (oe & 255) << 16 | (fight & 255) << 24;
}
}
