# The exact price of the centered layout

The [G51 grammar](../../docs/specs/center-layout.md) uses one
zero-timeout test per sensitive residual and a static timed branch on
each outgoing path. **Every binary function of eight bits has a
layout with at most 190 decision words. Some need all 190.** Adding
the two fixed retry handlers and the framing code gives 281. A2 can
store 255. This is a program-size theorem for that grammar.

## One layer

Let d count the data bits already read. For a low-bit prefix p the
remaining function is `R(d,p)[h] = table[p + 2^d h]`. Its two children
are the residuals after reading a zero or a one. Equal children let a
program bypass this bit. Otherwise the current center must distinguish
the two. Group identical residuals at the same depth.

Construct an undirected multigraph. Each distinct sensitive residual
gives one edge between its two child functions. Retain both edges
when the two possible orders occur. No vertex is isolated. For each
connected component with v vertices and e edges the exact price is

```text
e tests + max(e,v) first delays.
```

For the lower bound, pick one test for each sensitive residual.
They require different PCs since some common remaining input must
lead to opposite choices. Use unequal payloads to observe them.
Each match advances from PC q to q+1, so all e first delay PCs on
the matched branches differ. Every child on either branch needs a
first delay as well. Distinct children cannot share that PC because
they begin in fresh RUN with identical time left and no other state
that can distinguish them. This forces at least v delay PCs. These
two counts can overlap. Different components have disjoint children.
Duplicating a test cannot remove the chosen representatives or their
successors.

For the upper bound, direct each edge towards its matched child.
Choose the test polarity accordingly. A mismatch jumps directly to
any first delay serving the opposite child. For a tree, orient edges
away from one root, giving every vertex other than the root a private
landing. Supply the root with one extra delay. For a component with
a cycle, orient the cycle around itself, then grow outwards to every
other vertex. Two parallel edges count as a cycle. Orient any remaining
edges either way. All vertices then have a landing. Consequently the
number of delays in the layer is its number of tests plus its number
of tree components.

The [compiler](firmware.py) realizes the same optimum with a maximum
matching between edges and their endpoints. The
[checker](certificate.py) recomputes the cost from direct projections
of the 256 command indices and connected components.

## Timing and storage

Index the start midpoint as −1, the data centers as 0…7 and the stop
midpoint as 8. From a probe at center d, a delay to the next relevant
center k issues on the following clock. It uses WAIT_PIN for low CS
with timeout `(k−d)P−2`. High CS causes a miss after `(k−d)P−1`
clocks, so the destination executes exactly at k. This also bypasses
any insensitive bits. The largest field over even P in 8…512 is
`9×512−2 = 4,606` when the entire command is irrelevant.

Each layer and phase has separate words in this grammar. Even without
an explicit layer tag, a common fresh PC with no distinguishing state
could not serve at two different times before the stop. Pick an all-high
remaining serial suffix with CS high and SCK low. From that PC the time
to READY would be identical. The fixed stop and READY offsets require
two different times.

| Fixed part | Centered A2 | Aligned G48 A2 | Timed A3 |
|---|---:|---:|---:|
| Start detection, wait to midpoint, midpoint test | 3 | 3 | 3 |
| Delay before entering the data decisions | 1 | 1 | 0 |
| Stop probes | 2 | 2 | 2 |
| Two 40-word services including post-stop CS | 80 | 80 | 80 |
| Framing and break handling | 5 | 5 | 5 |
| Total | 91 | 91 | 90 |

After the start midpoint, centered A2 owes P−1 intervening clocks
before the first data center, or longer if the first bit is skipped.
Its fourth entry word pays for that interval. The aligned program
enters at a cell boundary and counts the final half-cell waits
separately from the fixed words. A3 pays the initial delay in the
first BRANCH_AT. Its fixed-depth layout charges one row for each
distinct residual at every data depth, including insensitive ones.

## All tables

Layer d has at most `2^d` sensitive prefixes, and at most
`2^(2^(7−d))` child functions. Only two vertices per edge can occur.
In one connected component there are at least v−1 edges and at most
v(v−1), because each ordered unequal pair occurs at most once.
The finite maximization in `certificate.maximum` spends these vertex
and edge budgets on every possible list of component sizes. It may
leave some resources unused. Allowing each layer to spend its budget
independently gives an upper bound.

| Depth | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | Sum |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Upper bound in words | 3 | 6 | 12 | 24 | 48 | 69 | 24 | 4 | 190 |
| Worst tests | 1 | 2 | 4 | 8 | 16 | 32 | 12 | 2 | 77 |
| Worst delays | 2 | 4 | 8 | 16 | 32 | 37 | 12 | 2 | 113 |
| Full-size A2 example tests | 1 | 2 | 4 | 8 | 16 | 24 | 12 | 2 | 69 |
| Full-size A2 example delays | 2 | 4 | 8 | 16 | 24 | 27 | 12 | 2 | 95 |

Depth five is decisive. With up to 32 edges and at most five tree
components the price is at most 69. Six or more trees use at least
12 of 16 vertices. With exactly six two-vertex trees, the remaining
four vertices allow at most 12 other ordered edges. Moving vertices
from that remainder into the trees contributes only one edge per
added vertex. Seven or eight trees permit even fewer edges. Thus
six or more trees cannot raise the maximum.

The witness `firmware.worst()` indexes a pair by the low five bits
and selects one endpoint by bit five. Endpoint j means bit
`x6 + 2 x7` of the four-bit integer j. Use the first 27 ordered
unequal pairs among 0…5 in lexicographic order, followed by
(6,7), (8,9), (10,11), (12,13) and (14,15). These give one connected
cyclic component and five trees. All 32 depth-five residuals are
distinct and sensitive. Consequently every earlier prefix is distinct
and sensitive and each of its two children is unique in its layer.
All 16 two-bit functions occur, producing all 12 ordered unequal pairs
at depth six and both at depth seven. This single table attains every
entry in the upper-bound row.

For the 255-word witness, `firmware.fits()` uses 24 distinct edges
at depth five, including three isolated edges. The preceding layer
uses those 24 children in eight two-edge paths. The table thus needs
164 decision words. With entry, stops, service and failure handling,
the last legal address is used by a real match delay.

## Scope

This proof counts centered fresh-PC decisions with disjoint services.
It leaves open layouts using a live loop to carry context, reuse of
decision words inside a service and different retry or framing code.
For example, a release-only SET could keep an undriven classifier
quiet and also release MISO on an interrupted transfer. Proving that
such sharing cannot help would require a separate argument about the
reachable states and timing of both paths. The current proof makes
no such claim.
