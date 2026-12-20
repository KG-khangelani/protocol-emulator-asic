# E0091. Three capabilities of the existing 128-word machine

20 December 2026 · [Measured record](result.json) ·
[Build and run](../../experiments/resident_io/README.md) ·
[Experiment contract](../../docs/specs/resident-io.md) ·
[Decision](../../docs/decisions/0095-resident-control.md)

The same physical design can run a persistent event handler, answer an
externally clocked SPI byte from TX0, or classify an arbitrarily long
sequence of serial frames. Each is a **separate load**. The working
memory for the serial decision is the program counter. No fixture changes
a production input, loads a new instruction during service or needs pad
feedback. This extends the dated [G7 inventory](../../docs/research/v1-capability-inventory.md).

## What ran

| Public top-level replay | Cases | Rising edges |
|---|---:|---:|
| Detector and feed | 146 | 112,168 |
| SPI, including earlier wrong result and retunings | 498 | 487,882 |
| Serial predicates | 10 | 265,306 |
| Total per complete backend | 654 | 865,356 |

Icarus and Verilator on production RTL, the functional E0047 netlist,
the E0072 seven-opcode RTL and its E0075 functional netlist matched every
vector. E0072 five-opcode RTL matched the detector, feed and serial subset
(377,474 edges). [E0092](../E0092-routed-controls/README.md) checks its
routed implementation and explains why the old routes need an electrical
qualification caveat. Gate simulation uses the checked PDK cell files and
SRAM models, with no delay annotation. Every vector includes top-level
status, output value and output enable. The loader reads back all bytes,
sets length and payloads, then gives the synchronizers two disabled clocks.

The larger sweeps below are separate. Public simulation includes the
loader, synchronization and memory. Engine proofs assume one reset, a
correct instruction on each fetch, continuous enable, no loader service
and the given synchronized inputs. The fixed-ROM harnesses do not prove
the SRAM or its loader. SHA-256 values in the record identify the actual
programs, inputs, tools and stimulus.

## G15. Recurrence is possible before HALT

The single-shot detector uses 14 words and 126 loading edges. The resident
one uses 17 and 152. It spends the extra instructions waiting for two
inactive samples at each response leaf and retrying an empty root wait.
It never tries to leave HALT while running.

```mermaid
stateDiagram-v2
    [*] --> Armed
    Armed --> Armed: no ready
    Armed --> Expose: ready
    Expose --> Latch: ACK in window
    Expose --> Alarm: no ACK
    Latch --> Drain
    Alarm --> Drain
    Drain --> Drain: ready held
    Drain --> Check: first inactive sample
    Check --> Armed: second inactive sample
    Check --> QuietHalt: ready returned too early
```

- With the external ready edge at t, exposure starts at t+3 and lasts
  seven clocks. A high ACK sample at offsets 9 through 14 gives two
  latch clocks. A six-tick ACK can therefore start as early as t+4.
  A late or missing ACK gives three alarm clocks starting at t+17.
- 300 successive requests ran without host service. A different 20-word
  program ran 300 primary / backup / missing decisions. Its extra request
  window input is essential for defining absence.
- In the early-ACK fixture, each ready width of 1, 2 and 5 was swept
  across separations 1–40. A second event at 15–40 was serviced. At 14
  the image halted released. At 1–13 the input was busy or merged.
  This boundary belongs to that response timing. A high input for
  65,600 ticks caused no repeat trigger. Busy events are not queued.
- A single-shot comparator saw one of two events. The restart control
  wrote TX0 on edge 18 and enabled immediately. Ready at offsets 1
  through 7 was serviced, including the first two offsets that a
  normal flush would occupy. At offsets
  8 through 10 the image halted quietly. Zero was a no-request control.
  Keep the two idle clocks in the interface contract.

## G16. Poll select while predicting the next clock edge

The 34-word program checks the previous SCK level, polls CS, then waits
for the new SCK level in a two-tick window. It checks CS again before
advancing the payload. A successful clock wait falls through. Only a
failed transaction takes the long jump that discards shift state.
[E0073 T3](../E0073-full-isa-sim-and-formal/README.md) still describes that jump.
It cannot exclude a program whose normal path never takes it.

| Minimum and maximum ticks per half | Words | Abort and fresh selection tests | Selected stalls |
|---|---:|---:|---:|
| 12–13 | 30 | 48 | 16 |
| 15–16 | 34 | 252 | 16 |
| 24–25 | 122 | 48 | 16 |
| 49–50 | 122 | 48 | 16 |

