# D126. Test a table of timed transitions as a separate machine

20 December 2026 · [G52](../specs/timed-rows.md) · [E0124](../../evidence/E0124-timed-rows/README.md)

Keep **B1** as a competing research implementation. Give every row
explicit successors and hold its address while it waits. Read both
successors directly from SRAM. Replace stored loop and serializer
state with one shared byte, and make bit positions a program decision.
The actual top must preserve the fetch and every engine bit on a
disabled edge while the synchronizer continues to sample.

The first candidate could set one pin low or several pins high.
It could not set two released pins low together in one clock.
Reject that design. A PORT row can spend its second destination on a
direction mask because its successor is unconditional. Count all
43 extra generic cells for that change.

The corrected design keeps 50 engine bits and eliminates implicit
fallthrough. This has two costs. Every assignment needs a successor
field, and using the same scratch byte for counted loops and capture
can force unrolling or a different schedule. Programs for A3, A2, A1
and 0x22 need recompilation or redesign. A smaller isolated synthesis
result alone cannot decide which design to keep. Require timed
workloads, arbitrary inputs at their deadlines, route quality and a
gate replay before considering B1 as a successor. The production
inputs and the submission stay fixed.
