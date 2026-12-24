# G55. Can B1 drive the frozen open-drain I²C workload?

20 December 2026. Use the [B1 timed rows](timed-rows.md), the
[G2 contract](p-i2c-controller-100k.md) and the
[G43 comparison](seven-i2c.md). Keep the historical engines,
wire oracle, target and production inputs unchanged. Only load
ordinary B1 images through its public interface. Isolate external
drivers while loading, read back every byte and flush both input
registers on the idle bus before execution.

Compile one image per transaction kind. Use TX0 for the address and
direction and TX1 for write data. Include single-byte write, read and
write followed by repeated START and read. Keep the three driven
status pins, open-drain directions, actual receive byte and terminal
halt semantics. Try reusing a shared address sequence and its last
clock across the two phases. The counter and input data occupy the
same scratch byte. Account for its lifetime, all possible NACK exits
and deadline cleanup. Identify every changed wire-level timing rule.

1. Reuse the 1,160 public transaction intents, phases, delays and
   negative controls. Check both RTL simulators through the B1 top,
   the unchanged target on a 5 ns event grid, a 20 ns core clock
   and the unchanged G2 oracle. Attempt the same functional check
   on the identified B1 gates when available.
2. Use all 76 release positions across the three successful shapes.
   The 50,000-clock deadline includes the first SCL observation,
   even on the last clock. B1 cannot encode that duration directly.
   Exercise both sides of the split in the wait and bound cleanup.
3. Test early and late target data, a stale RX after a warm reload,
   shifted sampling, scratch or commit mistakes and malformed drive.
   Check whether a nominal 500-clock cycle survives a short stretch
   that never reaches the sampled inputs. Preserve failing controls.
4. Bind public histories to the binaries, target, source hashes and
   simulator receipts. Supply an audit without a PDK. State exactly
   which timing deductions are general and which results come from
   finite inputs. Exclude analog I²C, new physical qualification
   and global operation or row minimality.
