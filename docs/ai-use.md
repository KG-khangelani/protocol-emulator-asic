# AI use and responsibility

This project was developed with substantial AI assistance through OpenAI
Codex, Google Antigravity (Gemini) and Anthropic's Claude. Codex and Antigravity
were used for the earlier 0x22 chip. Claude wrote the additions that make the current
0x24 chip in December 2026: the serial unit, the second channel, the queues and new instructions, the
programs from USB to CAN, their tests, proofs and fault runs, the layout settings, the FPGA benches and the
competition entry text. The review and attack rounds were also done by AI agents. The owner sets the project direction, priorities and authorization,
including the emphasis on a programmable shared core, retained evidence,
small commits and learning the RTL-to-chip workflow. AI assistance extends
beyond editing prose: it has contributed research and architecture proposals,
RTL, program generators and assembly tools, simulation tests, formal properties,
physical-flow integration, Z3 SMT timing synthesis, post-route physical signoff
audits (`E0071`–`E0083`), the React 19 Silicon Studio (`web/src/studio/`), evidence
auditors, and documentation.

AI agents also run commands, inspect failures and propose or implement revisions
within the authorized work. Parallel agents are used for bounded tasks such
as documentation and independent review when requested. This account does not
attribute every line or claim that the owner manually authored or checked all
generated material. The Git history, decision records and retained experiment
inputs identify the inspectable technical changes.

For G5, agents prepared the bounded use case, assembly programs, literal
schedule, public-pin runner, evidence audit, standalone package and guide.
The first assembly attempt exposed unsupported comment syntax; the original
failure was kept and a prospective correction changed only comment markers.
The unchanged production RTL then passed both simulators and clean-clone
reproduction. These results establish the recorded digital behavior; the
agent reviews themselves are not experimental evidence.

## How generated work is checked

The project treats generated code and explanations as proposals to test.
Acceptance criteria are written before experiments where practical; successful
execution must be tied to exact source and tool identities. Icarus and Verilator
provide distinct simulator implementations. Protocol oracles inspect public
wire behavior, while formal tools check explicit digital properties. Physical
qualification checks the produced layout and real netlist. Archive audits and
deliberate corruptions test whether evidence can support the recorded claims.

Tests, oracles, properties and auditors can themselves be AI-assisted. Logical
separation between a generator and an oracle reduces shared-implementation
errors, but it is not independent human authorship or certification. Agreement
between tools cannot rule out an incorrect common premise. Property coverage,
external timing assumptions, model limitations and inconclusive attempts stay
visible in [the verification account](verification.md).

## Decisions changed by evidence

The lower-area timed-GPIO P candidate was rejected after a physical fanout
failure. Register-backed program stores failed physical feasibility checks;
SRAM and prefetch were advanced only after separate behavior, mapping and
integration experiments. Early SRAM DRC and power-port failures remain retained
alongside the later passing configuration. Post-release routed 130 nm PnR
(`E0075`) reversed the pre-PnR synthesis sign of `council 2'b11` (`−0.82%`
mapped → `+5.28%` routed stdcells), and a direct critical-path SDF audit
(`E0081`) caught and eliminated a half-cycle `negedge ena` stimulus artifact
before locking pure clock-launched arrivals (`12.20 ns` slow). Every later
verification suite includes deliberate negative controls and mutation checks
(e.g., catching a single-gate `inv_1→buf_1` netlist mutant in `E0077`,
severing 75% of the 144 custom Metal4 SRAM bridges in `E0079`, killing `30/30`
curated RTL bugs across directed/fuzzer/formal layers in `E0089`, auditing
`99.78%` Verilator toggle coverage and `282,271` zero-mismatch bus-fuzzer edges
in `E0090`, and exposing live in-browser RTL fault injection in `D94`). The
documentation distinguishes generic counts, mapped cost, routed timing,
zero-delay netlist simulation, timed SDF propagation, and actual hardware
observations.

AI explanations are not proofs, and a green workflow is not sufficient evidence
on its own. Original artifacts, exact input hashes, failure controls and replay
instructions support review. No fabricated-silicon validation or external human
certification is claimed. The owner's understanding is a separate assessed goal;
successful automation does not complete the pending M0 teach-back.
