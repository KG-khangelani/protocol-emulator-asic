# D113. Trade engine count against observable count pins

20 December 2026 · [G39](../specs/four-capture.md) · [Measurements](../../evidence/E0111-four-capture/README.md) · [Reader](../../tools/time_capture.py)

For one isolated pulse over 50,000,000 sampled ticks plus absence,
use the following choices at a common read after edge 50,000,008.

| Priority | Engines | Count pins | Reason |
|---|---:|---:|---|
| Fewest copies | 3 | 8 | [Shared clear](0112-minimize-feedback.md) with one cyclic and one finite counter |
| Two available count pins | 4 | 2 | Three phase programs and one cyclic counter |
| No output feedback | 5 | 0 | Five direct phase programs |

Charge every fixed binary count output, whether fed back or used only
at readout. Each engine also requires two event inputs. The corresponding
device pin sums for events and counts are 14, 10 and 10. These costs
exclude ordinary control and status interfaces.

The [four-copy construction](../../experiments/four_capture/README.md)
uses 492 words and exploits the 1,132-clock difference between two
periods. Its smallest separation exceeds the longest medium interval
by two ticks. Shortening the first medium wait by one tick reduces
the period by four ticks and produces a real collision in RTL.

The lower bound uses only the four specified instruction forms, one
fixed start and a single terminal reading per engine. A healthy active
status contributes one symbol. Additional memory, live PC or direction
as data, timed reads, inter-engine communication and other instructions
change the question. The result gives no physical multi-chip guarantee.
Require aligned samples on all copies. A one-tick skew can turn 17
into 25,377,237 without any local fault.
