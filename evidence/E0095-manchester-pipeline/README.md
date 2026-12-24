# E0095. Manchester at three clocks per half and a complete fixed frame at two

20 December 2026 · [G21–G22](../../docs/specs/manchester-pipeline.md) · [Reproduce](../../experiments/line_rate/README.md) · [Result](result.json) · [D98](../../docs/decisions/0098-manchester-and-frame-timing.md)

**An extra pin cuts the arbitrary-byte Manchester schedule from five
clocks per half to three.** With different firmware the same frozen
engine emits a complete 576-bit digital test packet in 2,304 clocks.
That second result depends on a known payload and a host-computed frame
check sequence (FCS). Neither exercise evaluates an Ethernet PHY.

## G21. Prepare the next bit while sending the current bit

The [E0076 model](../../tools/temporal_compiler.py) requires
`H = w_sync + 4` with `w_sync ≥ 1`. Its one-pin transmitter first drives
the bit, then waits for readback before selecting the complement. In
the [new compiler](../../experiments/line_rate/pipeline.py), the current
bit is already known from the path taken through the program. The next
bit uses a separate pin. The following six clocks cover an interior bit.

| Tick | Executed action | UIO 0 |
|---:|---|---|
| 0 | SET the first level | First half starts |
| 1 | DRIVE the next TX0 bit on UIO 1 | Hold |
| 2 | SAMPLE the unused UIO 2 to advance the shifter | Hold |
| 3 | SET the opposite level | Second half starts |
| 4 | WAIT_PIN on synchronized UIO 1, skip on mismatch | Hold |
| 5 | One of two adjacent zero-count LOOPs selects the next bit's code | Hold |

The prefix primes the first decision. The last bit takes a balanced
exit. The binary uses exactly the [seven-operation subset](../E0072-isa-pareto-ablation/README.md).
Data changes through a single TX0 write. TX1 is immaterial. Every run
ends with both outputs released.

| Format | Words | Cold load clocks | First data tick | Release | HALT | Correct bytes |
|---|---:|---:|---:|---:|---:|---:|
| [Thomas](../E0071-manchester-cdr/README.md), MSB first | 123 | 1,026 | 24 | 75 | 76 | 256/256 |
| Ethernet prefix and first octet, LSB first | 127 | 1,058 | 385 | 433 | 434 | 256/256 |

Tick zero is the first enabled execution edge. Thomas uses 12 low
clocks, sync bits `1,0` and three trailing low clocks. The Ethernet
image starts its prefix on tick 1. Both emit exactly 48 data clocks.
The bit rate during emission is `f_clk / 6`, or 8⅓ Mbit/s at the
50 MHz target. A hypothetical 60 MHz gives 10 Mbit/s. Including one
write, two disabled flushes, the prefix and HALT costs 80 or 438 clocks
per fresh byte respectively. This precludes inferring continuous
payload throughput from the symbol rate.

The [functional bench](../../experiments/line_rate/rate.sv) uses 16,667 ps
for the byte tests and 25,000 ps for the complete frames. Its checks
count rising edges. The STA experiment uses a separate period below.

The [bounded check](../../experiments/line_rate/pipeline.sv) used the
production engine and synchronizer, an assembled ROM, arbitrary TX0,
unrestricted TX1 and arbitrary unused inputs. BTORMC passed through
depths 82 and 440. With a one-clock feedback delay it found a mismatch
at step 27. In the Thomas pin sweep the delay delivered `TX0 >> 1`
and stuck-low feedback delivered zero. Both controls corrupted 255 of
256 bytes despite retaining valid Manchester transitions.

## What the 60 MHz timing experiment measures

[OpenSTA 2.7.0](timing/timing.json) read the E0047 routed netlist,
nominal SPEF and matched cell and SRAM libraries. The
[runner](../../experiments/line_rate/timing.py) checks the archive and
extraction hashes, then changes only the clock period in a disposable
SDC copy from 20 ns to 16.666666667 ns. The original 4 ns I/O delays
and 0.25 ns clock uncertainty remain in effect. The first two columns
are worst slacks over the original modes. All numbers are in ns.

| Corner and raw log | Setup | Hold | Return path lower bound | Return path upper bound |
|---|---:|---:|---:|---:|
| [Slow, 1.08 V, 125 °C](timing/nom_slow_1p08V_125C.log) | 2.262552 | 0.668029 | −0.952142 | 14.225394 |
| [Typical, 1.20 V, 25 °C](timing/nom_typ_1p20V_25C.log) | 5.552734 | 0.323277 | −0.485538 | 15.034578 |
| [Fast, 1.32 V, −40 °C cells, −55 °C SRAM](timing/nom_fast_1p32V_m40C.log) | 6.559730 | 0.120791 | −0.229925 | 15.507421 |

For the last two columns only, fix `ena=rst_n=1` and `ui_in=0`.
Identify the UIO 1 value and enable flops (`_7230_`, `_7238_`) and first
synchronizer flop (`_7340_`). Using the path arrivals and input slacks
at the modeled slew and load gives the following estimate for the
additional time from output ports back to the input port.

- Setup permits `4 + input_setup_slack − max(value_arrival, enable_arrival)`
  on the max paths. At slow this is `4 + 12.030555 − 1.805161 = 14.225394`.
