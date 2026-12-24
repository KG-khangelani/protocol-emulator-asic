# E0093. A streaming USB token check using only five instruction types

20 December 2026 · [G19](../../docs/specs/token-stream.md) · [Reproduce](../../experiments/token_stream/README.md) · [Result](result.json)

**The program counter can hold the CRC state.** The 77-word program
calculates a USB token CRC-5 residue online for an arbitrary sequence of
strobed bits. A separate image recovers and unstuffs the bits from digital
OUT symbols. The demonstrated complete monitor costs three engines and
three stores. No single-engine general OUT implementation follows from
this construction.

## Accounting

| Program | Words | Public load clocks | Function |
|---|---:|---:|---|
| Line | 128 | 1,066 | SYNC, OUT PID, NRZI, stuffed reversals and framing |
| CRC | 77 | 646 | 32 possible residues, one good or bad pulse and rearm |
| Join | 13 | 118 | Exact field length, residue and framing |
| Total | 218 | 1,830 | Three separate stores, sequential load clocks summed |

Each configuration uses a subset of SET, WAIT, WAIT_PIN, LOOP and HALT.
[Wiring](../../experiments/token_stream/README.md) includes the four distinct
intermediate signals and the common clock. One strobe fans out to two chips.
The complete monitor needs service between packets. All the packet tests
used public pins and loader readback. There is no extra host computation
within a packet.

## Why the residue fits

The [compiler](../../experiments/token_stream/firmware.py) orders the
32 states so that each keeps one fall-through transition. In the reflected
register convention the zero-input edges form a 31-cycle and a self-loop
at zero. Choosing input one in states zero and one joins them into one
cycle. Each state costs one wait for a strobe and one conditional pin
check for data. The wrap consumes an extra clock. The strobe contract
allows for it. An idle interval ends the field.

The oracle uses polynomial long division and agrees with all five
[USB-IF examples](https://www.usb.org/sites/default/files/crcdes.pdf).
The [induction monitor](../../experiments/token_stream/crc.sv) uses a
separate MSB-first recurrence. Four-step k-induction passed for arbitrary
synchronized pin histories on the production engine with a fixed ROM.
It checks the specified observer including illegal-spacing behavior.
Good and bad markers, wrap and the HALT control were all reachable.
This proof covers the CRC component. The line and length parts have
finite trace evidence. The test suite also exercises 300 fields after
a single CRC load.

## Timing and controls

The 127-word trial lost lock after 11 bits at 203/6 clocks per cell
on valid field zero. One more word reacquires the known transition at
cell 12 counting from zero. Of 32 sampling phases the 23-tick offset
maximizes the conservative symmetric period margin, 44/75 clock about
100/3. The [calculation](../../experiments/token_stream/timing.py) bounds
the first and last sample of each cell against cumulative floor and
ceiling times. Its period interval is [753/23, 848/25] clocks. A
quantized ideal signal excludes analog noise, pad delay, metastability
and hub dribble.

| Campaign | Cases | Accepted | Rejected | Execution |
|---|---:|---:|---:|---|
| Original loss of lock | 1 | 0 | 1 | Four backends, expected failure |
| Selected normal and malformed packets | 68 | 36 | 32 | Four backends |
| All 16-bit fields at 100/3 clocks, three phases | 196,608 | 6,144 | 190,464 | Verilator RTL |
| All valid fields at 197/6 and 203/6 clocks, six phases each | 24,576 | 24,576 | 0 | Verilator RTL |

Icarus RTL, Verilator RTL, the qualified E0047 functional gates and the
repaired E0092 five-opcode gates each matched 1,383 edges before repair
and 95,128 with the selected images. The larger sweep totals **221,184**
packets. Of the 2,048 valid fields, 1,648 needed no stuffed reversal, 377
needed one and 23 needed two. In 16 fields a stuffed reversal came
immediately before SE0.

A 15-bit field with a valid CRC passed the line and residue checks.
Removing the final stuffed bit preserved the residue on another field.
The joiner rejected both. Other probes include missing and forbidden
symbols, every single-bit flip of one field and period extremes. This
narrows the [W16](../../docs/research/v1-capability-inventory.md) argument
about missing arithmetic hardware. It establishes no CAN support, CRC-16,
USB enumeration, physical link or fabricated-chip behavior.
