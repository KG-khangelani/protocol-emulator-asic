# E0132. One extra write path makes the two-way exchange possible

24 December 2026 · [G57 contract](../../docs/specs/payload-exchange.md) ·
[G58 contract](../../docs/specs/staged-rows.md) ·
[D134](../../docs/decisions/0134-forward-live-bytes.md) ·
[Result](result.json) · [Reproduce](../../experiments/payload_exchange/README.md)

**A single 102-row B2 program receives an arbitrary byte A on UART, sends
A on SPI while receiving an independent byte B, and after the last data
clock either sends A again or returns B on UART.** [E0130](../E0130-payload-bound/README.md)
shows that no fixed B1 program can do this. B2 adds one write path from
scratch to TX0 and no engine state ([E0131](../E0131-staged-rows/README.md)).

## All byte pairs

One [compiled peer](../../experiments/payload_exchange/pairs.cpp) drives the
B2 RTL in Verilator and checks both GPIO bytes on every clock, with RX and
RX valid at each DONE. It never reads the device to choose a stimulus.

| Clocks per UART bit | Byte pairs | Accepted services | Requests | Checked clocks |
|---:|---:|---:|---:|---:|
| 16 | 65,536 | 131,072 | 196,608 | 108,658,704 |
| 434 | 65,536 | 65,536 | 131,072 | 628,686,842 |

At 16 clocks every pair runs twice from the same input prefix, once accepted
and once rejected then retried. The recorded inputs and the emitted SPI and
UART bits have the same digests as the histories and required outputs in the
E0130 counting argument. This is the exact task that B1 cannot do. At 434
clocks every request is rejected once, then retried with the complement of B,
using half widths from 7 through 16 and inverted data on unsampled ticks.

## Interruptions, limits and errors

[Directed peers](../../experiments/payload_exchange/workloads.py) add
1,501,484 public edges. Icarus and Verilator both matched the edge model on
all of them. Each row below ran at both bit periods.

| Challenge | Observation |
|---|---|
| Cut at every tick from 5 to the eighth fall, 360 per period | MISO released by the fifth raw high CS sample. The limit is six |
| 64 different rejected bytes in a row, then one accepted | The reply stayed A. UART returned only the accepted byte |
| Earliest and latest selection and retry | Served at both ends of both windows |
| 80 services with varied half widths | Every one of the 18 halves took each width from 7 through 16 |
| Start pulse that ends by the start sample | Ignored |
| Low stop bit and a sustained break | One ERROR pulse, then idle until RX rises |
| CS low at C+1 | ERROR with MISO released |
| No request, or none after a cut or retry | ERROR within the specified deadline |
| Clock stuck in each of the 18 halves | MISO released and ERROR at age 20, the limit |
| Trailer held selected | ERROR one tick before the limit and no DONE |

Every error case then completed a normal exchange without a reload.

## Where each transmitted bit came from

The [path check](../../experiments/payload_exchange/certificate.py) reads the
assembled bytes and follows both branches of every row to a fixed point.
On every path, all eight scratch lanes are freshly captured from the UART
pin before the first copy and from MOSI before the second. Each MISO bit
comes from the first copy since the current UART byte began. Each UART bit
comes from the second copy since the last READY. The host-loaded TX bytes
never reach a pin. This covers any number of cuts, retries and services
under the B2 row semantics that E0131 checked against the RTL. It says
nothing about timing.

Three altered programs ran on both simulators with A = `0x96` and
B = `0xa5`. The path check also rejects all three.

| Change | SPI replies | UART return |
|---|---|---|
| None | `0x96`, `0x96` | `0xa5` |
| First copy omitted | `0x37`, `0x37`, the host-loaded byte | `0xa5` |
| Second copy omitted | `0x96`, `0x96` | `0x96`, an echo of A |
| Second copy made before the decision | `0x96`, then `0xa5` | `0xa4` |

## Limits

No temporal proof of the complete service was attempted. Repeated-service
timing rests on the replays above. The UART peer uses exact clocks, so
oscillator error is untested. The simulators ran the archived tools of the
locked workbench (OSS CAD Suite 2026-07-29, checked by SHA-256) outside its
container. Gate-level behaviour and routed cost belong to G59. The
production design is unchanged.
