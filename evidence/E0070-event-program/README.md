# E0070 · Programmable event sequences

**Question.** Can the frozen chip run two input-dependent instrument fixtures with different error paths, using firmware compiled from a reusable description? Require exact public pin values and output enable on every simulated edge, release after every pulse, HALT by the computed bound, and identical results on both RTL simulators and the submitted netlist.

| Program | SRAM words of 128 | Longest observed path | Compiler upper bound |
| --- | ---: | ---: | ---: |
| Detector control fixture | 14 | 28 accepted edges | 28 |
| Redundant feed fixture | 13 | 15 accepted edges | 15 |

Ten input schedules or configurations ran on each of Icarus RTL, Verilator RTL and the submitted gate-level netlist. For each case the testbench loaded the program through public pins, checked every byte by readback, applied the input schedule and compared every execution edge against manually specified output windows and the expected first HALT edge. It also checked three further edges for a stable terminal condition. The three public trace files matched byte for byte. The independent timing assertions are in [the public-pin test](../../test/test_event_program_public.py), and [the report](report.json) contains the case names, measured HALT edges, image digests and trace digests.

The cases cover absent inputs, simultaneous eligibility, an input becoming visible on the last synchronized observation, the same input one clock late, and threshold cases in the second wait. A third pin map exercises an active-low condition with a zero timeout and two simultaneous outputs driven to opposite levels. Unit checks exercise invalid pin ownership, malformed programs, exact capacity and the first over-capacity image.

Run the following inside the project workbench at the checkout root. The verifier fetches and hash-checks the project's three pinned functional cell models. Use a fresh output directory.

```sh
python3 -m unittest discover -s test -p test_event_program.py -v
python3 experiments/event_program/verify.py --out build/event-pin-proof
cmp evidence/E0070-event-program/report.json build/event-pin-proof/report.json
```

The result covers the named digital workloads and input schedules. It does not measure silicon timing, continuous stream throughput, detector physics, satellite environmental tolerance or trading performance. The 20 frozen production inputs were checked before simulation. [Profile format and example programs](../../experiments/event_program/README.md)
