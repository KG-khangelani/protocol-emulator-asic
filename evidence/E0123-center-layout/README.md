# E0123. Exact cost of a centered byte reply on A2

20 December 2026 · [G51](../../docs/specs/center-layout.md) ·
[Counting proof](../../experiments/center_layout/PROOF.md) ·
[Results](result.json) · [Replay](../../experiments/center_layout/README.md) ·
[Decision](../../docs/decisions/0125-center-layout.md)

**A centered byte classifier needs at most 190 decision words in
this layout. One table needs all 190.** The two fixed SPI services
and framing code add 91. That leaves the worst case 26 words over
A2 capacity. The original G48 example costs five fewer. At depth
five, five isolated pairs in the new example each need one extra
delay address beyond the test's fallthrough.

| Table | Centered tests | Delays | Centered A2 with SPI | Aligned A2 | Timed A3 |
|---|---:|---:|---:|---:|---:|
| Full A2 example | 69 | 95 | 255 | 234 | 165 |
| Worst centered example | 77 | 113 | 281 | 250 | 173 |
| G48 pressure | 77 | 108 | 276 | 250 | 173 |
| Earlier seed 1729 | 72 | 99 | 262 | 241 | 169 |

The aligned compiler relies on stable cells. A3 uses a different
instruction. The centered A2 price assumes fresh PC control, fixed
service and no overlap between classification and service. Other A2
schedules remain open. The program changes with the table. TX0 and
TX1 stay independently writable.

## Binaries and rejection controls

The [raw decoder](../../experiments/center_layout/certificate.py)
checks every command for the four tables at periods 8, 16, 434 and
512. That gives 4,096 decoded routes. Only the full-size example
includes the two SPI services in this check. For every oversized
source the dense assembler rejects word 256. The same decision
subgraph is then assembled with two marker outputs, using 211 words
for the worst case. The model executed the legal worst-case harness
for all commands at period 16 and eight examples at 434, totaling
80,266 clock edges. No oversized image was executed.

The complete 255-word image reaches PC 254 on command `0x02`.
Its READY instructions are at PCs 168 and 209. The checker compares
both service bodies with the G32 binaries after address relocation.
Assembly warns about backward branches. The decoder checks strictly
advancing sample times even when a branch goes to a lower address.

[Host tests](../../test/test_center_layout.py) enumerate all 4,096
directed simple graphs on four vertices without self-edges, including
opposite pairs. Brute force over endpoint choices agrees with both
matching and component pricing. Of 256 changes to a single entry in
the full-size table, 146 still fit and 110 overflow. Twenty need
exactly 256 words, including the flip at command `0x0b`.

At period 16 the binary test changes each of the 128 data ticks in
each command. All 30,720 off-center changes preserve READY time and
reply choice. Of the 2,048 center changes, 988 select the other
reply, exactly as specified by the edited command. Additional
controls change a delay, enable a second serial observation, reverse
one predicate, alter PC 254 or send the wrong payload. The checker
rejects all five.

## Public RTL

Icarus and Verilator both matched the A2 behavioral model on
**418,625 clock edges** through the public top. The first load and
readback took 1,709 edges. One uninterrupted batch covered all 256
commands, all 512 class/request pairs and both payload choices while
inverting every off-center data tick at once. Flipping just the
first center in that disturbed command 0 changed the reply from
`0x3c` to `0xa5`. Eight long-period examples also used a second
payload pair.

The campaign includes 504 parked cuts followed by a completed retry
in each class. MISO released within six public clocks. All 16
selected stalls reached the error indication on the 21st observed
clock. Controls also cover a false start, rejected preselection,
missing selection, a bad stop with stale RX and a held break lasting
65,750 clocks. See [the public workloads](../../experiments/center_layout/run.py)
and [G48 controls](../../experiments/byte_reply/workloads.py).

The universal result is the program count. The decoder checks the
generated schedules. The two RTL simulations exercise finite vectors
on the full-size image with ideal digital inputs. E0123 includes no
new physical measurement or gate simulation.
