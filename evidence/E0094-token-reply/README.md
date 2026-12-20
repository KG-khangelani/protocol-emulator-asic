# E0094. Specialize an IN token to one address and reply on the same pins

20 December 2026 · [G20](../../docs/specs/token-reply.md) · [Reproduce](../../experiments/token_reply/README.md) · [Result](result.json)

**One production engine and two logical pins suffice for this bounded
transaction.** A program recognizes one digital USB low-speed IN token,
including fixed CRC and stuffed symbols. It waits through the turnaround,
transmits a complete NAK and releases both pins. Other clean IN tokens
receive no drive. It then rearms without a reload. This trades generality
for a smaller implementation than the [online field checker](../E0093-token-stream/README.md).

```mermaid
flowchart LR
    A["Wait for K"] --> B["Sample SYNC and IN PID"]
    B --> C["Reacquire cell 15"]
    C --> D["Compare field, stuffing and EOP"]
    D --> G["Check J bit through guard"]
    G --> T["Drive 19-cell NAK"]
    T --> R["Release"]
    R --> Q["Find sustained idle"]
    Q --> A
    B -->|Mismatch| Q
    C -->|Timeout| Q
    D -->|Mismatch| Q
    G -->|J drops| Q
    Q -->|Runt control| H["Halt released"]
```

## What fits

| Stuffed bits | Total input cells | Encoded address and endpoint pairs | Words | Public load clocks |
|---:|---:|---:|---:|---:|
| 0 | 35 | 1,858 | 122 | 1,018 |
| 1 | 36 | 185 | 125 | 1,042 |
| 2 | 37 | 5 | 128 | 1,066 |

The 2,048 pairs cover seven address bits and four endpoint bits. The
test includes encodings outside practical low-speed configurations.
A different address requires new firmware. No state for data buffers,
enumeration or address assignment is present.

The [checker](../../experiments/token_reply/certificate.py) expands the
two loops in each binary, checks the observation times, direction, branch
destinations, release and reply edges, and compares all specialized
words with one of three templates. Only the two line-value bits per
symbol vary in the body. A separate transmitter generates all 65,536
possible 16-bit fields after the same IN PID. The resulting sequences
are distinct. Their first SE0 distinguishes unequal lengths, and a
differing J/K cell distinguishes equal lengths. Each installed image
matches exactly one field, for 2,048 matches among 134,217,728 logical
pairs. This is a finite argument about clean sampled symbols. The HDL
runs below execute a smaller set of transactions.

## Timing argument

Cell edges use the floor of cumulative ideal time plus fractional
phase. For intervals from 98/3 to 34 clocks, a sample in cell `n` after
the last acquired edge must be at or after `ceil(34n)` and strictly before
`floor((n+1)98/3)`. The second acquisition spans clocks 485–515 and
covers the J-to-K transition at cell 15. Both pin observations in each
cell pass the inequalities. On the longest packet a sample lies on
the last admissible integer tick. There is zero extra whole-tick margin.

Allowing the two input stages, first drive is 119–147 ticks after
the peer's SE0-to-J edge, 2.38–2.94 µs at an ideal 50 MHz. This fits the
2–6.5 bit-time comparison in [USB 2.0 §7.1.18.1](https://eater.net/downloads/usb_20.pdf#page=196).
The 19-cell waveform occupies 633 clocks. All changes and release are
within one tick of their ideal times. The conservative timing check
applies only to the stated clean waveform, pending quiet time and
cooperative peer.

## Proof, replay and falsification

- Three four-step induction jobs related the actual engine running a
  symbolic ROM to a [clocked observer](../../experiments/token_reply/monitor.sv).
  Each fixes an arbitrary 16-, 17- or 18-symbol J/K body for the run.
  Synchronized input histories are unrestricted. The observer checks
  value, enables, stop and fault behavior, including malformed input
  paths. The invariants are proved assertions. The ROM correspondence
  and the physical timing interpretation are separate checks.
- A premature-drive mutation failed at step 19. A first unrestricted
  cover search ended with signal 9 after two hits. The retained cover run
  uses a nominal packet and a directed runt to reach all four objectives
  at steps 19, 22, 1,867 and 1,967. Only cover uses these witness inputs.
- The original firmware halted on an unrelated token and missed the
  next valid request. The fix starts the long quiet test only after J
  is found. The retained 163 trials include these two failing controls,
  all 111 single-cell substitutions of a 37-cell packet, PID, CRC and
  stuffing controls. Icarus RTL, Verilator RTL, the E0047 functional
  gates and the eleven-buffer E0092 gates each matched 264,182 clocks,
  22 replies and the two expected halts.
- The Verilator sweep covered **237,568 transactions and 370,241,378
  clocks**. Each image saw 19 addressed timing cases and one unrelated
  token. A separate installation for address 63, endpoint 10 then saw all
  65,536 fields at three nominal phases, 196,608 packets without host
  service. Exactly 38,915 replies occurred across both parts.
- The intended inter-transaction idle is 260 ticks. In the nominal
  phase-zero gap sweep from 201 through 260, that endpoint needed 247
  after a match and 214 after an unrelated zero field. These are fixture
  measurements. The guard suppressed an early drop. A glitch between
  samples, a drop one tick before drive, and conflicting readback each
  left all 633 driven ticks intact. Fixed periods of 32 and 35 clocks
  produced no response on the longest test.

This is a digital endpoint experiment with a one-hot line representation.
It does not establish safe bus attachment, USB compliance, a PHY, support
for arbitrary token traffic, a device implementation or fabricated behavior.
