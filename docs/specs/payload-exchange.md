# G57. Exchange two live bytes across a reversible handoff

20 December 2026. Can [B1](timed-rows.md) act as a two-way
payload adapter? [The earlier service](rows-bridge.md) chooses one
of two preloaded responses. Here the UART sender supplies the actual
SPI reply. A decision *after* the eight SPI data clocks determines
which of two arbitrary bytes must be sent next.

Keep the qualified design and B1 immutable. First ask whether any
B1 program can do this. Measure subsequent experiments against the
same contract, and account separately for their hardware changes.

## Device and timing

Load one fixed image and fixed initial data before any traffic. Verify
the device ID. Use the ordered SRAM interface and its reset and
prefetch rules. Start in run mode after at least two idle input flush
clocks. Keep reset released, enable high and `ui_in` zero throughout
the exchange. A passive status read at DONE may check RX. It cannot
affect the inputs or supply the missing byte. No host writes, restarts,
elapsed-time input, pin loopback, decoder or per-message program change.

One clock means one enabled rising edge. Number ages from zero.
Logical age j refers to a raw peer sample at j. With the two input
stages, the machine consumes that sample at raw j+2 and changes
its output registers on that edge. In particular, a change at logical
age 2 must appear at **raw age 4**. Times below name raw clock edges
unless called logical. All signals are digital.

| UIO | Signal | Ownership |
|---|---|---|
| 0 | SPI clock SCK | Requester, idle low |
| 1 | MOSI and ninth-clock decision | Requester |
| 2 | Active-low CS | Requester, idle high |
| 3 | MISO | Device only during the specified reply |
| 4, 5 | Status, lower bit first | Device push-pull |
| 6 | UART TX | Device push-pull, idle high |
| 7 | UART RX | Sender, idle high |

Outside MISO drive, require output enable `0x70`. With TX idle
the output bytes are `0x40` idle, `0x50` READY, `0x60` DONE and
`0x70` ERROR. During MISO drive add enable `0x08` and the actual
reply bit on pin 3. Released output latches read zero. Allow no
other status, output or timing channel. The raw samples presented
to the device on 3…6 need not match its outputs. The all-zero
samples on these four input bits are explicitly legal. Use idle
input `0x84` for the fixed comparison.

## Accept a byte

Use separate exact-clock images for P = 16 and P = 434. Allow
at least eight raw idle ticks after the initial idle output becomes
visible. A UART input begins with a low start at S. Check start at
S + P/2. Capture byte A, least significant bit first, at
S + (i+1)P + P/2 for i = 0…7. Require a high stop at
C = S + 9P + P/2. Only these samples and the start onset are
guaranteed inside the frame. For the valid service keep CS high
through C+1. It is checked there. Show READY at C+4.

Let E = S + 10P and W = 1 + max(80, P/2 + 16). The first raw
falling CS edge L must be in **[max(E, C+12), C+2+W]**. Keep
UART RX high after the frame until the next permitted input.
No overlapping request or second queued byte is required.

## Exchange, retry or accept

Start SCK low at L. Supply eight mode-0 data clocks, then one
decision clock. Every low and high half independently lasts 7…16
samples inclusive. Send A on MISO, most significant bit first,
and receive an independent byte B on MOSI in the same order.

1. At each data low onset plus four, start driving its bit. Keep
   the last value until the next scheduled change, with no gap
   between data bits. Before the first drive leave MISO released.
   Only the MOSI sample two raw clocks after each rising SCK edge
   carries that input bit. All other MOSI samples may vary.
2. Let F denote the eighth falling edge, which begins the ninth
   low. Release MISO at exactly **F+4**, retaining READY with TX
   high. Leave it released for the entire rest of the attempt.
   At the ninth rise plus two, take MOSI high as ACK and low as
   retry. The choice has no earlier indication.
3. Let T denote the ninth falling edge. Hold selected SCK low
   on T…T+15 and deselect at D = T+16. On retry remain READY.
   On ACK show DONE at T+20 with RX valid and equal to B, show
   idle at T+21, and start a UART frame at U = T+21+P. Send
   one low start, B least significant bit first and one high
   stop, each exactly P clocks. Remain idle after the stop.
   Allow the next raw input start from U + 10P + 8 onward.
4. Before the decision clock begins the requester may interrupt.
   Replace any selected sample D from L+5 through the scheduled
   F inclusive with high CS. Hold SCK at the preceding level on
   D…D+3 and low from D+4. A cut at F replaces that falling edge.
   Release MISO by the sixth raw high CS sample inclusive. Keep
   READY. If F occurs selected, complete the entire ninth cycle
   and trailer. No interruption inside that cycle is required.
5. After a cut or explicit retry, hold CS high until a fresh
   selection L′ in **[D+8, D+W]**. Repeat with the same A and
   fresh arbitrary B. Permit any number of such attempts. An
   aborted or rejected B must never cause UART transmission or
   DONE. Ignore RX and its valid flag except at DONE.

## Fault controls

- Reject a high start-center sample and resume listening. A bad
  stop produces a single ERROR pulse, followed by idle. Require
  a high RX sample before looking for a fresh start after a
  sustained break. A low CS at C+1 must produce ERROR.
- With no request after valid acceptance, signal ERROR by
  C+2+W+4. After an interrupted or rejected request with no
  fresh selection, require ERROR by D+W+8.
- If a selected low or high half that began legally never ends,
  release MISO and signal ERROR by raw age 20 of that half.
  Also reject a trailer remaining selected through T+16 by T+20.
  Use held levels and no further coincident faults for these
  tests. No behavior is specified for arbitrary malformed traffic.
- On ERROR keep TX high and MISO released. Resume idle after the
  requester is idle. Allow eight more idle clocks before the next
  start. Do not silently serve a stale byte.

## What would refute the B1 exclusion?

Use even a single legal common-width timing, with all 65,536
independent pairs of A and B. Construct two possible continuations
after the release edge and compare their required pin observations.
Check every candidate source of future information, including the
synchronizer stages, the current memory read, the remaining count,
both data directions, GPIO state and raw targets outside the image.
A history-dependent signal that can influence future pin behavior
without violating the contract would invalidate an incomplete count.
Check the actual B1 RTL and include controls that break simplified
claims. A failed compiler or a few bad programs cannot exclude B1.

A follow-up may test a different device under a new ID. The proposed
`STAGE` modifier uses the reserved low operand bit of TAKE. On that
same enabled edge copy the **pre-edge** scratch byte to TX0. Perform
the ordinary TAKE bit update and optional RX commit from the **updated**
byte. Keep TX1 unchanged and add no state bits. Preserve unrelated
B1 behavior and the host/data-store precedence rules. This proposal
has no positive implementation or cost result in G57.
