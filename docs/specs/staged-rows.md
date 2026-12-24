# G58–G59. Send a byte that arrived at run time

20 December 2026. Keep [B1](timed-rows.md) as a control. In a
separate implementation called B2, allow the current scratch byte
to become the source of future SEND operations. Test a complete
exchange with independent incoming and outgoing bytes, where a
requester can ask for an exact retransmission after the last data
bit. Exclude pin feedback, a second memory port and any assistance
by the host once running.

## Encoding and edge semantics

Keep the [ordered loader](dense-store.md), 255 addresses, host
protocol, reset, enable, synchronous prefetch and two input stages.
Both device ID selectors return `0xb2`. Accept only a checked
`rows255-b2` image. Set bit zero of a TAKE operand to encode STAGE.
This was an invalid encoding on B1. The other bits, input decision,
two destinations, lane and single-edge timing are unchanged.

On a valid, enabled STAGE edge in the active engine, use the
following simultaneous operations. All right-hand inputs are from
before the edge.

1. Write **old scratch** to TX0. Preserve TX1.
2. Replace the specified scratch bit with the synchronized input,
   just as for TAKE. If commit is set, write the **new scratch**
   to RX and set RX valid. Otherwise leave both RX fields alone.
3. Choose the next row with the ordinary ACT input test. Preserve
   every output value and direction. The following SEND sees the
   updated TX0, including on an immediate backward branch.

Keep the current one-byte scratch storage. Loading, loss of
readiness, chip reset, disable, terminal state or invalid fetch
must suppress the internal TX write. A chip reset clears the data
store even with enable low. Entering load mode resets the engine
and permits the same enabled host writes as B1. A host write to
either TX clears RX valid. Internal staging by itself leaves the
valid bit alone. Live selector reads do not suspend execution.

Programs targeting B1 cannot assume this behavior. For B1-valid
rows, check identical engine transitions given equal inputs and
state. Exercise every raw low half-word, both commit values,
simultaneous selector reads, chip and engine reset, all pin and bit
indices, immediate output, host and paused writes, and deliberately
wrong data ordering. Check the full loader and real SRAM address
invariant, including the held row during waits. Recheck the 50
engine bits and account for the complete data store.

## Service and acceptance

The application receives one LSB-first UART byte A, sends A on SPI
while receiving an independent MSB-first byte B, releases MISO and
uses a ninth clock to select retry or acceptance. A retry must send
A again and may replace B. Acceptance returns the latest B on UART.
Use a single program per cell period, including periods 16 and 434.
Use CS and SCK as ordinary external requester inputs. No queue, pin
loopback, reassembly per byte, extra shadow state or read/write
intervention by a host. Retain the previous SPI half widths from
7 through 16 and the two-register delay. Test parked interruptions,
retries, held or malformed inputs, timeout and subsequent progress.
Freeze detailed peer timing separately before running the service.

Check arbitrary byte pairs under one fixed trace family, vary clock
widths and histories with independent stimuli, and compare both RTL
simulators against an edge model and pin-level expectations.
Use formal checks to cover branches reached under repeated service
and to falsify stale or prematurely replaced replies. Distinguish
the hardware result from any assumptions on peer timing.

For G59 keep the 8×4 footprint, 49,488.5 µm² SRAM, 20 ns timing
target and electrical limits of the B1 comparison. Run matched
physical and equivalence checks and a functional gate replay. Count
any repairs. No alteration to a qualified input or the submission.
