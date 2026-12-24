/* SPDX-License-Identifier: Apache-2.0 */
/**
 * Node.js Track 2 simulator runner for G8 optical_witness_trigger.asm.
 * Uses web/src/studio/od128_engine.mjs (ES module port of od128-sram-v1)
 * to produce full cycle-by-cycle traces for bit-exact cross-checking
 * against Python tools/od128_sim.py.
 */

import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// Use the global `process`: importing 'node:process' makes piped stdin non-blocking
// on Linux, and synchronous reads of more than ~64 KiB then fail with EAGAIN.

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..', '..');

const { assemble, Od128Chip, HALTED, FAULTED, STATE_NAMES } = await import(
  new URL('../../web/src/studio/od128_engine.mjs', import.meta.url)
);

function uioInForEdge(edge, stimulus, idleInputs) {
  let val = idleInputs & 0xFF;
  for (const pulse of stimulus) {
    if (edge >= pulse.start_edge && edge <= pulse.end_edge) {
      val |= (1 << pulse.pin);
    }
  }
  return val & 0xFF;
}

function runScenario(asmSource, scenario) {
  const image = assemble(asmSource);
  const tx0 = scenario.tx0 !== undefined ? (scenario.tx0 & 0xFF) : image.payloads.TX0;
  const tx1 = scenario.tx1 !== undefined ? (scenario.tx1 & 0xFF) : image.payloads.TX1;
  const chip = new Od128Chip('v0.1.0');
  const loadSteps = chip.loadWordsPublic(image.words, {
    tx0,
    tx1,
    idleInputs: image.idleInputs,
  });

  const rows = [];
  let haltEdge = null;
  let haltedSeen = 0;
  const maxEdges = scenario.max_edges ?? 500;
  for (let edge = 1; edge <= maxEdges; edge++) {
    const padIn = uioInForEdge(edge, scenario.stimulus ?? [], image.idleInputs);
    const out = chip.tick({ rstN: 1, ena: 1, uiIn: 0x00, uioIn: padIn });
    rows.push({
      edge,
      in: padIn,
      out: out.uioOut,
      oe: out.uioOe,
      status: out.uoOut,
      pc: chip.pc,
      state: chip.state,
    });
    if (chip.state === HALTED || chip.state === FAULTED) {
      if (haltEdge === null) haltEdge = edge;
      haltedSeen++;
      if (haltedSeen >= 4) break;
    }
  }

  const traceCanonical = JSON.stringify(rows);
  const traceSha256 = crypto.createHash('sha256').update(traceCanonical).digest('hex');

  return {
    name: scenario.name,
    tx0,
    tx1,
    words: image.instructions.map((i) => i.hex),
    word_count: image.wordCount,
    load_edges: loadSteps,
    runtime_edges: rows.length,
    terminal_edge: haltEdge,
    terminal_state: STATE_NAMES[chip.state],
    final_pc: chip.pc,
    interface_id: `0x${chip.outputs(0x67).uoOut.toString(16).padStart(2, '0')}`,
    trace_sha256: traceSha256,
    trace: rows,
  };
}

function main() {
  const raw = fs.readFileSync(0, 'utf8');
  const req = JSON.parse(raw);
  const asmPath = path.resolve(REPO_ROOT, req.asm_path);
  const asmSource = fs.readFileSync(asmPath, 'utf8');
  const results = req.scenarios.map((sc) => runScenario(asmSource, sc));
  process.stdout.write(`${JSON.stringify({ engine: 'od128_engine.mjs', results }, null, 2)}\n`);
}

main();
