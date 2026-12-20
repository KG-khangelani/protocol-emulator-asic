# E0104. A serial decision selects the next SPI reply

20 December 2026 · [G32 contract](../../docs/specs/serial-spi.md) ·
[Measured record](result.json) · [Reproduce](../../experiments/serial_spi/README.md#replay-the-evidence)

**One 126-word load served 1,024 consecutive requests without a host
write or reset.** A nine-bit serial symbol selects TX0 for an even
number of ones and TX1 for odd. Each outcome enters its own SPI
service routine. Its retry address preserves the choice through
interruptions. The [compiler](../../experiments/serial_spi/firmware.py)
adds 36 words per decision leaf. The parity image takes 1,050 load
edges and leaves two words free.

## Timing and acceptance

Count public ticks from the low start of a 16-tick serial cell.
Sample nine data bits LSB first, then the stop at tick 168.
CS must be high at 169. READY rises at 172. The proved requester
selects at 182 after the complete frame and six idle ticks.

The SPI exchange is MSB first. Each of 16 half-periods independently
lasts 15 or 16 ticks. From selection, MISO updates four ticks after
each bit begins and MOSI is sampled at high age 2. Let E be the sum
of the half-periods. MISO releases at E+4. A 16-tick selected low
trailer precedes deselection. DONE replaces READY for one tick at
E+19 and all outputs release at E+20.

Read RX on `ui_in=0x62` at DONE. **RX-valid alone is unsafe.**
A malformed next stop left valid high and the earlier byte `69`
readable. The continuous simulation reads validity and data after
each completed exchange. It keeps the serial line idle during service
and through the return to listening.

## Induction and controls

The [parity monitor](../../experiments/serial_spi/bridge.sv) checks the
production engine, receive register and runtime selector after reset,
assuming correct fetch, continuous enable and synchronized inputs.
The two payload bytes are independently arbitrary and fixed. The
stream admits arbitrary symbols and widths, MOSI free outside each
sample, and repeated cuts followed by four parked and four idle ticks.
An uninterrupted exchange completes and rearms. A peer can keep retrying.

Bitwuzla induction passed at depth 12 for the stream and 25 for
arbitrary-pin safety. MISO releases after four high CS samples or 20
stationary selected SCK samples, plus two public synchronizer clocks.
The error handler may wait for deselection. BTORMC reached the second
interruption, successful retry and subsequent opposite choice at
steps 444, 711 and 1,167. Safety covers reached 200 and 223.
Redirecting the true path's DRIVE at word 85 to TX1 failed at step 193.

## Public replay

The [pin workloads](../../experiments/serial_spi/workloads.py) matched
on Icarus and Verilator production RTL, the submitted functional gates
and the [repaired seven-class netlist](../E0096-repaired-routes/result.json).

| Trace | Edges per implementation | Observations |
|---|---:|---|
| Continuous | 653,645 | 1,024 parity services and 256 printable-character services |
| Retry | 71,792 | 252 cut positions per decision, then one fresh completion per decision |
| Negative | 35,832 | 16 selected stalls, framing errors, missing requests and timing controls |
| Total | 761,269 | Includes loading and runtime reads |

The parity sequence alone occupied 472,064 edges after 65,545 idle
clocks. It covered all 512 symbols and every combination of slot and
request byte. Each slot served 512 requests. Reprogramming with a
128-word printable-ASCII rule took 1,066 load edges.

Worst abort release took six clocks. The 16 stalls reached ERROR
within 21. Selection at tick 170 delayed first drive to offset 5.
At 169 or 252 the target reported ERROR without driving. A low serial
sample at DONE caused HALT three clocks later. An original 80-tick
select timeout expired inside a 434-tick stop cell. Extending it to
`max(80, period // 2 + 16)` allowed that exchange to complete.

Only the period-16 parity image has the two induction results. This
service holds one decision and cannot queue concurrent traffic. The
gate replays have no delay annotation. Physical margins and live
peripheral behavior remain unmeasured.
