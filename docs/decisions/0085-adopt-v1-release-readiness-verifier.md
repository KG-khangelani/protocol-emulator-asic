# D85: Adopt One-Command `v1.0.0` Judge Verifier and Synchronize Front-Door Submission Materials

- **Date:** 2026-12-07
- **Status:** Adopted (`E0083`, `PASS_V1_RELEASE_READINESS_AUDIT`)
- **Related:** D49, D69, D76–D84

## Context

Between `v0.1.1` (2026-11-15) and `E0082` (2026-12-07), the repository accumulated 12 protocol/waveform families on unchanged frozen `v0.1.0` silicon, full-flow 130 nm routed Pareto ablations (`E0075`), a Z3 SMT temporal compiler (`E0076`), formal RTL↔routed-netlist equivalence proofs (`E0077`), physical GDSII/SPICE/SPEF/SDF/PDN/CTS/OCV/CMP/KLayout-DRC signoff (`E0078`–`E0081`), and a 5-tab React 19 Silicon Studio (`site/studio/`). Reviewers needed a single deterministic command to verify the entire evidence chain without manual spelunking, and front-door documents (`README.md`, `docs/submission.md`, `docs/info.md`, `docs/ai-use.md`, `site/index.html`, and `docs/releases/v1.0.0.md`) needed synchronization.

## Decision

1. **Add [`tools/verify_v1_release.py`](../../tools/verify_v1_release.py)** and record its full audit in `evidence/E0083-v1-release-readiness-audit/`. In one command, a judge can independently verify all 20 locked production silicon inputs, metadata/learning/M0 locks, SHA-256 integrity across 16 headline evidence records (`E0045`–`E0082`), parity of `site/studio/studio_data.json` and `web/src/data/atlas.json`, host Python tests, JS 13-program bit-exact engine checks, Atlas (`24/24`), Pages (`4/4`), and Playwright Chromium UI verification.
2. **Prepare [`docs/releases/v1.0.0.md`](../releases/v1.0.0.md)** and synchronize all front-door submission documents and the GitHub Pages showcase (`site/index.html`) to the exact verified `E0082`–`E0083` state while keeping all 20 locked physical inputs (`v0.1.0`, `45c55f7`, `0x22`) unchanged and preserving every claim boundary (`Fabricated silicon: NOT EVALUATED`, `G6: PENDING`).
