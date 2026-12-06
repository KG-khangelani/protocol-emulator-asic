# Contributing

Start with `docs/goal.md`, `docs/state.md`, the active row in
`docs/backlog.md`, and the relevant specification. The project works by
formalizing a claim, executing a check, trying to falsify it, recording the
result, and only then converging on a decision.

## Change discipline

- Keep each commit cohesive and include the tests or evidence for its claim.
- Do not mix generated PDK, GDS or bulk run output into source commits.
- Never broaden architecture while a prerequisite milestone gate is open.
- Preserve the Tiny Tapeout interface and `src/config.json` unless a documented
  physical result requires a change.
- Retain failing seeds, waveforms and counterexamples when they affect a
  decision.
- Use explicit widths, synthesizable Verilog, nonblocking clocked assignments,
  `default_nettype none`, and no internally generated clocks.
- Do not commit credentials, tokens, `.env` files or proprietary process data.

## Before a commit

Run the checks supported by the current environment. The quick Windows-safe
structural command is:

```powershell
& .\.venv\Scripts\python.exe tools\check_project.py
```

Use `.\tools\workbench.ps1 Evidence` for the full locked fast gate.
Report missing tools as `BLOCKED`; do not reinterpret them as a pass.

For the optional Python type check, install Pyrefly and run it from the
repository root:

```powershell
python -m pip install -r requirements-pyrefly.txt
python -m pyrefly check
```

Pyrefly covers root-level Python files, `tools/`, `test/`, and `experiments/`;
archived evidence and generated output are excluded. It is a developer check,
not part of the locked RTL/physical qualification workbench.

Update `docs/state.md`, the backlog, affected decisions and the research ledger
when a result changes project truth.
