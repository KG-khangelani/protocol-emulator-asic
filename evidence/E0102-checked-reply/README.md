# E0102. Two alternating pin checks change which malformed inputs get a reply

20 December 2026 · [G30 contract](../../docs/specs/checked-reply.md) · [Reproduce](../../experiments/checked_reply/README.md) · [Measurements](result.json) · [Earlier stimulus check](crosscheck.json)

**G30 suppressed both false replies specified before the run and saved
three words per program.** Clean requests kept the same first drive,
633-clock NAK and release. The two rejections had different consequences.
When both wires stayed high during the guard, the engine answered the
next clean request. After two isolated low pulses it halted and missed
the retry.

## What changed on the same engine

The [G20 firmware](../../experiments/token_reply/README.md) recognizes one
fixed digital IN token on two shared pins. Bit 0 represents K and bit 1
represents J. Both low means SE0 and both high means SE1. The peer
owns the request, then releases the pair to J. The clean fixture uses a
two-stage synchronizer, an ideal 50 MHz clock and 260 idle ticks between
transactions. All twenty production inputs matched the qualified profile.

G20 sampled each wire twice during the two SE0 cells. During the
114-clock J guard it checked bit 0 once and bit 1 on the remaining
113 clocks. The [new program](../../experiments/checked_reply/firmware.py)
loops over the two pins 18 times for SE0 and 57 times for J. It tests
one wire per tick. The loops replace eight words with seven. Falling
through to the idle search after release removes two more words.

| IN cells | Example address / endpoint | Encodings | Words G20 → G30 | G30 load clocks | SE0 checks | J checks |
|---:|---:|---:|---:|---:|---:|---:|
| 35 | 0 / 0 | 1,858 | 122 → 119 | 992 | 583–618 | 649–762 |
| 36 | 127 / 15 | 185 | 125 → 122 | 1,018 | 616–651 | 683–796 |
| 37 | 63 / 10 | 5 | 128 → 125 | 1,042 | 649–684 | 716–829 |

The three program shapes correspond to zero, one or two stuffed bits.
The last two columns count ticks from reacquisition at cell 15, inclusive.
Successive tests of the same wire are two ticks apart within a window.
Across windows they are **32, 33 and 33 ticks apart**, respectively.
The 2,048 combinations exercise the encoding space. Switching addresses
or endpoints requires a new image.

## What establishes the clean result

- The [binary checker](../../experiments/checked_reply/certificate.py)
  checked every revised image against its [E0094](../E0094-token-reply/README.md)
  counterpart and one of the three templates. It checked the prefix,
  branch relocations, loop counts, delays, reply and release. The first
  SE0 pair distinguishes unequal stuffed lengths. Different equal-length
  fields differ in a sampled symbol. This finite argument gives 2,048
  matches among 134,217,728 possible image and field pairs.
- The timing argument allows clean ideal cell periods of 98/3–34 clocks
  with arbitrary fractional phase before quantization. The first and
  last SE0 pairs stay inside the two SE0 cells with at least one tick
  to spare. The first J pair has **zero extra whole ticks** on the
  37-cell program. The peer must keep the released pair at J. First
  drive remains 119–147 clocks after the SE0-to-J edge. Reply transitions
  and release stay within one tick of ideal timing.
- Three depth-four induction proofs related the production engine
  to a [pin observer](../../experiments/checked_reply/monitor.sv) for
  arbitrary synchronized input histories. Each ROM fixes an arbitrary
  16-, 17- or 18-symbol body for a run. The premature-drive mutation
  failed at step 19 as required. Directed cover reached all four goals
  at steps 19, 22, 1,867 and 1,967.

| Executed check | Scope | Clocks per backend |
|---|---|---:|
| Selected packet simulation | 163 transactions, 22 replies and two expected halt controls from the original failed firmware | 264,058 |
| Paired public-pin replay | 17 inputs on each of G20 and G30, 34 loads and eight additional clean retries without reloading | 129,532 |
| Large Verilator RTL sweep | 2,049 loads, 237,568 transactions and 38,915 replies | 370,188,486 |

Icarus RTL, Verilator RTL, [submitted functional gates](../E0047-g4-submission-candidate/README.md)
and [E0092 eleven-buffer gates](../E0092-routed-controls/README.md) all
passed the first two rows. The paired replay checked recorded status,
output values and enables at every public edge. Only Verilator ran the
large sweep. Each image saw one unrelated request and 19 addressed
timings. One final installation for address 63, endpoint 10 saw every
16-bit field at three nominal phases, 196,608 packets without host
service. Shorter public loads account for all 52,892 clocks saved over
G20. The time on the wire stayed the same.

