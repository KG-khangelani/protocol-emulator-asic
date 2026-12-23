# G62. Can one UART byte select a live I²C register and return its value?

20 December 2026. Use only the [B2 staged rows](staged-rows.md),
the existing public loader, two input registers and clock. Reuse
the [G56 transfer](compact-i2c.md). Preserve its bus timing, data
ownership, stretch freedom, all three negative ACKs and every timeout.
Do not add protocol hardware or require an intervening host access.

## Peer and loading

Load once with TX1 equal to twice an ordinary seven-bit address,
0x08 through 0x77. TX0 starts at zero. Keep the target and UART
peer isolated through programming and complete readback. Reconnect
an idle bus for the two disabled input flush edges. Run continuously
with no reset, pause or load. Use the [G2 digital model](p-i2c-controller-100k.md)
with a 20 ns core period and 5 ns raw ticks. A raw change strictly
after edge R reaches the engine on R+3.

| UIO | During service | Between bus transfers |
|---|---|---|
| 0, 1 | SCL, SDA with resolved feedback | Both released |
| 2…4 | G2 result marker | Released during UART output |
| 5 | UART request input | Idle high |
| 6 | Released during I²C | UART reply, idle pull-up |
| 7 | Released during I²C | READY when driven high, inactive pull-down |

Use 8N1, LSB first. Build separate images for P = 16 and 434
core clocks per bit. Require an idle-high input before READY.
Begin a request after READY, hold each cell for exactly P clocks
and return to idle through the next READY. There is no queue.
With a start just after R, check the start center at R+3+P/2,
the eight data centers at successive P-clock intervals and the
stop center one more period later. A high start center or low stop
center latches marker 4 and HALT. Ignore intermediate noise only
to the extent implied by these sampling rules.

## Bus and reply

Stage the UART byte A into TX0 only after a valid stop. Establish
the G2 idle marker at R+3+10P. Write A, issue a repeated START and
read an independent byte B. NACK and TIMEOUT retain literal sticky
HALT with the prescribed marker and bus release. Send no UART reply
on either error, even if an old or freshly committed RX byte is valid.
Recovery from HALT requires external intervention.

On success hold the OK marker at the G56 terminal time T for a
further 200 core clocks, then send B starting at T+202. After the
stop cell and an idle-high input, assert READY again. The peer can
submit another index without any host write. Test a separate image
with the same entry and bus rows and a literal HALT at T.

## Separating service completion from G2 acceptance

Apply the unchanged G2 oracle literally to the single-shot image.
The continuing program must run past a successful transfer. Its
success row holds WAIT through T+200. Check this hold before
substituting HALT for comparison. Preserve the measured raw state.

B2 internal staging cannot clear RX valid. Repeating after a
successful read necessarily violates the G2 initial invalidation
rule for separately loaded transactions. Retain that raw rejection.
Only for a comparison, mask old validity up to the current transfer's
commit, if any. Check raw RX and valid separately on every edge.
Use the fresh OK marker and the completed bus history to authorize
the UART reply. No error marker authorizes a byte.

Check the binary mapping and all live-data dependencies. Exercise
both RTL simulators and identified B2 functional gates through
the public pins. Include a continuous request stream, old and new
replies, delayed and missing clocks, malformed UART, sticky errors
and controls that make the wrong byte visible. Distinguish these
finite checks from deductions under specified row semantics. Exclude
electrical compliance, clock drift, arbitration and production changes.
