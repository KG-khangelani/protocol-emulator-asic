# D95. Use control flow as working memory on the frozen chip

20 December 2026 · [G15–G17](../specs/resident-io.md) · [E0091](../../evidence/E0091-resident-io/README.md)

Use a branch back to an armed state for recurring events. Reserve HALT
for a stable terminal result or an error that requires service. A 17-word
detector handled 300 requests after one load. An early second request
can merge with the first or cause a quiet halt. Use the response-specific
drain time when quoting a repeat rate.

Preserve the old result about a timeout branch clearing shift state.
Restrict its consequences to paths that take the branch. A 34-word
SPI target waits for the next edge on the fall-through path and discards
partial state on failure. Its exchange proof ranges over both bytes and
all 16 choices of half-cycle length independently, under the specified
15–16 clock contract. It still needs a known select and data schedule.

Represent a serial decision by the residual function at each PC. The
[compiler](../../experiments/resident_io/serial.py) fits all 1,536
population-count predicates at widths eight and nine. That result
survives direct checks on the emitted words. It gives no storage for
retrieving the frame afterward. The path-cover bound applies only
before tail sharing.

These are three different firmware loads. Preserve the G7–G11 reports
as dated baselines. Before attributing a missing capability to silicon,
test an alternate instruction order, a different placement of state and
the consequence of the failure path.