## Paired public-pin results outside the clean contract

These trials used address 63, endpoint 10, period 100/3 clocks and
phase zero. Count the first K as tick 0. The normal SE0 spans 1,133–1,199.
Final J begins at 1,200. The token ends just before 1,233, first drive is
at 1,333 and release at 1,966. A reply below means all 633 driven clocks.

| Perturbation | G20 | G30 |
|---|---|---|
| Substitute J throughout SE0 except for SE0 at 1,150 and 1,184 | Replies, then replies again | Halts at 1,188, misses clean retry |
| Use K for those two pulses, removing SE0 entirely | Replies, then replies again | Halts at 1,188, misses clean retry |
| Keep only the second K pulse | Halts at 1,188 | Halts at 1,188 |
| Hold SE1 for the 100 ticks after the token | Replies, then replies again | Silent, then answers clean retry |
| Hold SE1 between the loops at 1,185–1,215 | Replies | Replies |
| One tick of SE0 five ticks before drive | Silent | Replies |
| One tick of SE1 five ticks before drive | Replies | Silent |
| K four ticks before drive | Silent | Silent |
| K three ticks or one tick before drive | Replies | Replies |
| Force SE1 readback while transmitting | Replies | Replies |

An aligned checkerboard defeats both new loops. During ticks 1,133–1,199
use J on odd ticks and K on even ticks. During 1,200–1,332 use SE0 on
even ticks and SE1 on odd ticks. The first interval never has SE0 and
the second never has J. Each tested bit still agrees with the expected
symbol. G30 answered that request and its clean retry. G20 halted at
1,224 and missed the retry. Shifting either pattern by one tick in
its separate trial caused both programs to halt.

## Python-only sensitivity checks

The [pin model sweep](../../experiments/checked_reply/limits.py) inverted
one wire at a time at every onset from 1,133 through 1,332. Each row has
400 starts per program. An escape means the disturbed input still drew a
full NAK. The two right columns compare outcomes at the same wire and tick.

| Duration | G20 escapes | G30 escapes | Newly suppressed | Newly missed |
|---|---:|---:|---:|---:|
| One tick | 282 | 250 | 88 | 56 |
| Two ticks | 276 | 100 | 176 | 0 |
| From onset through tick 1,332 | 119 | 7 | 112 | 0 |

The last two-tick trial includes the first drive edge. None of these
2,400 trials halted. All 56 new misses were single-tick changes on bit 1
at even ticks 1,218–1,328, when G30 now looks at bit 0. Persistent
inversions escaped at 1,329–1,332 on bit 0 and 1,330–1,332 on bit 1.
`limits.sweep` records exact onset ranges as first, last inclusive and
stride. These counts describe a chosen grid of faults, with no assumed
probability distribution.

A separate [Python regression](../../test/test_guard_limits.py) forced
K readback around release. At tick 1,965 it halted G20 at 1,968 while
G30 recovered. At tick 1,966 it halted G30 at 1,970 while G20 recovered.
A pulse at 1,967 halted both at 1,971. These probes are outside the
paired gate trace.

## Independent check of the starting evidence

The [E0093 OUT monitor](../E0093-token-stream/README.md) divides line
recovery, online CRC and length checking among three loaded programs.
G20 and G30 each use one program with a fixed IN field and CRC.
The [reader](../../experiments/token_crosscheck.py) decoded the packed
OUT and G20 IN stimuli without importing their encoders. It recovered
all 65,536 OUT fields and checked the CRC residue. Of 2,048 valid fields,
256 required stuffing across the PID boundary and 16 just before SE0.
It checked every G20 load and readback, recovered each matcher from the
2,049 installations and reconstructed the expected
237,568 transactions, 38,915 replies and 370,241,378 clocks. The
[separate receipt](crosscheck.json) also records 16 model probes and
retries on the earlier program. This checks the earlier inputs and
expected counts independently of the HDL replay.

The fixed recognizer has no electrical transceiver, collision protection
or live data service. These tests establish digital behavior under the
stated assumptions. USB compliance and timing on silicon remain untested.
Do not connect this fixture to a bus.
