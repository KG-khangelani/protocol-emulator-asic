/* SPDX-License-Identifier: Apache-2.0 */
/**
 * Reusable Node.js dual-simulator cross-check runner for G10 scientific workloads.
 * Uses web/src/studio/od128_engine.mjs (ES module port of od128-sram-v1, 0x22)
 * to produce bit-exact cycle-by-cycle traces for parity checking against
 * Python tools/od128_sim.py (both .asm assembly and raw-word negative controls).
 */

import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';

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

function runScenario(mode, sourceOrWords, scenario) {
  let words;
  let hexWords;
  let idleInputs = scenario.idle_inputs ?? 0;
  let tx0 = scenario.tx0 ?? 0;
  let tx1 = scenario.tx1 ?? 0;

  if (mode === 'asm') {
    const image = assemble(sourceOrWords);
    words = image.words;
    hexWords = image.instructions.map((i) => i.hex);
    idleInputs = scenario.idle_inputs !== undefined ? (scenario.idle_inputs & 0xFF) : image.idleInputs;
    tx0 = scenario.tx0 !== undefined ? (scenario.tx0 & 0xFF) : image.payloads.TX0;
    tx1 = scenario.tx1 !== undefined ? (scenario.tx1 & 0xFF) : image.payloads.TX1;
  } else if (mode === 'raw_words') {
    words = sourceOrWords.map((w) => (typeof w === 'string' ? parseInt(w, 16) : w) >>> 0);
    hexWords = words.map((w) => w.toString(16).padStart(8, '0'));
    tx0 &= 0xFF;
    tx1 &= 0xFF;
    idleInputs &= 0xFF;
  } else {
    throw new Error(`Unsupported mode: ${mode}`);
  }

  const chip = new Od128Chip('v0.1.0');
  const loadEdges = chip.loadWordsPublic(words, {
    tx0,
    tx1,
    idleInputs,
  });

  const rows = [];
  let terminalEdge = null;
  let terminalSeen = 0;
  const maxEdges = scenario.max_edges ?? 500;
  const stopAfterTerminal = scenario.stop_after_terminal ?? 4;
  const uiInSchedule = scenario.ui_in_by_edge ?? {};

  for (let edge = 1; edge <= maxEdges; edge++) {
    const padIn = uioInForEdge(edge, scenario.stimulus ?? [], idleInputs);
    const uiIn = uiInSchedule[String(edge)] !== undefined ? (uiInSchedule[String(edge)] & 0xFF) : 0x00;
    const out = chip.tick({ rstN: 1, ena: 1, uiIn, uioIn: padIn });
    const rxResult = chip.outputs(0x62).uoOut;
    const rxValid = chip.outputs(0x63).uoOut;
    rows.push({
      edge,
      ui_in: uiIn,
      in: padIn,
      out: out.uioOut,
      oe: out.uioOe,
      status: out.uoOut,
      pc: chip.pc,
      state: chip.state,
      rx_result: rxResult,
      rx_valid: rxValid,
    });
    if (chip.state === HALTED || chip.state === FAULTED) {
      if (terminalEdge === null) terminalEdge = edge;
      terminalSeen++;
      if (stopAfterTerminal > 0 && terminalSeen >= stopAfterTerminal) break;
    }
  }

  const traceCanonical = JSON.stringify(rows);
  const traceSha256 = crypto.createHash('sha256').update(traceCanonical).digest('hex');

  return {
    name: scenario.name,
    tx0,
    tx1,
    words: hexWords,
    word_count: words.length,
    load_edges: loadEdges,
    runtime_edges: rows.length,
    terminal_edge: terminalEdge,
    terminal_state: STATE_NAMES[chip.state],
    final_pc: chip.pc,
    final_rx_result: chip.outputs(0x62).uoOut,
    final_rx_valid: chip.outputs(0x63).uoOut,
    interface_id: `0x${chip.outputs(0x67).uoOut.toString(16).padStart(2, '0')}`,
    trace_sha256: traceSha256,
    trace: rows,
  };
}

function main() {
  const raw = fs.readFileSync(0, 'utf8');
  const req = JSON.parse(raw);
  let sourceOrWords;
  const mode = req.mode ?? 'asm';
  if (mode === 'asm') {
    if (req.asm_source !== undefined) {
      sourceOrWords = req.asm_source;
    } else {
      const asmPath = path.resolve(REPO_ROOT, req.asm_path);
      sourceOrWords = fs.readFileSync(asmPath, 'utf8');
    }
  } else {
    sourceOrWords = req.raw_words;
  }
  const results = req.scenarios.map((sc) => runScenario(mode, sourceOrWords, sc));
  process.stdout.write(`${JSON.stringify({ engine: 'od128_engine.mjs', results }, null, 2)}\n`);
}

main();
