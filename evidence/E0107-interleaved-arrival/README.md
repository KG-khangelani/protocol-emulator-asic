# E0107. Two sampled clocks suffice to record an arrival

20 December 2026 · [G35 contract](../../docs/specs/interleaved.md) ·
[Measured record](result.json) · [Reproduce](../../experiments/interleaved/README.md#reproduce-the-checks)

**Testing STOP between counter operations reduces the longest blind
interval to one tick.** A pulse covering two consecutive samples
therefore reaches at least one test. The single-engine program records
an interval. Three synchronized copies recover the exact onset. Both
cover ticks 0–49,999,999, with tick 0 immediately after START.

| Configuration | Words | Load edges | Count pins | High samples required | Result |
|---|---:|---:|---:|---:|---|
| [G33](../E0105-arrival-windows/README.md), one engine | 128 | 1,066 | 6 | 9 | 3,392 intervals |
| G35, one engine | 128 | 1,066 | 6 | 2 | 2,943 intervals |
| [G34](../E0106-exact-arrival/README.md), three engines | 294 | 2,458 | 10 | 8 | Exact tick |
| G35, three engines | 326 | 2,722 | 10 | 2 | Exact tick |

Costs sum the separate stores and loads. Each copy also needs START,
STOP, a common clock and a full PC read after HALT. UIO2 and higher
carry the count, with each driven level returned to its own input.

## One engine

The [program](../../experiments/interleaved/firmware.py) tests STOP
between successive count-bit checks, before a masked SET and immediately
after it. During the scan, a high STOP branches to one HALT with the
old count. The test following SET can halt with the new count.
The first layout needed a 37-word forward skip where only 31 fit.
Moving the scan to the end reduced that skip to 25.

Each block observes 24 windows of 17,756 samples and 20 of 17,755.
The 63 increments take 374 ticks including their STOP tests. The final
all-ones scan covers ten more onset positions.

`64 × 781,244 + 374 + 10 = 50,000,000`

The [binary checker](../../experiments/interleaved/certificate.py)
keeps actual observation times separate from intervals of onsets
producing the same result. There are 2,816 ordinary intervals, 64
old-count intervals and 63 after SET. The widest admits 17,756 ticks,
up from 14,741 in G33. Of 50 million input ticks, 188 have no STOP
test. A missing pulse eventually yields overflow at PC 127, count 63.

## Three engines

The [decoder](../../experiments/interleaved/decode.py) combines one
63-tick phase with two five-bit counters. The medium code repeats
every 56,508 ticks and each interval is at most 55 ticks wide.
The finite slow program spans 57,799,864 ticks with maximum interval
width 56,445. A slow interval can meet at most one repetition of a
given medium interval because `56,445 + 55 − 1 < 56,508`. Their overlap
has at most 55 ticks, so at most one has the recorded phase modulo 63.
The [independent interval walk](../../experiments/arrival/exact.py)
checked 963,617 overlaps and 3,969 phase offsets over the stated horizon.

## Observations and controls

- The pin model tested both durations at all 3,200 onsets of a shortened
  128-word program. Among 6,400 cases, 188 one-sample pulses overflowed
  and every two-sample pulse returned a containing interval. The binary
  checks rejected 18,624 rehashed single-bit mutations across five images.
- The shared [local rules](../../experiments/arrival/rules.sv) passed
  depth-5 induction. Five covers reached 3, 4, 4, 4 and 5. Reversing
  deadline priority failed at step 4. These checks concern enabled
  instruction transitions and synchronized digital feedback.
- The [public trials](../../experiments/interleaved/run.py) ran the
  single engine alongside the three-copy bank. Twelve short cases
  matched over 138,075 clocks, or 552,300 engine edges, on each of
  Icarus RTL, Verilator RTL and the submitted functional gates.
  A one-sample pulse at 1,760 left the medium engine waiting. With
  two samples it decoded correctly. Delaying only the phase copy by
  one tick silently changed a true onset of 17 to 18.
- Four long Verilator RTL cases used 53,373,140 clocks across four
  copies. Onsets 781,244 and 781,246 gave PC 25 with count 0 and PC 4
  with count 1 respectively. Both exact readings were correct. At the
  final tick the single result covered 49,999,990–49,999,999 and the
  bank returned 49,999,999.

The guarantee assumes identical samples across continuously enabled
copies and digital feedback from the previous registered output.
Each measurement requires a restart. Actual pulse widths at the pads,
multi-device alignment and a physical time reference remain unverified.
