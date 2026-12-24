# E0099. Two minimal instruction sets cover all 40 feasible subsets

20 December 2026 · [G26 contract](../../docs/specs/subset-frontier.md) ·
[Measured record](result.json) · [Reproduce](../../experiments/subset_frontier/README.md)

**Of the 512 subsets of v1, 40 can run the held-data SPI exchange and
472 cannot.** Every feasible subset contains `HALT`, `WAIT_PIN` and `SET`.
It also contains either `SHIFT_STEP` or both `DRIVE` and `SAMPLE`. The
two [programs](../../experiments/subset_frontier/program.py) below
establish sufficiency. Any superset can use the same binary unchanged.

| Minimal set beyond the three shared classes | Words used / free | Cold load edges | MOSI sample at 16+16 |
|---|---:|---:|---:|
| SHIFT_STEP | 114 / 14 | 952 | Low tick 2 |
| DRIVE and SAMPLE | 122 / 6 | 1,018 | High tick 2 |

There are 32 supersets of the first set and 16 of the second, with
eight in common. The counts at sizes four through nine are 1, 6, 13,
13, 6 and 1. The [census](../../experiments/subset_frontier/census.py)
assigns the first applicable exclusion or witness to each mask in
`operations.by_mask`. Of the 472 exclusions, 256 lack HALT, 128 more
lack input control, 64 more lack the required DONE transition and
24 more lack a receive path.

## One legal request forces the exclusions

Use one fixed program for every reply and request. Each of the 16
Mode-0 half-periods can last 15 or 16 clocks independently. MOSI holds
through both halves of each bit. RX starts invalid.
The host loads and reads back the program, sets the payloads and allows
two disabled clocks to flush the synchronizers. Execution then runs
continuously enabled without host intervention or pad feedback. The
proof permits either payload slot and early receive writes. A successful
HALT must leave the requested byte valid.

[E0097](../E0097-four-opcode-controller/README.md) established the HALT
requirement. The paired check here restricts `WAIT_PIN` only at valid
RUN issues. Without it, changing inputs leaves control, the next fetch
address and driven pins unchanged for the same instructions and payloads.
A fixed, correctly fetched program would then drive identically during a
continuing transfer and a required release on abort.

Take request `A5` with all 16 half-periods equal to 16 clocks. Count
the first enabled execution tick as zero. CS falls at 5, the first bit
begins then, MISO is enabled on 9 through 264, and a 16-clock low trailer
precedes deselection at 277. DONE rises at 280. HALT follows at 281.

**SET is necessary on this trace.** At the DONE step the synchronized
inputs are `04`. Only CS is high. A DRIVE auxiliary mask could set DONE
but would leave an active shift, preventing HALT on the next step.
A final SHIFT_STEP could finish the shift and set DONE, but it would
overwrite any earlier RX result. The last sampled bit of `A5` is one
in either order. Sampling CS would then require a prefix `1010` on that
same receive pin, impossible with a single low select interval.
The [DONE induction](../../experiments/subset_frontier/exclude.sv)
checks the actual engine and data store, including arbitrary payloads,
the transition to HALT and the absence of a write on HALT.

**An issued SHIFT_BURST cannot fit this trace.** Even at minimum period
two, a valid burst occupies its issue tick and the next 15 ticks.
Its output enables stay fixed after issue through the final waiting
step. Fault is sticky and cannot reach the required successful HALT.
The following conflicts cover all 282 possible issue ticks.

| Inclusive issue ticks | Conflict |
|---|---|
| 0–8 | MISO must turn on at 9 |
| 9–249 | A legal interruption immediately after issue requires release within six clocks |
| 250–264 | MISO must turn off at 265 |
| 265–280 | The burst blocks SET at 280 |
| 281 | The engine must issue HALT |

For the interruption argument, each alternative shares the entire
input history through issue. CS then rises with SCK parked for four
clocks, followed by four idle clocks and a fresh request. A burst already
started on the normal path must also have started on that prefix.
This excludes relying on a burst for this required exchange. Other
paths or programs may still use bursts.

Without a burst on that path, removing SHIFT_STEP and either phase
operation makes a receive write unreachable. The `NO_PATH` induction
checks the write strobe and RX valid bit. Together these arguments
complete the exclusions for this exact timing and status contract.

## Attempts to break the argument

Removing the input restriction exposed divergent fetches at solver
step 2. Allowing SET broke the DONE exclusion at step 11. Claiming
16 lost fetch ticks after burst issue failed at step 18. Allowing both
phase operations broke `NO_PATH` at step 17. The independent timing
enumeration left tick 265 open when the assumed busy interval lost
one clock or when the SET requirement was dropped. Omitting aborts
left 241 issue ticks open.

The [public probes](../../experiments/subset_frontier/workloads.py)
ran both programs on the `A5` necessity trace with reply `00` and all
252 interruption positions. Every reselect succeeded, with release
within six clocks. On a separate `A5` request, inverting one MOSI tick
at a time gave the following complete list of sensitive raw ticks,
numbered from selection.

| Program | Ticks that changed RX among 256 probes | RX with the first eight ticks of each bit inverted |
|---|---|---|
| Simultaneous step | 2, 34, 66, 98, 130, 162, 194, 226 | `5A` |
| Separate drive and sample | 18, 50, 82, 114, 146, 178, 210, 242 | `A5` |

Both programs completed the inversion test with the expected output
waveform. The 16-tick difference in sample time costs eight words in
these implementations. Changing MOSI inside a bit violates the held-data
premise. [E0100](../E0100-spi-aperture/result.json) studies that change.

## Scope of the digital checks

The split program matched the [E0097](../E0097-four-opcode-controller/README.md)
outcomes on the same 331 probes. It delivered fixed widths 15 and 16,
stalled on the remaining 60 and the uneven case, and passed 252 aborts
and 16 selected stalls. Worst abort release took six external clocks
and worst stall HALT took 22. The comparison scores protocol outcomes.
The complete observation hashes differ, as the public status byte
includes program counter bits.

Icarus RTL, Verilator RTL and the submitted functional gates each
matched 186,928 step and 340,498 split vector edges, **527,426 per
backend**. Verilator also ran 1,018 setup edges, bringing its vector
total to 528,444. It separately swept 65,536 byte pairs and 65,536
width schedules for the split program.
The 280-step symbolic check covered their Cartesian product. Stream
induction checked repeated legal interruptions and fresh completion.
For arbitrary synchronized inputs, recovery induction required release
after four high CS samples or 20 stationary selected SCK samples and HALT
by 93 stationary samples. Covers reached steps 15, 243 and 275 for the
stream and 8 and 22 for recovery.

The constructive engine checks assume correct ROM fetch and synchronized
inputs. Public replay exercises the loader, SRAM and two-stage sampling.
The netlist runs without delay annotation. These results classify
available operation classes for one digital workload. They do not
establish minimum code size, layout cost or timing on silicon.
