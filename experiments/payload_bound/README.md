# G57 · B1 payload exchange bound

Start with [the transport](../../docs/specs/payload-exchange.md),
[the proof and measured examples](../../evidence/E0130-payload-bound/README.md)
and [D132](../../docs/decisions/0132-count-both-live-bytes.md).
This experiment uses no extension of B1. It asks what a single
fixed program can do after both live bytes have arrived and MISO
must have been released.

## Check the receipt

From the repository root with Python 3.11 or later, run

```sh
python -B tools/production_sram.py
python -B -m experiments.payload_bound.run
python -B test/test_payload_bound.py -v
```

The [runner](run.py) checks source identities and the original B1
memory theorem. It re-creates every raw obligation and the complete
control trace with the Python model. It constructs the six proof
tasks and all expected records, and compares the bytes with
[result.json](../../evidence/E0130-payload-bound/result.json).
The successful verdict `NO_FIXED_B1_IMAGE` concerns the specified
two-way transport. The compact record identifies the checked solver
models. An offline comparison alone cannot re-establish induction.

## Reproduce the solver and simulator results

Use the repository's [locked workbench](../../tools/workbench)
(`protocol-emulator-asic-workbench:2026-07-29`) with no network
access, the repository mounted at `/workspace` and a writable
`build/payload_bound`. One fresh output path suffices. The run
uses two CPUs and a 3 GiB container limit. The behavioral SRAM
files are already in the repository.

```sh
python -Bu -m experiments.payload_bound.run --out build/payload_bound/repeat --compare
python -B -m experiments.payload_bound.run --check build/payload_bound/repeat
```

On a full outcome directory the second command also checks each
staged source, solver script, compiled SMT model, solver verdict
and negative-control VCD. It inspects the actual RTL used by the
simulators, the input file and the replay completion markers.
Runtime logs, complete model files and generated assembly stay
under `build/`. Failure of a tool or an unintended property does
not count as evidence for the exclusion.

## Why the checks are separate

- [witness.py](witness.py) constructs all required 16-clock
  profiles used in the count. Invalidating just this one legal
  subset excludes the wider contract. For every pair from
  `(0,0)` through `(255,255)` it hashes the 441 raw input bytes
  ending with the release tick. The second digest uses the
  retry's 256 required MISO values and the accepted UART frame's
  160 TX values per pair, one byte per tick. Decoding verifies
  uniqueness without a collision assumption about either hash.
- [proof.py](proof.py) stages the five generated B1 files.
  It exposes existing signals, appends [assertions](cut.svh),
  and uses E0118's read-only observation port on each functional
  SRAM. No engine or data-store code is changed. The visible
  word is the shadow at PC zero or the loaded programmable
  word otherwise. [pair.sv](pair.sv) feeds both tops the same
  future raw input. No loader actions occur. The arrays can
  differ. The implication about a common current word is used
  only for a program loaded identically in both executions.
- [controls.py](controls.py) supplies public load and run vectors
  for a fixed 143-row image. It handles only the narrow timing
  profile and two values per byte. Two further histories expose
  exactly what aliases on that image. Three raw patches exercise
  the reserved TAKE bit and the taken and untaken guard address.
  Additional small images distinguish remaining counts, scratch
  values and initial TX data. Icarus and Verilator run the
  uninstrumented B1 top on all of these vectors. The existing
  pin bench passively reads status between active edges. No
  host response influences a running image.
- [results.py](results.py) inspects the 74-assertion induction
  and five intentionally false statements. Only the latter use
  a targeted pre-state and next fetched row. Their witnesses
  must fail the designated line at solver step 2, and all 50
  engine bits, both input stages, fixed register data, RX and
  instruction must match the model on both sides of the edge.
  This checks a local transition, with separate simulator evidence
  for the public paths to it. The pair proof has no user-supplied
  assumptions.

The solver proves the local hardware implications. The decoded
waveforms and counting argument supply the global contradiction.
No enumeration of possible B1 programs is needed.
