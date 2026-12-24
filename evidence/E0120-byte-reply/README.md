# E0120. Any byte can choose a retriable reply in 250 words

20 December 2026 · [Contract](../../docs/specs/byte-reply.md) ·
[Bound and its assumptions](../../experiments/byte_reply/BOUNDS.md) ·
[Raw results](result.json) · [Replay](../../experiments/byte_reply/README.md) ·
[Decision](../../docs/decisions/0122-aligned-byte-reply.md)

The [compiler](../../experiments/byte_reply/firmware.py) emits a full
program for **any of the 2^256 binary functions of a command byte**.
The bit at index `v` selects TX0 when one and TX1 when zero.
A1 and A2 use identical instruction words, different interface IDs
and a different loader from production. All data cells are stable and
aligned to the receiver. CS stays high until the requester sees READY
and the stop cell ends. The program uses this level as an input.

## Storage and timing

| Program | Words | Successful and rejected stop paths decoded | Additional observation |
|---|---:|---:|---|
| Compact, 16 clocks per bit | 250 | 256 + 256 | Reaches the layout bound |
| Explicit, 16 clocks | 255 | 256 + 256 | PC 254 executes |
| Earlier seed 1729, 16 clocks | 241 | 256 + 256 | E0091 needed 308 words for its classifier alone |
| Compact, 434 clocks | 250 | 256 + 256 | Selection timeout accommodates the remaining stop cell |

Each entry includes two separately recoverable SPI paths, the initial
and mid-start checks, both stop outcomes, error handling and rearm.
A predicate can either consume an entire stable bit on timeout or
consume the first tick on match. In the latter case, an immediate
timed jump on held-high CS pays the remaining delay. Some jumps can
go straight to the stop check. With at most 159 variable words and
91 fixed, the worst table uses 250. The 255-word alternative keeps
additional landings. Both are checked by an [independent integer
projection](../../experiments/byte_reply/bounds.py) over 64 images
and 16,384 symbol paths, including both constant tables and the
period endpoints 8 and 18,724. The separate [path decoder](../../experiments/byte_reply/paths.py)
never reads a compiler label. It verifies the relocated G32 services,
the exact time of each stop observation, the selected first output
and the bad-stop path. The centered layout with distinct phase
addresses needs at least 265 words on the pressure fixture before
all overheads. This last bound is specific to its grammar.

## Execution

Icarus and Verilator each checked 880,129 public clocks on **each**
design. These checks use the full loader, the SRAM model, two input
registers and the real host selectors. The compact run issued 1,024
successive requests after one load with no disable or loader access.
All 256 commands and 512 combinations of reply choice and request
byte occurred. The additional 255-word and seed-1729 services each
ran all 256 commands. Eight selected commands ran at 434 clocks.

The cut test sent 252 partial requests after each of two decisions.
After every interruption MISO was off by the sixth raw clock of
deselection. Both eventual responses remained correct. Sixteen stalled
half-cycles raised ERROR on clock 21. A one-clock false start, a
65,750-clock break, preselection just after the stop sample, a low
stop and absent selection were checked separately. After a bad stop
the previous RX byte `0x69` still read as valid. Use DONE as the event
for a fresh result. Gate checks are a separate part of G47.

## One-tick disturbances

For each command and each of 128 raw data times at 16 clocks per bit,
the [independent Verilator bench](../../experiments/byte_reply/sweep.sv)
flipped only that one clock. A warm restart kept the same program
and payloads. The requester waited for the later of the stop end and
the offer, then measured the response on SCK rising edges. It checked
the response directions, completion strobe and RX data.

| Flipped tick | On time and same | On time and changed | Late and same | Late and changed |
|---|---:|---:|---:|---:|
| Outside the eight centers | 16,493 | **532** | 6,526 | 7,169 |
| At one of the centers | 1,135 | 0 | 422 | 491 |

The largest READY delay was 16 clocks. Index `0x20` with no disturbance
gave READY at raw tick 156 and reply `0x3c`. Changing tick 16 gave
`0xa5` at 156. Changing tick 17 gave `0xa5` at 172. All eight midpoint
values were identical in these three cases. Both RTL simulators ran
the three public examples. The entire sweep used Verilator on A1 and
A2. Both agreed with the raw instruction predictor on all 32,768
records. The shared [raw observations](flips.bin.gz) contain five
bytes per record. Their decoded SHA-256 is
`1d6e046812b6d90ce2bcec0f099dd7e88a05a0f72001195f5bb5b28eb553b657`.
These counts characterize one program and a defined finite family of
disturbances. No real-world error rate is inferred.

## Formal scope

[The solver runner](../../experiments/byte_reply/proof.py) checks the
real engine and RX data path with correct ROM fetch and synchronized
pins at 16 clocks per bit. The peer gives arbitrary consecutive command
bytes, arbitrary fixed TX bytes, a fresh request byte per attempt,
independent 15/16 half periods, the G32 MOSI instant and parked cuts
with eight clocks before retry. It uses six idle clocks after the
stop. Comparator masks are auxiliary assertions on the dispatch PC
and time, checked during both the base case and induction.

* Induction at depth 12 passed for the compact image on A1 and A2
  and the explicit and seed-1729 images on A2. A separate A2 compact
  induction at depth 25 releases MISO under arbitrary pin histories
  after four synchronized deselected or twenty stationary selected
  samples.
* Directed witnesses reached two cuts, fresh DONE and a subsequent
  opposite response at steps 428, 695 and 1,135. The two near-limit
  drive witnesses occurred at steps 184 and 207.
* Changing only the true arm's DRIVE to choose TX1 caused the
  expected assertion failure at step 177.

Unbounded service correctness here concerns those fixed programs and
a legal peer. The general space result comes from the constructive
count. UART drift, earlier CS violations, analog effects, deployment
and a universal instruction-set lower bound remain outside the result.
