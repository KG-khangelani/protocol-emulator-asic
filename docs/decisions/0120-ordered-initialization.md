# D120. Exchange sparse first writes for 255 program words

20 December 2026 · [A1 and A2 interface](../specs/dense-store.md) ·
[Digital evidence](../../evidence/E0118-dense-store/README.md)

Adopt ordered initialization as an **experiment** on the existing
single-port 256×32 SRAM. Keep the public clock and pin allocation.
Retain the word-zero shadow and the full eight-bit prefetch.
Expose words 0…254 and reserve 255 as the invalid-fetch guard. Use
the actual full engine for A1 and the seven-family derivative for A2.

One initialized count replaces the per-word validity bitmap. A first
write must append the next word, with zeros for untouched lanes.
Later patches may arrive in any order. Reads of missing words return
zero. A hole, an invalid bank or an invalid length latches a loader
error until reset. The new count and error selectors make partial
programming visible. A shorter committed length preserves initialized
words above it. Require a reset, interface check, full readback and
commit when installing an unrelated image.

This is a new host contract. Sparse first writes still require 0x22 or
a different implementation. The physical cost has to be measured with
its own route and electrical checks. Keep both new IDs out of the
production assembler and all protected inputs unchanged.
