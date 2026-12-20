# G43. Can the seven-operation engine complete the I²C matrix?

20 December 2026. The [E0072 test](../../test/test_pareto_min7_public.py)
assembles the 97-word combined transaction. Its I²C check ends after
assembly. Test that exact binary on the isolated `minimal_complete_7op`
engine and the repaired [E0096 route](../../evidence/E0096-repaired-routes/README.md).
Keep the production hardware and the historical experiments unchanged.

Use the frozen [G2 acceptance contract](p-i2c-controller-100k.md),
[public cases](../../test/test_i2c_general_public.py), scripted target
and independent wire oracle. Load and read back each program through
the public interface. Use one image per transaction kind, with address
and write data in the existing two payload slots. Apply the same receive
rewrite to the read-only example. Record the unmodified write image.
Check all reachable instruction forms against the seven retained classes
and verify that the two removed shift encodings fault.

- Compare all 1,160 historical cases on Icarus and Verilator. Keep
  their intent, input phases, stretches, timeouts, rejection controls
  and outcome checking. Include every clock release and the observation
  exactly on the 50,000th clock. Require agreement on public traces.
- Inspect the final receive sequence. A zero payload bit can lower
  SCL on DRIVE before the SAMPLE. Vary the target response at the
  falling edge, including an immediate next bit and a late change.
  Verify the receive byte with the real input synchronizer and a
  distinct stale result. Keep failing mutations. If the historical
  image fails, retain its first witness and qualify a correction
  separately.
- Exercise the same public interface on functional gates. Include
  each transaction kind, success and failure category, and both
  falling-edge paths. Record the exact subset and the unit of work.
  Bind the gate file, RTL variant, tools and images to the result.
  Supply a replay check for the archived comparison without a PDK.

This is a digital qualification of three programs at the 20 ns core
period. Measure achieved pulse timing. Electrical compliance, timing
with physical delay, new production acceptance and global operation
minimality are outside this test.
