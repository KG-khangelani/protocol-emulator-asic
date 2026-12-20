# E0101. An eight-iteration loop leaves up to 94 words free

20 December 2026 · [G29 contract](../../docs/specs/spi-profiles.md) ·
[Measured record](result.json) · [Reproduce](../../experiments/spi_profiles/README.md)

**A 34-word target tolerates 27 arbitrary MOSI ticks per bit.**
One additional word raises that limit to 28 while retaining the
20-sample stationary release bound. Both images use seven v1 operation
classes. Removing immediate WAIT costs six words in each loop.

## Measured choices

One fixed program exchanges any request and TX0 reply, MSB first.
The requester selects after five enabled idle clocks. Each low and
high half independently lasts 15 or 16 clocks. K is the first reliable
raw MOSI tick in every bit, counting from zero at the start of its low
half. MOSI remains correct through the high half. A high-age sample
at h therefore guarantees K = 15 + h. The 16-tick low half gives one
extra tick on that bit.

The [generator](../../experiments/spi_profiles/loop.py) repeats one
bit exchange eight times. The `_set` images use pairs of masked SETs
for padding. Each `_wait` image replaces six such pairs with six
`WAIT cycles=1` instructions. Each takes two ticks including issue.
All eight retain WAIT_PIN to watch CS and SCK.
`loop17_wait` rebuilds the original [E0091](../E0091-resident-io/README.md)
SPI image exactly.

| Image | Maximum K | Sample age | Classes | Words | Public load edges | Stationary release |
|---|---:|---|---:|---:|---:|---:|
| `loop2_set` | 2 | Low 2 | 5 | 40 | 340 | 20 |
| `loop2_wait` | 2 | Low 2 | 6 | 34 | 292 | 20 |
| `loop17_set` | 17 | High 2 | 6 | 40 | 340 | 20 |
| `loop17_wait` | 17 | High 2 | 7 | 34 | 292 | 20 |
| `loop27_set` | 27 | High 12 | 6 | 40 | 340 | 20 |
| `loop27_wait` | 27 | High 12 | 7 | 34 | 292 | 20 |
| `loop28_set` | 28 | High 13 | 6 | 41 | 350 | 20 |
| `loop28_wait` | 28 | High 13 | 7 | 35 | 300 | 20 |
| `step` | 2 | Low 2 | 4 | 114 | 952 | 20 |
| `split` | 17 | High 2 | 5 | 122 | 1,018 | 20 |
| `guarded` | 28 | High 13 | 5 | 123 | 1,026 | 20 |
| `last` | 29 | High 14 | 5 | 115 | 960 | 33 |

The last four entries reuse [E0100](../E0100-spi-aperture/README.md).
For example, at K = 28 and a deadline of 20, trading two additional
classes for `loop28_wait` saves 88 words and 726 public load edges
against `guarded`. The [configuration check](../../experiments/spi_profiles/select.py)
used replies `00`, `01`, `69`, `A5` and `FF` on all twelve images.
Each preserved the instruction bytes and produced the expected load plan.

## Selection census

The [catalogue](../../experiments/spi_profiles/catalog.py) evaluated
512 allowed subsets × 31 K values from 0 through 30 × two stationary
deadlines (20 and 33) × two objectives (fewest classes or fewest words).
All **63,488 queries** had the full 128-word budget. It selected an
image 2,176 times. The first applicable rejection was indistinguishable
requests in 2,048 queries, K = 29 with the 20-sample deadline in 1,024,
and insufficient classes in 58,240. Every eligible query in this grid
had a fit. Both objectives chose from the measured catalogue.

A tighter budget or another deadline can return `no_tested_fit`.
For example, this record has no K = 29 image at 22 stationary samples.
[E0103](../E0103-spi-deadline/README.md) later established that 22 is
attainable and 21 impossible. The [combined tool](../../tools/spi_target.py)
includes that 128-word image. The original twelve-image selection and
counts remain reproducible. Global word minimality remains open.

## Induction and coverage

For each loop the [harness](../../experiments/spi_profiles/proof.py)
uses the production engine with correct ROM fetch, one reset, continuous
enable, synchronized inputs and no host or pad feedback. The stream
allows every reply, fresh requests, independent widths and repeated
interruptions with four parked and four idle ticks before retry.
Only the chosen MOSI samples are constrained. The monitor checks exact
drive, release, receive write, DONE and HALT. Require both DONE and HALT
before trusting RX because a late interruption can leave a valid byte.
The decoded PC, wait and loop relations used for induction are assertions.

A separate [arbitrary-input observer](../../experiments/resident_io/properties.sv)
checks pin ownership, no fault, release by four high CS samples or 20
stationary selected SCK samples, and HALT by 93 stationary samples.
Add two synchronizer clocks for public bounds. Bitwuzla induction used
depths 10 and 25 respectively. Bounded BTORMC covers reached abort
recovery, a cut at the trailer and completion after interruption at
steps 21, 249 and 281 for each loop. Safety covers reached 7 and 22.

## Public tests and falsifiers

Each loop passed [331 matched probes](../../experiments/spi_profiles/run.py).
Only fixed widths 15 and 16 delivered among 62 widths. The other 60
and the uneven case stalled. All 252 interrupted requests and retries
and 16 selected stalls passed. Worst abort release took six public
clocks. Worst stall HALT took 23 for both K = 28 loops and 22 for the rest.

Each loop also saw eight width patterns with the first K and K+1 MOSI
ticks inverted. All K probes received the correct byte. At K+1 the
low-age loops each received 64 wrong bits across eight bytes. Each
high-age loop received 35 wrong bits, exactly those following 15-tick
low halves. A missing second CS guard in `loop17_wait` delayed release
to eight clocks after a legal cut at tick 5.

Icarus RTL, Verilator RTL and the submitted functional gates each
matched **1,257,951 vector edges**, including 317 on the missing-guard
control. These replays exercise the public loader, SRAM and two input
stages. Gate delays, electrical compatibility and silicon timing are
outside this digital result.
