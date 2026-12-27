# Sources and provenance

Checked: 2026-09-25. Recheck changeable rules before a release/submission.

S1 rechecked: **2026-12-02**. The server's modification timestamp and ETag changed,
but the HTML is byte-identical to the November 14 G4 and November 24 observations; see the
[2026-12-02 comparison](research/rule-reviews/2026-12-02.json) and the
[Tiny Tapeout CMOS5L shuttle-policy audit](research/shuttle-policy-audit-2026-12-02.md).
The November 9 update confirms an **8x4**
allocation and says the template's main branch targets CMOS5L. The deadline
remains **18 January 2027**. This supersedes the November 3 observation of 6x4
with a possible expansion. D33 records the reviewed current
template/action/support/PDK identities; D35/E0031 qualifies compact10 under D34.
G1-G5 are complete, with historical physical conditions preserved. The
submission form opened on 24 December 2026; E0047 retains the original rule mapping, and the
[requirement check](submission.md#requirement-check) has the current one.
S13 was rechecked
on 2026-11-12 for D36's I2C digital contract, including data/ACK-valid maxima.

| ID | Source | Use |
|---|---|---|
| S1 | https://blog.janestreet.com/protocol-emulator-asic-competition/ | Official scope, deadline, allocation and process |
| S2 | https://www.tinytapeout.com/ | Project documentation |
| S3 | https://github.com/TinyTapeout/ttihp-verilog-template | Current template entry point named by S1; the original cmos5l-branch import remains pinned by S4 |
| S4 | https://github.com/TinyTapeout/ttihp-verilog-template/commit/b86a2a781484bcab7ba522dc5de540086695a430 | Imported immutable revision |
| S5 | https://www.tinytapeout.com/guides/local-hardening/ | General hardening guide; does not itself lock CMOS5L inputs |
| S6 | https://developers.openai.com/codex/guides/agents-md | Repository instructions for Codex |
| S7 | https://github.com/YosysHQ/oss-cad-suite-build/releases/tag/2026-07-29 | Pinned open EDA developer bundle |
| S8 | https://github.com/chipsalliance/verible/releases/tag/v0.0-4296-g0f262651 | Pinned Verible lint binary |
| S9 | https://github.com/raspberrypi/pico-sdk/tree/079c6f39023649b154152db30f1d781e884879bc | Immutable Raspberry Pi PIO SDK source studied as an I/O-engine precedent |
| S10 | https://github.com/olofk/serv/tree/f200eb2ed7b69ac1c6b8eddd47654522aeee5ce8 | Immutable SERV bit-serial CPU reference |
| S11 | https://github.com/YosysHQ/picorv32/tree/ef203c2b0a3fb793280f5114941416c425c5b461 | Immutable PicoRV32 configurable CPU reference; archived at observation |
| S12 | https://github.com/lowRISC/opentitan/tree/0863fb90a54fb6bf53dd26f379337e2f1e7d5916/hw/ip | Immutable OpenTitan protocol-IP documentation reference |
| S13 | https://www.nxp.com/docs/en/user-guide/UM10204.pdf | NXP UM10204 Rev. 7.0 I2C-bus specification and digital timing authority |
| C1 | https://github.com/Abagel-coder/protocol-emulator/tree/3546bcf6836ecc5256602812337cb92b11f0723f | Contemporary competition architecture self-report; not independently reproduced |
| C2 | https://github.com/satyaammu93/jane-street-asic-2026/tree/65e0a742c1f91ac730c137afea5e154287267d67/protocol_emulator | Contemporary competition architecture self-report; not independently reproduced |
| C3 | https://github.com/sjrai007/gp_pae/tree/621f4326131681d3d76320b83e9d14375961ce3a | Contemporary competition architecture self-report; not independently reproduced |
| U1 | `source-pack.md` | User-provided project direction and historical OpenKnowledge references |

Current rule summary: a public reprogrammable design, CMOS5L, 8x4 tiles,
passing Tiny Tapeout GDS/precheck, architecture/ISA documentation, programming
tools, examples and a verification write-up. There is no prescribed clock
frequency; 50 MHz was the project comparison condition of the 0x22 chip, and 0x24 is built for 60 MHz. The remaining
execution priorities and completion checks are project decisions in [D32](decisions/0032-goals-to-submission-readiness.md).

The template's old inline tile-size comment is not used as a physical-area
measurement. Physical reports will be the authority for usable area and fit.

Research metadata, licenses, Git blob identities and the observation timestamp
for S9-S13 and C1-C3 are locked in `research/source-lock.json`. Upstream claims
remain upstream claims until reproduced in this repository's controlled flow.
