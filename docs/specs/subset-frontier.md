# G26. Decide the entire operation subset lattice

Prospective addendum to [G24](four-operations.md), 20 December 2026.

Which operation subsets suffice for exactly the same held-data SPI
exchange? G24 rules out subsets below four classes but a necessary
condition alone can leave several unsupported quartets. Decide all 512.
Include an explicit exclusion or an assembled, tested witness for each.

Count an available class even if unused. A superset can execute the
same unchanged program. The program may use either payload slot.
The class restriction applies to executed instructions. Use legal
v1 behavior, ordinary public loading and uninterrupted enabled execution
with a single fixed program for every byte pair. No host service or
external change to the digital fixture. Require the same G24 output,
abort and result observations. The timing of internal RX writes before
successful completion can vary.

## Test the necessity argument

- Reuse the HALT and input dependence checks. Check if an exact DONE
  followed one clock later by HALT can be obtained without SET, even
  allowing a DRIVE auxiliary mask or a final SHIFT_STEP that sets DONE.
  In particular, the last step may overwrite the required received byte.
  Try request `0xa5`, with one low interval of CS and all other input
  pins low after deselect. Permit arbitrary TX bytes in this check.
- Prove a lower bound on the uninterrupted busy interval and stable
  output enables of an executed SHIFT_BURST. Use it with the exact
  public enable schedule and legal abort alternatives to cover every
  possible issue clock through completion. Use a common prefix only
  where the same fixed binary and same inputs force the same history.
- Prove the remaining operations cannot generate a receive commit
  without SHIFT_STEP or the combination DRIVE and SAMPLE. Test each
  assertion against a deliberate change to its premises.
- Use the production engine, allow arbitrary instruction operands and
  check reachability or induction. Report failed controls and any
  unresolved coverage explicitly.

## Test the sufficiency argument

Construct an alternative from DRIVE and SAMPLE without LOOP, WAIT,
SHIFT_STEP or SHIFT_BURST. Check the entire SPI output schedule,
matched 331-case comparison, delayed-data sensitivity and full receive
result. Use the same public loading tests, two RTL simulators, the
submitted functional netlist, symbolic input data, independently chosen
half periods, repeated interrupted prefixes and arbitrary-pin protection
properties. Expose any change in sampling instant or program footprint.

Scope is a decision about this fixed workload, complete with timing,
payload and status requirements. Changing any of those requirements,
the ISA or the interface opens a different optimization problem.