- Hold requires at least `4 − input_hold_slack − min(value_arrival, enable_arrival)`
  on the min paths. A negative lower bound allows zero additional delay
  in this model.

The output driven at tick 1 must reach the first input stage by tick 2.
The **14.225394 ns** tightest allowance is conditional on those block
models. The pad, routing outside the block, real load, skew and input
slew remain unmeasured. Timing closure of that physical loop and a
60 MHz operating rating remain open.

## G22. Precompute a complete test packet

The [frame builder](../../experiments/line_rate/frame.py) emits seven
`55` octets and `D5`, then a 64-octet frame. It uses broadcast destination,
local unicast source `FE:FF:FF:FF:FF:FF`, experimental EtherType `88B5`,
46 copies of one payload byte and four FCS octets. The frame and checksum
fields follow [Microchip AN1120 pp. 6–8](https://www.microchip.com/content/dam/mchp/documents/OTH/ApplicationNotes/ApplicationNotes/01120a.pdf#page=6).
[RFC 9542 §3](https://www.rfc-editor.org/rfc/rfc9542.html#section-3)
lists the local experimental types.

Each octet goes out LSB first. One rises at the midpoint and zero falls,
as in [AN1120 pp. 14–15](https://www.microchip.com/content/dam/mchp/documents/OTH/ApplicationNotes/ApplicationNotes/01120a.pdf#page=14).
At two clocks per half and an ideal 40 MHz, the 576 bits take 57.6 µs.
Two one-clock trigger pulses on UIO 3 separated by 2,688 clocks produced
two identical transmissions on UIO 0 after one load. The line drives four
clocks after each trigger and is released for 384 intervening clocks
(96 bit periods, 9.6 µs). No host service occurs between the packets.

| Strategy | Fills fitting 128 words | Words | Cold load clocks | Bursts per frame | Frames checked |
|---|---:|---:|---:|---:|---:|
| GPIO literals and loops | 33/256 | 101–128 | 844–1,066 | 0 | 66 |
| Rotated slot pair | 256/256 | 86–120 | 720–1,000 | 92–98 | 512 |
| All window pairs for fill `55` | 1/1 | 77 | 646 | 6 | 2 |

Cold load includes write, readback, bank selection, setup and idle
flushes. For W words the [plan](../../tools/assembler.py) costs
`8W + 2 ceil(W/8) + 10` clocks. Each fill was compiled separately.
The 256 rotated images have 256 distinct instruction digests in
`fills.json`. Trigger timing is the only runtime choice exercised
for the loaded frame. Changing the payload, source or encoded slots
can invalidate the FCS or the waveform.

The compiler minimizes words over a pruned set of actions. It tracks
the half-bit offset, next slot and whether a literal can surrender one
delay clock to dispatch a loop. Loop bodies are unnested and at most
31 words. Bursts emit eight pre-encoded half-bits. An even burst count
restores the slot order on the next trigger. Repeat detection keeps
maximal runs and can skip longer periods. The measured sizes are
constructive upper bounds for accepted images.

- Fill `55` costs 111 GPIO words or 110 with rotated slots. Trying all
  1,681 ordered pairs of the 41 distinct eight-half-bit windows found
  77 words with `TX0=A6` and `TX1=65`. The FCS octets are `B5 21 6A 6A`.
- Fill `69` costs 131 GPIO words and overflows. The rotated version fits
  in 106 words. Payload octets `00` through `2D` in sequence require
  544 words in the searched layout. No general lower bound follows.
- The header also matters. An additional model probe with
  `frame --strategy rotate --source 0223456789ab --fill 0x55` rejects a
  175-word layout. This probe is separate from the retained fill survey.
- A [supplementary model test](../../test/test_line_rate.py) with GPIO
  fill `55` and rotated fill `69` loses the second trigger at spacing
  2,686. At 2,687 the guard halts released on tick 2,690. At 2,688 both
  frames start on schedule at ticks 4 and 2,692. The HDL survey uses
  the last spacing.

## Verification boundaries

The host uses `zlib.crc32` from destination through payload, appending
the result low byte first. The [wire decoder](../../experiments/line_rate/oracle.py)
independently checks half widths, midpoint inversions, all fields and a
bitwise remainder over destination through received FCS. It starts at
`FFFFFFFF`, shifts left with polynomial `04C11DB7` and requires `C704DD7B`.
The survey digests one decoded packet per pair after comparing both.
Malformed edge, changed FCS and truncated-symbol controls are in the
[test suite](../../test/test_line_rate.py).

Icarus RTL, Verilator RTL and the E0047 functional gates each matched
**1,996,414 public edges** across the byte and frame tests, including
all **580 frames**. The [E0092 five-operation gates](../E0092-routed-controls/README.md)
matched the GPIO cases alone, 211,084 edges. The public simulations
include load and readback. The procedure initially encountered a
Verilator delay diagnostic and an output-directory collision. The
retained run used explicit nonzero delay branches and a fresh directory.

No physical pad readback, differential signaling, link pulses, analog
idle, collision handling, arbitrary-frame MAC, or fabricated behavior
was demonstrated. No network traffic was sent.
