# E0118. A larger program store in the same SRAM

20 December 2026 · [Contract](../../docs/specs/dense-store.md) ·
[D120](../../docs/decisions/0120-ordered-initialization.md) ·
[Digital results](result.json) · [Formal results](formal.json) ·
[Run it](../../experiments/dense_store/README.md)

**Both experimental designs execute 255 words using the same 256×32
memory as the 128-word production design.** The eight-bit length
field covers 1…255 while retaining zero as invalid.
Reserve address 255 so the fall from
the last usable word faults. New interface IDs prevent a host that
checks identity from silently selecting an incompatible bank.

| Property | Production 0x22 | Experiment A1 | Experiment A2 |
|---|---|---|---|
| Logical 32-bit words | 128 | 255 | 255 |
| Addressable program bytes | 512 | 1,020 | 1,020 |
| Instruction families | 9 | Same 9 | 7, omit step and burst |
| First write per word after reset | Arbitrary order | Append in order | Append in order |
| Patches after initialization | Any lane | Any lane | Any lane |
| Invalid bank or length | Original 0x22 behavior | Sticky error until reset | Sticky error until reset |
| Public edges per RTL simulator | Reference | 205,221 | 187,785 |

## The storage invariant

At any time the logical words present are exactly the half-open
interval from zero to count. A first write fills a whole word,
inserting the new byte and zeroing other lanes. A patch changes a
single lane. Neither a short commit nor a bank selection discards
initialized bytes. A hole, a write to 255, bank above 31, zero
length or length above count invalidates readiness and latches an
error. A disabled write does nothing. Reset invalidates the whole
range even though the SRAM retains physical data.

The [hardware](../../experiments/dense_store/store.v) replaces
128 resettable validity bits with an eight-bit count and one error
flag. The bank grows by one bit. It keeps the word-zero shadow and
registered fetch tag. Under the [formal observer](../../experiments/dense_formal/README.md)
a symbolic address covers the entire 256-word vendor model. The
isolated induction checks initialized values and absent reads.
The two public top inductions check metadata, disabled operations,
actual prefetch and guard faulting. Both reached a 359-sample
history spanning a reset, high bank and the terminal fault. The
separate [solver receipt](formal.json) includes four intentional
counterexamples. No fairness or eventually-valid program is assumed.

## Programs that reach the upper half

1. A full 255-word walk writes 254 different values and halts at
   address 254. The bench reads another word just before entering
   at zero, pauses across both sides of the high-bit boundary
   and checks the terminal state. Separate jumps cross that boundary
   in both directions, including a loop over 127 and 128.
2. A 253-word transmitter on A1 sends **twelve** 0x55 training
   frames followed by two live bytes. A2 sends ten training frames
   and both live bytes in 243 words. Neither uses WAIT or LOOP.
   Both use a tied-low input as a timer, 434 clocks per cell,
   one idle cell and no spare driven output. The A1 burst and A2
   unrolled DRIVE/SAMPLE images halt on edges 61,195 and 52,515.
   In each case the public test used A5/3C and then 00/FF with
   only payload writes and two flush clocks between runs.
3. [Time-based induction](../../experiments/dense_store/proof.py)
   checks both long images on the actual engines with correct
   fetch and arbitrary fixed payloads. [E0117's count](../E0117-uart-training/README.md#charging-distinct-addresses)
   still applies because the 402-step window exceeds 255 and the
   guard prevents wraparound. Neither instruction is needed on A1
   through N = 12. Omitting either at N = 13 would require at least
   273 distinct addresses. With the same omission, five was the
   last feasible N at 128 words. No optimality claim for A2's ten.
4. The six-frame split image reproduces E0117's original 35,350
   loaded and active edges on both cores. The comparison translates
   the interface ID and ignores UIO data during host writes. All
   other selected observations agree. This checks one real older
   workload. The new loader intentionally rejects sparse uploads.

A compact reset-and-load plan needs 1,912 instead of 2,102 clocks
for the 253-word image and 1,836 instead of 2,020 for the 243-word
image. It skips initially zero lanes but verifies all bytes. The
same omission would silently break a later patch. The host must
stop on a mismatched ID, error, count, readback, commit or ownership
observation. Data left above a shorter committed length remains
available. A later longer commit can expose it.

## Public tests and failed alternatives

The [logical model](../../experiments/dense_store/model.py)
reads a flat byte array directly, using the existing independent
behavioral engine. It has no fetch tag, SRAM mask or shadow. The
[bench](../../experiments/dense_store/public.sv) uses only public
pins, scanning combinational selectors between edges. Icarus and
Verilator each agreed on all **393,006** clocks across the two
cores. Every usable byte was exercised as the first write to its
word. Four passes included 4,080 reverse patches, reset and
disabled reads, 735 rejected uploads or controls per implementation,
and every guard lane. Raw programs distinguished a direct jump to
255, out-of-range fetch below 255, timed fall-through, skip and
loop boundary errors, a legal jump from 254 to 1 and the two
removed encodings in the upper bank.

[Four changes to the actual store](../../experiments/dense_store/controls.py)
were checked independently on A1 in **both** simulators. Each test
requires an exact first disagreement, including the other seven bytes
of observation.

| Deliberate change | Zero-based edge | Required | Seen |
|---|---:|---|---|
| First write updates only one lane | 7 | Zero | Stale 0x33 |
| Drop top loader address bit | 146 | Count 129 | Count 128 |
| Respond to a commit after error | 3 | Ready clear | Ready set |
| Remove first-word bypass | 51 | Value 1 | Value 4 from preceding program read |

These are digital observations and proofs under the vendor model.
The 1 ns selector probes are simulator observations. They imply
no pad timing tolerance. The physical comparison is separate. All
twenty production inputs and the public 0x22 toolchain remain intact.
