"""The bench of experiments/frame_board with the single-channel build of the 0x24 chip.

    python3 -m experiments.two_board build
    python3 -m experiments.two_board sim --suite full --out build/two_board/sim-full
    python3 -m experiments.two_board routed --suite full --out build/two_board/routed-full   (the image itself)
    python3 -m experiments.two_board tamper build/two_board/sim-full/terminal.log.gz
    python3 -m experiments.two_board run --board fpga-1 --suite full --out build/two_board/run
    python3 -m experiments.two_board check --suite full build/two_board/run/terminal.log.gz
    python3 -m experiments.two_board outside LOG   (sigrok's UART and CAN decoders on the log of a full run)
    python3 -m experiments.two_board faults        (faults in the simulated chip; every one must be caught)
"""
import gzip
import sys

from experiments.two_channel import rtl


def main():
    word = sys.argv.pop(1) if len(sys.argv) > 1 else ""
    chip = rtl.sources(channels=1, depth_bits=6)
    if word == "build":
        from experiments.frame_board import build
        return build.main(chip, "build/two_board")
    from experiments.two_board import plan
    if word in ("sim", "routed"):
        from experiments.frame_board import sim
        from experiments.two_board import routed
        from experiments.two_board.model import Hw
        if word == "routed": sim.model = routed.model
        return sim.main(plan, chip, Hw)
    if word == "check":
        from experiments.frame_board import check
        return check.main(plan)
    if word == "tamper":
        from experiments.frame_board import tamper
        from experiments.two_board.damage import CASES
        return tamper.main(plan, CASES)
    if word == "outside":
        from experiments.two_board.judge import outside
        rows = outside(gzip.open(sys.argv[1], "rt").read(), plan.make("full"))
        for name, good, count in rows: print("agrees " if good else "DIFFERS", count, name)
        print(f"{sum(r[1] for r in rows)} of {len(rows)} agree"); sys.exit(not all(r[1] for r in rows))
    if word == "faults":
        from experiments.two_board.damage import faults
        sys.exit(faults(chip) > 0)
    if word == "run":
        from experiments.frame_board import run
        return run.main(plan, "build/two_board")
    raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
