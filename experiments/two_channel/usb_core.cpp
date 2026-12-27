// The usb_hid_host core with its own clock, ticked once per chip clock.
#include "Vusb_hid_host.h"
#include "verilated.h"
double sc_time_stamp() { return 0; }
namespace {
struct Core {
  VerilatedContext context;
  Vusb_hid_host* top;
  double ratio, phase = 0;   // core clocks per chip clock
  unsigned reports = 0;
  unsigned char last[8] = {};
  void clock() {
    top->usbclk = 0; top->eval();
    top->usbclk = 1; top->eval();
    if (top->kbd_report) {
      unsigned char k[8] = {top->kbd_modifiers, 0, top->kbd_key1, top->kbd_key2, top->kbd_key3, top->kbd_key4, top->kbd_key5, top->kbd_key6};
      for (int i = 0; i < 8; i++) last[i] = k[i];
      reports++;
    }
  }
};
}
extern "C" {
void* core_new(double ratio) {
  auto* c = new Core; c->ratio = ratio; c->top = new Vusb_hid_host(&c->context);
  c->top->usbrst_n = 0; c->top->usb_dp_i = c->top->usb_dm_i = 0;
  for (int i = 0; i < 200; i++) c->clock();
  c->top->usbrst_n = 1; c->reports = 0;
  return c;
}
void core_free(void* p) { auto* c = static_cast<Core*>(p); delete c->top; delete c; }
// One chip clock with this level (D+ | D-<<1). Returns the core's D+ | D-<<1 | drives<<2.
unsigned core_tick(void* p, unsigned level) {
  auto* c = static_cast<Core*>(p); auto* t = c->top;
  t->usb_dp_i = level & 1; t->usb_dm_i = level >> 1;
  for (c->phase += c->ratio; c->phase >= 1; c->phase -= 1) c->clock();
  return t->usb_dp_o | t->usb_dm_o << 1 | t->usb_oe << 2;
}
// A device is plugged in and the core waits before its first bus reset. Nothing else happens on the line but
// keep-alives, so the chip need not run. Returns the chip clocks until the reset has begun, or 0 after `limit`.
unsigned core_until_reset(void* p, unsigned limit) {
  unsigned low = 0;
  for (unsigned n = 1; n <= limit; n++) {
    unsigned host = core_tick(p, 2);
    low = host == 4 ? low + 1 : 0;       // both lines low: a keep-alive takes 80 clocks, a reset 600,000 and more
    if (low == 200) return n;
  }
  return 0;
}
// Slots in use | kind of the device<<4 | error<<7 | full speed<<8 | number of reports<<9; the last report goes to `out`.
unsigned core_state(void* p, unsigned char* out) {
  auto* c = static_cast<Core*>(p); auto* t = c->top;
  for (int i = 0; i < 8; i++) out[i] = c->last[i];
  return t->dev_connected | t->dev_type << 4 | t->conerr << 7 | t->dev_fs << 8 | c->reports << 9;
}
}
