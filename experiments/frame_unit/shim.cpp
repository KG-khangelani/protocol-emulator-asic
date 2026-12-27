#include "Vtt_um_khangelani_protocol_emulator.h"
#include "verilated.h"
using Top = Vtt_um_khangelani_protocol_emulator;
double sc_time_stamp() { return 0; }
extern "C" {
void* chip_new() { auto* t = new Top; t->clk = 0; t->ena = 1; t->rst_n = 0; t->eval(); return t; }
void chip_free(void* p) { delete static_cast<Top*>(p); }
// One clock: the falling edge sees half, the rising edge sees uio. Returns uo | out<<8 | oe<<16.
unsigned chip_tick(void* p, unsigned ui, unsigned half, unsigned uio, unsigned rst_n) {
  auto* t = static_cast<Top*>(p);
  t->ui_in = ui; t->uio_in = half; t->rst_n = rst_n; t->eval();
  t->clk = 0; t->eval();
  t->uio_in = uio; t->eval();
  t->clk = 1; t->eval();
  return t->uo_out | (t->uio_out << 8) | (t->uio_oe << 16);
}
}