For the 15–16 profile, release took 4–6 external clocks in the 252 abort
cases. Reselection came after eight clocks. The 16 selected stalls halted
in 22 clocks. Missing final deselection took 88. Minimum digital MISO
setup and hold were 11 and 19 ticks. Time conversions assume a 20 ns
clock, so six ticks correspond to 120 ns. Pad turnoff remains unmeasured.
The first interval starts with select, MOSI holds through both halves of
each bit, and the final low trailer is 16 ticks. Require **DONE and HALT**
before trusting RX. A commit can precede the final falling edge.

An earlier same-size schedule silently returned `A4` for `A5` and raised
DONE when the peer's half-edge times were `floor(283·i/20)`. Two old-level
checks replace delays and turn this trace into a STALL. The record retains
the offending binary digest and interval list. The guard is not a general
detector of out-of-contract clocks.

Two independent Verilator sweeps covered all 65,536 byte pairs and all
65,536 binary half-period schedules. A separate 280-step bit-vector
check covers the **Cartesian product** on the engine, with eight
assertions and 32 symbolic choice bits (TX0, MOSI and 16 intervals).
This covers 4,294,967,296 complete exchanges under that fixed peer model.
It does not quantify over arbitrary MOSI changes, line glitches or aborts.

### What the extra hardware buys

The same 331 public probes ran on each archived implementation in RTL
and gates. For the fixed-width and mixed probes TX0 was `A5` and the
request was `69`. Both designs passed all 252 abort/reselect and 16
selected-stall cases. Worst abort was six clocks for both.

| Program | Widths delivered among 7–68 | `[12,50,13,25]` repeated four times | Worst stall |
|---|---|---|---:|
| 34-word existing semantics on seven opcodes | 15–16 | STALL | 22 |
| 88-word council extension | 7–66 | delivered | 72 |

The additional operation widens the tested clock window within one
image. The earlier [E0056](../E0056-spi-target-watchdog/README.md)
two-command experiment had a different clock contract.

## G17. Classify serial inputs with timed control flow

Each new bit chooses between the two residual truth tables for all
remaining suffixes. A zero-timeout pin check branches on the bit. Equal
delay paths place the next observation at the same instant. The
decision is a one-clock marker after the stop check. The program stores
no frame history and cannot recover the bytes later.

| Predicate | Words | Back-to-back frames | True / false |
|---|---:|---:|---:|
| Nine-bit even parity | 54 | 512 | 256 / 256 |
| At least five ones in eight bits | 85 | 256 | 93 / 163 |
| Nine bits with population in {0,1,5,7,8,9} | 121 | 512 | 182 / 330 |

For the 434-tick image the calculated integer peer interval is 415–455.
Both boundary probes delivered both decisions. At 414 and 456 the first
stop was rejected. The 16-tick versions use a high stop with a further
high check three clocks later. A low stop has its own error output.

The [layout algorithm](../../experiments/resident_io/serial.py) covers
residual functions by paths of compatible prefix restrictions. A maximum
matching in the transitive graph selects chains. An antichain with one
member per started path gives a lower bound on the copies in each layer.
The compiler emits that many copies, proving equality for the
**direct grammar**. Its word count is three entry words,
two per nonterminal copy, six per final copy and five shared exit words.
A later packing pass shares tails using zero-trip forward loops or
equal-cost waits. The direct lower bound does not apply to that larger
grammar. There is no global word-optimality claim.

| Input width | All count predicates | Direct fit | Largest direct | Largest packed | Raw decisions checked |
|---|---:|---:|---:|---:|---:|
| 8 | 512 | 512 | 120 | 97 | 131,072 |
| 9 | 1,024 | 630 | 144 | 121 | 524,288 |

The [checker](../../experiments/resident_io/certificates.py) walks the
raw binary for all 655,360 decisions. All 1,536 packed tables fit.
An eight-bit random table (seed 1729) required 308 words with this
compiler and was rejected. That is a compiler limit.

## Falsification and proof scope

Induction checked the detector, 16-tick parity and majority observers
and SPI safety against arbitrary synchronized inputs. SPI guarantees
include release after four high CS samples and release after twenty
stationary selected samples, with the selected watchdog halting within
93 samples. Add the two input stages for the corresponding pin bounds.
The five-opcode two-copy proof also allows arbitrary identical instruction
streams and differing payloads. Its PC, control and driven pins cannot
depend on TX0 or TX1. Repeating the claim on production failed at step 3.
A one-tick short exposure failed at step 10 and using TX1 instead of TX0
failed at step 6. The runner requires those counterexamples.

An exploratory PDR run was interrupted. The first SPI induction attempt
was inconclusive until reachable-state invariants were added as assertions.
The retained proof runs use Bitwuzla for induction and BTOR/BTORMC for
bounded exchange and cover witnesses. Earlier attempts receive no credit.
See the [runner](../../experiments/resident_io/run.py) and [result](result.json)
for exact solver modes, bounds, covers and tool versions.
