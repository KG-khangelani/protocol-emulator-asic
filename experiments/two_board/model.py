"""The hw_* functions of two_board/on_board.py on the simulated board."""
from experiments.frame_board import sim


class Hw(sim.Hw):
    def hw_room(self, name): pass

    def hw_probe(self):
        out = []
        for up in (7, 0): self.hw_pulls(up); self.w.cycle(300); out.append(self.w.now >> 29 & 7)
        return out

    def hw_park(self, level):
        self.w.machines = [m for m in self.w.machines if m.p is not self.prog["fpga_clock"]]; self.hw_level(level)

    def hw_level(self, level): self.w.clk = level; self.w.settle(); self.w.cycle(60)
    def hw_rst(self, low): self.w.rst = 1 - low; self.w.settle(); self.w.cycle(60)
