# G52–G55. Can a table of timed transitions replace the sequencer?

20 December 2026. Treat the temporal VM as one hypothesis. Test a
second organization with the same SRAM macro, clock constraint,
physical outline and public pins. The question is which state has to
survive between two edges. Price the loss of implicit fall-through, the
single counted loop, remembered shift metadata and the separate
successor adder. Keep the older engines and evidence unchanged.

## B1 interface

Use the [ordered store contract](dense-store.md) and loader including
every read selector and error response. Device ID is `0xb1` in both
register views. Target `rows255-b1` only. The program is a table of
1…255 little-endian 32-bit rows. Fetch row 0 after restart. Every
transition, including a self-transition, names its exact successors.
No PC increment, stack or saved instruction. A waiting row rereads
the same SRAM address until it exits. Test that the prefetch always
matches, including after disable and transitions to the same row.

The engine holds an 8-bit PC, a two-bit public state, an unsigned
16-bit remaining time, eight output values, eight enables and one
8-bit scratch register. That is **50 declared bits**. Both synchronized
inputs and the two TX and one RX bytes are outside the engine, exactly
as in the A series. No derived clocks or second memory port.

The public states are run (0), waiting (1), halted (2) and faulted (3).
Engine reset has priority over enable. Asserting system reset, entering
load mode or losing program readiness resets engine state and pins on
the edge. The existing data registers keep their own loading rules.
Otherwise a disabled edge freezes all engine state and suppresses any
write. Input synchronization continues. All counts below are in enabled
clocks and include the issue edge. A completed row sets RUN at its
destination, executed next edge. A terminal row stays at its own
address. An invalid instruction fetch or an invalid encoding faults
and releases all pins. A raw out-of-range destination faults on fetch.
Only give the assembler in-range addresses, including unused targets.

## Row format

Bits 31…24 select the next PC on a true result and 23…16 on a false
result. PORT repurposes the false destination as a mask. Bits 15…13
select synchronized input A. Bits 12…11 select a
rule. Bits 10…0 define the remaining operands.

| Rule | Bits 10…0 | Result and timing |
|---|---|---|
| 00 AT | Bit 10 reserved zero. Bit 9 is scale and 8…0 are n | On clock C, test A high. Ignore earlier pin values. |
| 01 UNTIL | Bit 10 is desired level. Scale and n as above | True on first matching A, including clock C. False on expiry. |
| 10 WATCH | Bit 10 selects dwell. 9…7 select B. 6 and 5 are levels a and b. 4 is scale and 3…0 are n | Test a veto and an event, or require two levels to persist. |
| 11 ACT | 10…8 action, 7…0 operand | Apply an update on this edge, using A high as result unless specified. |

For AT and UNTIL, C is n+1 or 128(n+1) if scaled. For WATCH it
is n+1 or 8(n+1) if scaled. The largest count is 65,536 and thus
the largest *remaining* count after issue is 65,535. No hidden exit
cycle. On intermediate edges decrement the remaining time and hold
PC, pins, scratch and result registers unchanged. At expiry test the
current synchronized samples, including immediately after a pause.

- **WATCH event** gives false immediately if B equals b, even if A
  matches. Otherwise A equal to a gives true. With neither, wait
  through clock C then return false.
- **WATCH dwell** gives false immediately if B equals b or A differs
  from a. Otherwise give true on clock C. Simultaneous expiry and a
  violation give false.

The ACT forms make the input test and a single update simultaneous.
Single-pin updates leave the other seven pins untouched. Releasing
a pin clears its stored output value. Open drain only enables a zero.
Programs and tests must enforce pin ownership. Nothing enforces
external pull-ups, settling or contention in silicon.

| Action | Operand and effect |
|---|---|
| 0 MARK | Set all eight output values and enables to operand. Unmarked pins release. |
| 1 PIN | 7…5 choose output. 4…2 reserved zero. 1…0 are release, push low, push high, reserved. |
| 2 SEND | 7…5 output, 4…2 bit index, 1 selects TX1 over TX0, 0 selects open drain over push-pull. |
| 3 TAKE | 7…5 input, 4…2 bit index, 1 commits the updated scratch byte to RX and sets valid. Bit 0 reserved zero. |
| 4 REPEAT | Test scratch equal to operand. On equality clear it and return true. Otherwise increment it modulo 256 and return false. |
| 5 LITERAL | Replace scratch with the operand. |
| 6 HALT | Zero operand only. Retain all pins and scratch and stay halted. |
| 7 PORT | A selector must be zero. Use 23…16 as all enables, and the operand masked by those enables as all output values. Unconditional true result. |

**First design correction.** The initial RTL left action 7 reserved.
That version cannot begin G31 with two driven zero status bits on
its first edge. MARK makes values and enables identical. PIN and SEND
change only one output. Every other operation leaves both released.
The I²C outcome code has the same problem with three simultaneous
enables. PORT trades the second destination for eight enable bits.
No new state. Include the cost of this correction in all comparisons
and retain a synthesis control for the rejected version.

Scratch is shared between counting and capture. TAKE writes only
one designated bit. No implicit clearing, automatic bit position,
serialization or overwriting of an uncommitted RX byte. A program can
therefore unroll bit indices in either order and decide when an RX
value becomes public. The caller owns the lifetime of partial data.

## Experiments and falsifiers

1. **G52** Implement the table and public loader, assembler, logical
   model and exact RTL. Check every low half-word coding, both
   destination choices, all durations, expiry coincidences, invalid
   rows, pauses, resets, loading, sticky terminal behavior and arbitrary
   addresses at the actual top. Include incorrect decoders, stale
   captures, PC alias, shadow waits and missing-veto controls. Verify
   state count. Characterize any capabilities intentionally lost.
2. **G53** Recover the [A3 workload](timed-choice.md) including full
   nine-bit command map, arbitrary live bytes, single-tick captures,
   parked retries, noise sweep and nonserial use. Also run the
   [sixteen-frame training program](uart-training.md) and the
   [last-tick SPI task](spi-deadline.md) with no per-payload assembly.
   Test whether the old 22-sample stationary limit can improve while
   keeping the original 15/16-clock success waveform. Preserve any
   changed acceptance boundary explicitly.
3. **G54** Use the same IHP flow to price the actual B1 implementation.
   Retain failed attempts, test both logic correspondence and public
   gate behavior, and compare at the same area and timing accounting
   boundaries. A smaller design is useful only if the constrained
   tasks actually work. No changes to qualified production inputs.
4. **G55** Try the open-drain controller cases from [G43](seven-i2c.md)
   including a repeated START, every single-byte payload, all NACKs,
   stretched SCL and observations at the final allowed instant. Give
   wire-level differences and controls. This is an independent test
   of the timing representation and the shared scratch register.

No general minimum follows from a small row count, a short list of
rule names, a single place and route, or the absence of an operation
whose effect can be synthesized another way.
