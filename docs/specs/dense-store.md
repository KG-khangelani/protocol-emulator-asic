# G46 and G47. More program space in the installed SRAM

20 December 2026. Hypothesis under test. The [qualified 0x22 store](g2-production-profile.md)
pays one resettable state bit per logical word. Host scripts normally
write dense images in order. How much of the overhead can an explicit
first-touch order remove? Use the same single 256×32 SRAM, digital
models, public clock, 8×4 outline and 20 ns target. Keep the entire
production profile immutable. Generate isolated sources in `build/`.
No production firmware or loader may infer this experiment from 0x22.

## Interface A1

Keep the [G2 synchronous transfer and fetch conventions](g2-sram-prefetch-screen.md)
except for the following experiment. Keep the full nine-family
instruction engine, both payloads, two-stage input synchronizers,
open-drain rules, timeouts, status and hot restart. A separate A2
experiment may use the E0072 seven-family engine on this store.
Runtime selector 7 and register read 7 identify 0xa1 or 0xa2.
The host must compare the full ID **before writing**. An old loader
using bank 16 as a negative control would now select a real bank.

| Selector | Read | Write with reset released and enable high |
|---|---|---|
| Program byte, `ui_in[5]=0` in load mode | Registered, after the rising edge, including with enable low | Update one lane as specified below |
| Register 0 | Committed length in load mode, zero as a runtime read | Commit 1…255 words, up to the initialized count. Return to bank zero |
| Register 5 | Current bank, zero extended | Select 0…31. Clear length and ready |
| Register 6 | Full PC | Ignored |
| Register 7 | Engine and store ID | Ignored |
| Register 8 | Initialized word count | Ignored |
| Register 9 | Sticky loader error, zero extended | Ignored |

Use `ui_in[7]` for load mode, bit 6 for writes and bit 5 for registers.
The low five bits select a byte or register. In load mode the host
drives writes, the chip drives all eight UIO pins during reads and
the engine resets synchronously. In run mode 0x60…0x7f select
combinational UO register reads without taking GPIO ownership. Other
UO status retains state, ready and the low five PC bits. TX0, TX1,
RX and RX valid keep their existing selectors and lifetimes.
Synchronous active-low reset wins over every write regardless of
enable. It clears the initialized count, bank, length, ready, loader
error, read tags and word-zero shadow. The SRAM has no reset.

### One boundary for first writes

Let `i = 8 × bank + (byte_address >> 2)` and let `count` start at zero.

* For `i < count` change only the selected byte, little endian.
* For `i == count < 255` write all four lanes, inserting the selected
  byte in a zero word, then increment count. The first lane may be any
  of the four. All other lanes must read zero even after a warm reset.
* For `i > count` or `i = 255` reject the write. A read at any
  `i >= count` returns zero and has no side effects.
* Every accepted program write clears ready and preserves the last
  length. Selecting a valid bank clears ready and length even when
  the bank is unchanged. Committing a valid length sets ready. It
  may select a proper prefix. A shorter length never erases the tail.
* A rejected byte, invalid bank, zero length or length above count
  latches loader error and clears bank, length and ready. Preserve
  count and existing bytes for diagnosis. Ignore further program,
  length and bank writes until reset. Data registers stay independent.
  Disabled writes have no effect. Registered byte reads are specified
  only on reads. Never rely on same-edge SRAM write-through.

This is an explicit replacement for sparse loading. A failed partial
upload cannot publish a hole. A host that intended a patch, skipped a
byte within a word, or recommitted an old tail can still load the wrong
program. Read back all intended bytes and check error and count. This
interface provides no transactional rollback or integrity code.

### Execution

Instruction zero comes from the shadow on the first active edge.
Prefetch the engine's actual next PC. Require matching registered
address and a present word for any other valid fetch. A disabled
engine holds its PC. A committed program has `0 <= pc < length` on
valid fetches. Branches use all eight bits. Address 255 is a guard,
including the fall-through from 254. An invalid RUN fetch faults
according to the existing engine. Never wrap into word zero or execute
stale data. Use final HALT or the existing bounded-failure rules.
Instruction timing, hold windows and pad assumptions remain unchanged.

## Gates before drawing conclusions

1. Compare the isolated store to independent logical bytes and an
   arbitrary-address formal observer. Cover partial lanes, the shared
   bit-7 boundary, bank 31, address 254, guard 255, reset reuse,
   disabled writes and reads, uninitialized holes, invalid controls,
   stale-lane and alias counterexamples. Check the actual FPGA-free
   public path with Icarus and Verilator and the vendor digital models.
2. Exercise a meaningful program larger than 128 words. Compare every
   public observation to a separate specification, including full PC
   reads, entry, crossing the high bit, exit and terminal state. Retain
   a lower-half comparison on old legal input. Keep the old assembler,
   loader and program IDs fixed. Name new interfaces explicitly.
3. For G47, compare the real macro and full top under the same flow
   and electrical checks as [the held engine](held-route.md).
   Check all corners, DRC, LVS, equivalence and public gate traces.
   Retain failures and repairs. Measure logic and SRAM separately.
   A smaller standard-cell area does not reduce the fixed outline.
   A local route never qualifies this replacement for submission.
