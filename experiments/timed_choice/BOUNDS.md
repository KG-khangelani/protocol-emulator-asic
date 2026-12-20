# Why every binary function of nine sampled bits fits

Fix the order of the samples. After d bits with numerical value v
(low bits first), the remaining decision is the function

```text
R(d,v)[y] = table[v + y·2^d].
```

Group equal residual functions at the same depth. Emit one timed
two-way choice per remaining distinct function, including a row with
equal successors for an ignored input. Each successor points to a
residual on one fewer variable. At the last layer it points to the
stop check for outcome zero or one. In this grammar every layer owns
its own addresses, with no skipping or loops. Two different residuals
at one layer cannot share the same decision row because they require
different results for some common suffix and have no other state to
distinguish them. One row per residual is therefore exact for this
grammar.

At width b the layer has at most `2^d` prefixes and at most
`2^(2^(b−d))` residual truth tables. Use the smaller number. The three
start words listen, delay and verify the midpoint. Then every timed
word issued one tick after a center lasts exactly P clocks, leaving
the next word ready to issue on the clock after the next center.
The last two stop checks share one five-word framing error path.
Two 40-word SPI programs include their own post-stop CS guards and
preserve the choice through parked interruptions. That gives a fixed
overhead of `3 + 2 + 5 + 80 = 90`.

| Input bits | Maximum number of rows per layer | Decisions | Total |
|---|---|---:|---:|
| 8 | 1, 2, 4, 8, 16, 32, 16, 4 | 83 | **173** |
| 9 | 1, 2, 4, 8, 16, 32, 64, 16, 4 | 147 | **237** |
| 10 | 1, 2, 4, 8, 16, 32, 64, 128, 16, 4 | 275 | **365** |

One table reaches every layer bound simultaneously. For eight bits,
use the [aligned compiler's pressure fixture](../byte_reply/BOUNDS.md).
For nine or ten bits consider each prefix i leaving three inputs.
Its two children are four-bit truth tables with indices
`a = i mod 16` and `b = (a + 1 + floor(i/16)) mod 16`.
All ordered pairs are distinct and every one of the 16 child functions
occurs. Distinctness propagates to shorter prefixes by taking the same
extension from each. All four one-bit functions occur among those
16 functions. The [independent checker](paths.py) builds the projections
as integers and verifies each layer of each witness without inspecting
assembler labels.

Thus nine is the largest universally supported bit count in this
specific layout. The tenth-bit example exceeds 255 even before the
services. Many specific larger tables have small graphs. This bound
leaves other row schedules, hardware state, overlapping handlers,
computations in the peer and other encodings open.

The same counting argument applies to a fixed sequence of pins and
intervals. Replace the start, stop, failure and service routines with
two three-word reporting arms. A nine-sample periodic binary function
then costs at most **153 words**. The [two-window demonstration](firmware.py)
uses 21 decision words and six reporting words. The branch clocks
range from 2 through 512. The second example requires no UART or
external clock input.
