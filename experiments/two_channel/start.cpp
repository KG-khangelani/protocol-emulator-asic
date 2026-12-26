// The chip as it is after power-up: every register and memory bit is random. Also gives access without a clock.
#include "Vtt_um_khangelani_protocol_emulator.h"
#include "verilated.h"
using Top = Vtt_um_khangelani_protocol_emulator;
struct Chip { VerilatedContext context; Top* top; };
static unsigned pins(Top* t) { return t->uo_out | (t->uio_out << 8) | (t->uio_oe << 16); }
extern "C" {
void* chip_random(unsigned seed) {
  auto* c = new Chip; c->context.randReset(2); c->context.randSeed(seed); c->top = new Top(&c->context);
  c->top->clk = 0; c->top->ena = 1; c->top->rst_n = 1; c->top->eval(); return c;
}
void* chip_new() { return chip_random(1); }
void chip_free(void* p) { auto* c = static_cast<Chip*>(p); delete c->top; delete c; }
unsigned chip_still(void* p, unsigned ui, unsigned uio, unsigned rst_n) {
  auto* t = static_cast<Chip*>(p)->top;
  t->ui_in = ui; t->uio_in = uio; t->rst_n = rst_n; t->eval(); return pins(t);
}
unsigned chip_tick(void* p, unsigned ui, unsigned half, unsigned uio, unsigned rst_n) {
  auto* t = static_cast<Chip*>(p)->top;
  t->ui_in = ui; t->uio_in = half; t->rst_n = rst_n; t->eval();
  t->clk = 0; t->eval(); t->uio_in = uio; t->eval(); t->clk = 1; t->eval(); return pins(t);
}
}
