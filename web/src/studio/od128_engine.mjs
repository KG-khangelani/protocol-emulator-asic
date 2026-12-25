/* SPDX-License-Identifier: Apache-2.0 */
/**
 * Bit-exact full 9-opcode od128-sram-v1 assembler + cycle-exact chip simulator (interface 0x22).
 * Direct 1-to-1 ES Module port of tools/assembler.py + tools/od128_sim.py (zero dependencies).
 * Supports production v0.1.0, 7-op od128-min, and council_non_abort_waitpin (2'b11) ISA variants.
 */

export const TARGET = 'od128-sram-v1';
export const CAPACITY = 128;
export const RUN = 0;
export const WAITING = 1;
export const HALTED = 2;
export const FAULTED = 3;
export const STATE_NAMES = ['RUN', 'WAITING', 'HALTED', 'FAULTED'];

export const FAULT_CATALOG = [
  {
    id: 'NONE',
    mutantId: 'BASELINE',
    module: 'src/*.v',
    category: 'baseline',
    label: 'NONE — Golden v1.0.0 Silicon',
    shortLabel: 'NONE (Golden)',
    description: 'Unmodified frozen v1.0.0 od128-sram-v1 (interface 0x22) RTL model.',
    recommendedPresetId: 'uart_tx_115200',
    killedLayers: 'Baseline (0 mismatches)',
  },
  {
    id: 'M01_WAIT_OFF_BY_ONE',
    mutantId: 'M01',
    module: 'src/m1_engine.v',
    category: 'timing',
    label: 'M01 — WAIT Countdown Off-by-One',
    shortLabel: 'M01: WAIT −1 clk',
    description: 'WAIT countdown terminates 1 cycle early (wait_left > 2 instead of > 1).',
    recommendedPresetId: 'ws2812b_50mhz',
    killedLayers: 'L1 + L2 (Sim-Only)',
  },
  {
    id: 'M04_SET_OE_VAL_SWAP',
    mutantId: 'M04',
    module: 'src/m1_engine.v',
    category: 'gpio',
    label: 'M04 — SET Value/OE Swapped',
    shortLabel: 'M04: SET val↔oe',
    description: 'SET swaps value [7:0] and oe [15:8] bit-fields (also matches real E0071 bring-up bug).',
    recommendedPresetId: 'uart_tx_115200',
    killedLayers: 'L1 + L2 (Sim-Only)',
  },
  {
    id: 'M06_WAIT_PIN_SKIP_CLEARS_SHIFT',
    mutantId: 'M06',
    module: 'src/m1_engine.v',
    category: 'branch_wait',
    label: 'M06 — WAIT_PIN(skip) Clears Shift',
    shortLabel: 'M06: T1 Skip Fault',
    description: 'Immediate WAIT_PIN(on_timeout=skip) erroneously clears shift_active (E0073 Z3 T1 mutant).',
    recommendedPresetId: 'manchester_tx_1m',
    killedLayers: 'L1 + L2 + L3 Formal (Z3 T1)',
  },
  {
    id: 'M10_SHIFT_BIT_ORDER_FLIP',
    mutantId: 'M10',
    module: 'src/m1_engine.v',
    category: 'serial_shift',
    label: 'M10 — Shift MSB/LSB Order Flipped',
    shortLabel: 'M10: MSB↔LSB Flip',
    description: 'Serial TX bit extraction inverts MSB-first vs LSB-first order.',
    recommendedPresetId: 'uart_tx_115200',
    killedLayers: 'L1 + L2 + L3 Formal',
  },
  {
    id: 'M11_OPEN_DRAIN_OE_BROKEN',
    mutantId: 'M11',
    module: 'src/m1_engine.v',
    category: 'serial_shift',
    label: 'M11 — Open-Drain OE Drives High',
    shortLabel: 'M11: OD OE Contention',
    description: 'Open-drain serial drive leaves TX output-enable asserted on logic-1 bits.',
    recommendedPresetId: 'i2c_write_read',
    killedLayers: 'L1 + L2 + L3 Formal',
  },
  {
    id: 'M26_SYNC_SINGLE_STAGE',
    mutantId: 'M26',
    module: 'src/m1_input_sync.v',
    category: 'cdc_sync',
    label: 'M26 — Single-Stage CDC Sync Bypass',
    shortLabel: 'M26: 1-Cycle Sync',
    description: 'Bypasses 2nd synchronizer stage (1-cycle latency instead of 2-cycle CDC sync).',
    recommendedPresetId: 'i2c_write_read',
    killedLayers: 'L1 + L2 + L3 Formal',
  },
];

export const VALID_FAULTS = new Set(FAULT_CATALOG.map((f) => f.id));

const OP_SET = 0;
const OP_WAIT = 1;
const OP_HALT = 2;
const OP_WAIT_PIN = 3;

const FIELDS = {
  SET: [['mask', 'value', 'oe'], []],
  WAIT: [['cycles'], []],
  HALT: [[], []],
  WAIT_PIN: [['pin', 'level', 'timeout'], ['on_timeout']],
  LOOP: [['count', 'end'], []],
  SHIFT_STEP: [['tx', 'rx', 'order'], ['drive', 'payload']],
  SHIFT_BURST: [['tx', 'rx', 'order', 'period'], []],
  DRIVE: [['tx', 'rx', 'order', 'mask', 'value'], ['drive', 'payload']],
  SAMPLE: [['tx', 'rx', 'order', 'delay'], []],
};

const RESERVED = new Set([
  ...Object.keys(FIELDS),
  'TX0', 'TX1', 'fault', 'skip', 'lsb', 'msb', 'push_pull', 'open_drain',
]);

const NAME_RE = /^[A-Za-z_][A-Za-z_0-9]*$/;

export class AssemblyError extends Error {
  constructor(line, message) {
    super(`Line ${line}: ${message}`);
    this.line = line;
    this.rawMessage = message;
  }
}

const LITERAL_RE = /^(?:0[xX](?:_?[0-9a-fA-F])+|0[bB](?:_?[01])+|0[oO](?:_?[0-7])+|0(?:_?0)*|[1-9](?:_?[0-9])*)$/;
const EXPR_LIMIT = 1n << 64n;

/**
 * Safe bounded integer arithmetic expression evaluator (no eval/Function).
 * BigInt arithmetic with the same limits as tools/assembler.py: every step fits 64 bits.
 */
function evaluateBig(text, symbols, line) {
  if (text.length > 256) throw new AssemblyError(line, 'expression exceeds 256 characters');
  const tokens = [];
  let i = 0;
  while (i < text.length) {
    const ch = text[i];
    if (/\s/.test(ch)) { i++; continue; }
    if (text.slice(i, i + 2) === '//' || text.slice(i, i + 2) === '<<' || text.slice(i, i + 2) === '>>') {
      tokens.push({ type: 'op', val: text.slice(i, i + 2) });
      i += 2; continue;
    }
    if ('+-*/()~|&^'.includes(ch)) {
      tokens.push({ type: ch === '(' || ch === ')' ? ch : 'op', val: ch });
      i++; continue;
    }
    if (/[0-9]/.test(ch)) {
      let j = i;
      while (j < text.length && /[0-9a-fA-FxXbBoO_]/.test(text[j])) j++;
      const raw = text.slice(i, j);
      if (!LITERAL_RE.test(raw)) throw new AssemblyError(line, `invalid integer literal ${raw}`);
      tokens.push({ type: 'num', val: BigInt(raw.replace(/_/g, '')) });
      i = j; continue;
    }
    if (/[A-Za-z_]/.test(ch)) {
      let j = i;
      while (j < text.length && /[A-Za-z_0-9]/.test(text[j])) j++;
      tokens.push({ type: 'id', val: text.slice(i, j) });
      i = j; continue;
    }
    throw new AssemblyError(line, `unexpected token ${ch} in expression ${text}`);
  }
  let pos = 0;
  const peek = () => tokens[pos];
  const consume = () => tokens[pos++];
  let nodes = 1; // counted as Python's ast.walk does
  const step = (value, size = 2) => {
    nodes += size;
    if (nodes > 64) throw new AssemblyError(line, 'expression exceeds 64 syntax nodes');
    if (value >= EXPR_LIMIT || value <= -EXPR_LIMIT) {
      throw new AssemblyError(line, 'integer expression exceeds 64 bits');
    }
    return value;
  };

  function parseBitOr() {
    let left = parseBitXor();
    while (peek()?.type === 'op' && peek().val === '|') { consume(); left = step(left | parseBitXor()); }
    return left;
  }
  function parseBitXor() {
    let left = parseBitAnd();
    while (peek()?.type === 'op' && peek().val === '^') { consume(); left = step(left ^ parseBitAnd()); }
    return left;
  }
  function parseBitAnd() {
    let left = parseShift();
    while (peek()?.type === 'op' && peek().val === '&') { consume(); left = step(left & parseShift()); }
    return left;
  }
  function parseShift() {
    let left = parseAddSub();
    while (peek()?.type === 'op' && (peek().val === '<<' || peek().val === '>>')) {
      const op = consume().val;
      const right = parseAddSub();
      if (right < 0n || right > 63n) throw new AssemblyError(line, 'shift count must be 0..63');
      left = step(op === '<<' ? (left << right) : (left >> right));
    }
    return left;
  }
  function parseAddSub() {
    let left = parseMulDiv();
    while (peek()?.type === 'op' && (peek().val === '+' || peek().val === '-')) {
      const op = consume().val;
      const right = parseMulDiv();
      left = step(op === '+' ? left + right : left - right);
    }
    return left;
  }
  function parseMulDiv() {
    let left = parseUnary();
    while (peek()?.type === 'op' && (peek().val === '*' || peek().val === '//')) {
      const op = consume().val;
      const right = parseUnary();
      if (op === '*') left = step(left * right);
      else {
        if (right === 0n) throw new AssemblyError(line, 'division by zero');
        const inexact = left % right !== 0n && (left < 0n) !== (right < 0n);
        left = step(left / right - (inexact ? 1n : 0n)); // floor, as Python's //
      }
    }
    return left;
  }
  function parseUnary() {
    if (peek()?.type === 'op' && (peek().val === '+' || peek().val === '-' || peek().val === '~')) {
      const op = consume().val;
      const v = parseUnary();
      return step(op === '+' ? v : op === '-' ? -v : ~v);
    }
    if (peek()?.type === '(') {
      consume();
      const v = parseBitOr();
      if (peek()?.type !== ')') throw new AssemblyError(line, 'missing closing parenthesis');
      consume();
      return v;
    }
    const tok = consume();
    if (!tok) throw new AssemblyError(line, `invalid integer expression: ${text}`);
    if (tok.type === 'num') return step(tok.val, 1);
    if (tok.type === 'id') {
      if (!Object.hasOwn(symbols, tok.val)) throw new AssemblyError(line, `unknown symbol '${tok.val}'`);
      return step(BigInt(symbols[tok.val]));
    }
    throw new AssemblyError(line, `unexpected token ${tok.val}`);
  }

  const val = parseBitOr();
  if (pos !== tokens.length) throw new AssemblyError(line, `trailing token in expression: ${text}`);
  return val;
}

export function evaluateExpr(text, symbols, line) {
  return Number(evaluateBig(text, symbols, line));
}

function parseOperands(text, line) {
  const fields = Object.create(null);
  const re = /([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.*?)(?=\s+[A-Za-z_][A-Za-z_0-9]*\s*=|$)/g;
  let pos = 0;
  let m;
  while ((m = re.exec(text)) !== null) {
    if (text.slice(pos, m.index).trim()) {
      throw new AssemblyError(line, 'operands must use name=expression separated by spaces');
    }
    const [, name, val] = m;
    if (name in fields) throw new AssemblyError(line, `duplicate operand '${name}'`);
    if (!val.trim()) throw new AssemblyError(line, `missing value for '${name}'`);
    fields[name] = val.trim();
    pos = re.lastIndex;
  }
  if (text.slice(pos).trim()) {
    throw new AssemblyError(line, 'operands must use name=expression separated by spaces');
  }
  return fields;
}

export function assemble(source) {
  const clean = source.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  // Null prototypes: names such as `constructor` must not resolve to Object members.
  const symbols = Object.create(null);
  const constants = Object.create(null); // BigInt until returned
  const labels = Object.create(null);
  const pending = [];
  const payloads = { TX0: 0, TX1: 0 };
  let idleInputs = 0;
  const dataSeen = new Set();
  let targetSeen = false;
  let idleSeen = false;

  const define = (name, val, line) => {
    if (!NAME_RE.test(name) || RESERVED.has(name)) {
      throw new AssemblyError(line, `invalid or reserved symbol '${name}'`);
    }
    if (name in symbols) throw new AssemblyError(line, `duplicate symbol '${name}'`);
    symbols[name] = val;
  };

  const srcLines = clean.split('\n');
  for (let idx = 0; idx < srcLines.length; idx++) {
    const line = idx + 1;
    let text = srcLines[idx].split(';', 1)[0].trim();
    if (!text) continue;
    if (!targetSeen) {
      const parts = text.split(/\s+/);
      if (parts.length !== 2 || parts[0] !== '.target' || parts[1] !== TARGET) {
        throw new AssemblyError(line, `first statement must be .target ${TARGET}`);
      }
      targetSeen = true;
      continue;
    }
    if (text.startsWith('.target')) throw new AssemblyError(line, 'duplicate or unsupported target declaration');
    if (text.startsWith('.const ')) {
      const m = text.match(/^\.const\s+(\S+)\s+(.+)$/);
      if (!m) throw new AssemblyError(line, 'use .const NAME expression');
      const v = evaluateBig(m[2], constants, line);
      define(m[1], v, line);
      constants[m[1]] = v;
      continue;
    }
    if (text.startsWith('.data ')) {
      const m = text.match(/^\.data\s+(\S+)\s+(.+)$/);
      if (!m || !Object.hasOwn(payloads, m[1])) throw new AssemblyError(line, 'use .data TX0/TX1 byte-expression');
      if (dataSeen.has(m[1])) throw new AssemblyError(line, `duplicate payload initialization ${m[1]}`);
      const v = evaluateExpr(m[2], constants, line);
      if (v < 0 || v > 255) throw new AssemblyError(line, 'payload must be 0..255');
      payloads[m[1]] = v;
      dataSeen.add(m[1]);
      continue;
    }
    if (text.startsWith('.idle ')) {
      if (idleSeen) throw new AssemblyError(line, 'duplicate idle-input declaration');
      const v = evaluateExpr(text.slice(6).trim(), constants, line);
      if (v < 0 || v > 255) throw new AssemblyError(line, 'idle inputs must be 0..255');
      idleInputs = v;
      idleSeen = true;
      continue;
    }
    const lm = text.match(/^([A-Za-z_][A-Za-z_0-9]*):\s*(.*)$/);
    if (lm) {
      define(lm[1], pending.length, line);
      labels[lm[1]] = pending.length;
      text = lm[2];
      if (!text) continue;
    }
    const pm = text.match(/^(\S+)(?:\s+(.*))?$/);
    const op = pm[1];
    if (!Object.hasOwn(FIELDS, op)) throw new AssemblyError(line, `unknown instruction or directive '${op}'`);
    pending.push({ op, fields: parseOperands(pm[2] || '', line), line, text });
    if (pending.length > CAPACITY) {
      throw new AssemblyError(line, `program exceeds ${CAPACITY} words`);
    }
  }
  if (!pending.length) throw new AssemblyError(1, 'program is empty');

  const length = pending.length;
  const instructions = [];
  const words = [];

  for (let pc = 0; pc < length; pc++) {
    const { op, fields: raw, line, text } = pending[pc];
    const [req, opt] = FIELDS[op];
    const allowed = new Set([...req, ...opt]);
    for (const k of Object.keys(raw)) {
      if (!allowed.has(k)) throw new AssemblyError(line, `unknown operand '${k}'`);
    }
    for (const k of req) {
      if (!(k in raw)) throw new AssemblyError(line, `missing operand '${k}'`);
    }
    const args = {};
    const num = (key, lo, hi) => {
      const v = evaluateExpr(raw[key], symbols, line);
      if (v < lo || v > hi) throw new AssemblyError(line, `${key} must be ${lo}..${hi}, got ${v}`);
      args[key] = v;
      return v;
    };
    const choice = (key, choices, def = null) => {
      const v = raw[key] ?? def;
      const idx = choices.indexOf(v);
      if (idx < 0) throw new AssemblyError(line, `${key} must be ${choices.join('/')}`);
      args[key] = v;
      return idx;
    };

    let word = 0;
    if (op === 'SET') {
      word = ((num('mask', 0, 255) << 16) | (num('oe', 0, 255) << 8) | num('value', 0, 255)) >>> 0;
    } else if (op === 'WAIT') {
      word = (0x40000000 | num('cycles', 0, 65535)) >>> 0;
    } else if (op === 'HALT') {
      word = 0x80000000 >>> 0;
    } else if (op === 'WAIT_PIN') {
      word = (0xC0000000 | (num('pin', 0, 7) << 27) | (num('level', 0, 1) << 26) | num('timeout', 0, 65535)) >>> 0;
      const target = raw.on_timeout ?? 'fault';
      if (target === 'fault') {
        args.on_timeout = 'fault';
      } else if (target === 'skip') {
        if (pc + 2 >= length) throw new AssemblyError(line, 'timeout skip destination outside program');
        word = (word | (1 << 25)) >>> 0;
        args.on_timeout = 'skip';
      } else if (target.startsWith('preserve:')) {
        // Optional council_non_abort_waitpin (2'b11) syntax: on_timeout=preserve:label
        const destExpr = target.slice('preserve:'.length);
        const dest = evaluateExpr(destExpr, symbols, line);
        if (dest < 0 || dest >= length) throw new AssemblyError(line, `preserve destination out of range: ${dest}`);
        word = (word | (3 << 24) | (dest << 16)) >>> 0;
        args.on_timeout = `preserve:${dest}`;
      } else {
        const dest = num('on_timeout', 0, length - 1);
        word = (word | (1 << 24) | (dest << 16)) >>> 0;
      }
    } else if (op === 'LOOP') {
      const count = num('count', 0, 255);
      const end = num('end', pc + 2, length - 1);
      const body = end - pc - 1;
      if (body > 31) throw new AssemblyError(line, `LOOP body has ${body} words; max 31`);
      word = (0x60000000 | (body << 24) | count) >>> 0;
    } else {
      const tx = num('tx', 0, 7);
      const rx = num('rx', 0, 7);
      if (tx === rx) throw new AssemblyError(line, 'tx and rx must be different pins');
      const order = choice('order', ['lsb', 'msb']);
      word = (0xA0000000 | (order << 28) | (tx << 25) | (rx << 22)) >>> 0;
      if (op === 'SHIFT_STEP' || op === 'DRIVE') {
        word = (word | choice('drive', ['push_pull', 'open_drain'], 'push_pull')) >>> 0;
        word = (word | (choice('payload', ['TX0', 'TX1'], 'TX0') << 1)) >>> 0;
      }
      if (op === 'SHIFT_BURST') {
        const period = num('period', 2, 65535);
        word = (word | (1 << 21) | (period << 5)) >>> 0;
      } else if (op === 'DRIVE') {
        const mask = num('mask', 0, 255);
        if (mask & ((1 << tx) | (1 << rx))) throw new AssemblyError(line, 'DRIVE mask must exclude tx and rx');
        word = (word | (1 << 19) | (mask << 11) | (num('value', 0, 255) << 3)) >>> 0;
      } else if (op === 'SAMPLE') {
        const delay = num('delay', 0, 65535);
        word = (word | (2 << 19) | (delay << 3)) >>> 0;
      }
    }

    words.push(word);
    instructions.push({
      pc,
      line,
      opcode: op,
      operands: args,
      word,
      hex: word.toString(16).padStart(8, '0'),
      source: text,
    });
  }

  for (const loop of instructions) {
    if (loop.opcode !== 'LOOP' || loop.operands.count === 0) continue;
    for (const child of instructions.slice(loop.pc + 1, loop.operands.end)) {
      if (child.opcode === 'HALT' || child.opcode === 'LOOP' || child.operands.on_timeout === 'skip') {
        throw new AssemblyError(child.line, 'HALT, nested LOOP or legacy timeout skip in a nonzero LOOP body');
      }
    }
  }

  return {
    target: TARGET,
    wordCount: words.length,
    words,
    instructions,
    labels: { ...labels },
    constants: Object.fromEntries(Object.entries(constants).map(([k, v]) => [k, Number(v)])),
    payloads,
    idleInputs,
  };
}

/** Cycle-exact full-chip model of tt_um_khangelani_protocol_emulator (interface 0x22). */
export class Od128Chip {
  constructor(isaVariant = 'v0.1.0', fault = 'NONE') {
    this.isaVariant = isaVariant; // 'v0.1.0' | 'od128-min' | 'council-2b11'
    const resolvedFault = (typeof fault === 'object' && fault !== null)
      ? (fault.fault ?? 'NONE')
      : (fault || 'NONE');
    if (!VALID_FAULTS.has(resolvedFault)) {
      throw new Error(`Unknown RTL fault id: ${resolvedFault}`);
    }
    this.fault = resolvedFault;
    this.resetState();
  }

  resetState() {
    this.sram = new Uint32Array(256);
    this.memoryData = 0;
    this.wordValidLo = 0; // bits 0..31
    this.wordValid = [0, 0, 0, 0]; // 128-bit valid bitmask as 4x32-bit
    this.wordZero = 0;
    this.programLength = 0;
    this.programReady = 0;
    this.programBank = 0;
    this.readAddress = 0;
    this.readLane = 0;
    this.readPresent = 0;

    this.txPayload = 0;
    this.txPayloadAlt = 0;
    this.rxResult = 0;
    this.rxValid = 0;

    this.metastabilityStage = 0;
    this.sampledInputs = 0;

    this.pc = 0;
    this.state = RUN;
    this.waitLeft = 0;
    this.gpioValue = 0;
    this.gpioOe = 0;
    this.waitIsInput = 0;
    this.waitPin = 0;
    this.waitLevel = 0;
    this.waitTimeoutSkip = 0;
    this.waitTimeoutJump = 0;
    this.waitFailurePc = 0;
    this.loopActive = 0;
    this.loopStart = 0;
    this.loopEnd = 0;
    this.loopRemaining = 0;
    this.shiftActive = 0;
    this.shiftBitsDone = 0;
    this.shiftMsbFirst = 0;
    this.shiftTxPin = 0;
    this.shiftRxPin = 0;
    this.shiftTxData = 0;
    this.shiftRxData = 0;
    this.shiftPeriod = 0;
    this.shiftTxSlot = 0;
    this.phaseActive = 0;
    this.phasePrepared = 0;
  }

  _isWordValid(addr) {
    const a = addr & 0x7F;
    return ((this.wordValid[a >>> 5] >>> (a & 31)) & 1) !== 0;
  }

  _setWordValid(arr, addr) {
    const a = addr & 0x7F;
    arr[a >>> 5] = (arr[a >>> 5] | (1 << (a & 31))) >>> 0;
  }

  _currentFetch() {
    let instruction = 0;
    if (this.pc === 0) instruction = this.wordZero;
    else if ((this.pc & 0x80) === 0 && this.readAddress === this.pc && this.readPresent) {
      instruction = this.memoryData;
    }
    const valid = (
      this.programReady !== 0 &&
      this.pc < this.programLength &&
      this.pc < 128 &&
      (this.pc === 0 || this.readAddress === this.pc)
    ) ? 1 : 0;
    return [instruction >>> 0, valid];
  }

  _engineComb(engineRstN, ena) {
    const [instruction, instructionValid] = this._currentFetch();
    const opcode = (instruction >>> 30) & 0x3;
    const setValid = ((instruction >>> 24) & 0x3F) === 0;
    const waitValid = ((instruction >>> 16) & 0x3FFF) === 0;
    const loopBody = (instruction >>> 24) & 0x1F;
    const loopValid = (((instruction >>> 29) & 1) !== 0) && (loopBody !== 0) && (((instruction >>> 8) & 0xFFFF) === 0);
    const loopTargetWide = this.pc + 1 + loopBody;
    const loopTargetValid = (loopTargetWide & 0x100) === 0;
    const haltValid = (instruction & 0x3FFFFFFF) === 0;

    const isMin7 = this.isaVariant === 'od128-min';
    const isCouncil2b11 = this.isaVariant === 'council-2b11';

    const instShiftBurst = isMin7 ? 0 : ((instruction >>> 21) & 1);
    const instShiftPeriod = isMin7 ? 0 : ((instruction >>> 5) & 0xFFFF);
    const shiftManualValid = (!instShiftBurst) && (((instruction >>> 2) & 0x7FFFF) === 0);
    const shiftBurstValid = (instShiftBurst !== 0) && (instShiftPeriod >= 2) && ((instruction & 0x1F) === 0);
    const instTxPin = (instruction >>> 25) & 0x7;
    const instRxPin = (instruction >>> 22) & 0x7;
    const instOrder = (instruction >>> 28) & 1;
    const shiftValid = isMin7 ? false : (
      (((instruction >>> 29) & 1) !== 0) && (instTxPin !== instRxPin) && (shiftManualValid || shiftBurstValid)
    );
    const shiftConfigMatches = (
      instOrder === this.shiftMsbFirst &&
      instTxPin === this.shiftTxPin &&
      instRxPin === this.shiftRxPin &&
      !instShiftBurst
    );
    const selOrder = this.shiftActive ? this.shiftMsbFirst : instOrder;
    const selTxPin = this.shiftActive ? this.shiftTxPin : instTxPin;
    const selRxPin = this.shiftActive ? this.shiftRxPin : instRxPin;
    const serialOpenDrain = (!instShiftBurst && ((instruction & 1) !== 0)) ? 1 : 0;
    const selPayloadAlt = instShiftBurst ? this.shiftTxSlot : ((instruction >>> 1) & 1);
    const selPayload = selPayloadAlt ? this.txPayloadAlt : this.txPayload;
    const flipBitOrder = this.fault === 'M10_SHIFT_BIT_ORDER_FLIP';
    const selTxBit = this.shiftActive
      ? ((this.shiftTxData >>> ((Boolean(this.shiftMsbFirst) !== flipBitOrder) ? 7 : 0)) & 1)
      : ((selPayload >>> ((Boolean(instOrder) !== flipBitOrder) ? 7 : 0)) & 1);
    const selRxBit = (this.sampledInputs >>> selRxPin) & 1;
    const txMask = 1 << selTxPin;
    const rxMask = 1 << selRxPin;
    const rxBase = this.shiftActive ? this.shiftRxData : 0;
    const rxNext = selOrder ? (((rxBase << 1) | selRxBit) & 0xFF) : (((selRxBit << 7) | (rxBase >>> 1)) & 0xFF);

    const bit24 = (instruction >>> 24) & 1;
    const bit25 = (instruction >>> 25) & 1;
    const waitPinValid = isCouncil2b11
      ? (bit24 !== 0 ? true : (((instruction >>> 16) & 0xFF) === 0))
      : (bit24 !== 0 ? (bit25 === 0) : (((instruction >>> 16) & 0xFF) === 0));

    const selectedInput = (this.sampledInputs >>> ((instruction >>> 27) & 0x7)) & 1;
    const latchedInput = (this.sampledInputs >>> this.waitPin) & 1;

    const phaseDriveWord = (((instruction >>> 29) & 1) !== 0) && !instShiftBurst && (((instruction >>> 19) & 3) === 1);
    const phaseSampleWord = (((instruction >>> 29) & 1) !== 0) && !instShiftBurst && (((instruction >>> 19) & 3) === 2);
    const phaseAuxMask = (instruction >>> 11) & 0xFF;
    const phaseAuxValue = (instruction >>> 3) & 0xFF;
    const phaseDelay = (instruction >>> 3) & 0xFFFF;
    const phasePinsValid = instTxPin !== instRxPin;
    const phaseDriveValid = (
      phaseDriveWord &&
      phasePinsValid &&
      ((instruction & 0x4) === 0) &&
      ((phaseAuxMask & (txMask | rxMask)) === 0) &&
      (!this.shiftActive
        ? (!this.phaseActive && !this.phasePrepared)
        : (this.phaseActive !== 0 && !this.phasePrepared && shiftConfigMatches))
    );
    const phaseSampleValid = (
      phaseSampleWord &&
      phasePinsValid &&
      ((instruction & 0x7) === 0) &&
      this.phaseActive !== 0 &&
      this.phasePrepared !== 0 &&
      this.shiftActive !== 0 &&
      shiftConfigMatches
    );

    const shiftResultWrite = (
      engineRstN !== 0 && ena !== 0 && (
        (this.state === RUN && instructionValid !== 0 && opcode === OP_HALT && (
          (shiftValid && !this.phaseActive && this.shiftActive !== 0 && shiftConfigMatches && this.shiftBitsDone === 7) ||
          (phaseSampleValid && phaseDelay === 0 && this.shiftBitsDone === 7)
        )) ||
        (this.state === WAITING && this.waitLeft === 1 && this.shiftActive !== 0 && this.shiftBitsDone === 7 && (
          (this.shiftPeriod >= 2 && !this.phaseActive) ||
          (this.shiftPeriod === 1 && this.phaseActive !== 0 && this.phasePrepared !== 0)
        ))
      )
    ) ? 1 : 0;
    const shiftResultData = engineRstN ? rxNext : 0;

    const serialDriveValue = (selTxBit && !serialOpenDrain) ? txMask : 0;
    const serialDriveOe = this.fault === 'M11_OPEN_DRAIN_OE_BROKEN'
      ? txMask
      : ((!serialOpenDrain || !selTxBit) ? txMask : 0);

    const nxt = {
      gpioOe: this.gpioOe,
      gpioValue: this.gpioValue,
      loopActive: this.loopActive,
      loopEnd: this.loopEnd,
      loopRemaining: this.loopRemaining,
      loopStart: this.loopStart,
      pc: this.pc,
      phaseActive: this.phaseActive,
      phasePrepared: this.phasePrepared,
      shiftActive: this.shiftActive,
      shiftBitsDone: this.shiftBitsDone,
      shiftMsbFirst: this.shiftMsbFirst,
      shiftPeriod: this.shiftPeriod,
      shiftRxData: this.shiftRxData,
      shiftRxPin: this.shiftRxPin,
      shiftTxData: this.shiftTxData,
      shiftTxPin: this.shiftTxPin,
      shiftTxSlot: this.shiftTxSlot,
      state: this.state,
      waitFailurePc: this.waitFailurePc,
      waitIsInput: this.waitIsInput,
      waitLeft: this.waitLeft,
      waitLevel: this.waitLevel,
      waitPin: this.waitPin,
      waitTimeoutJump: this.waitTimeoutJump,
      waitTimeoutSkip: this.waitTimeoutSkip,
    };

    const abortTo = (dest, preserveShift = false) => {
      nxt.pc = dest & 0xFF;
      nxt.state = RUN;
      nxt.waitLeft = 0;
      nxt.waitIsInput = 0;
      nxt.waitTimeoutSkip = 0;
      nxt.waitTimeoutJump = 0;
      nxt.waitFailurePc = 0;
      nxt.loopActive = 0;
      nxt.loopRemaining = 0;
      nxt.loopStart = 0;
      nxt.loopEnd = 0;
      if (!preserveShift) {
        nxt.shiftActive = 0;
        nxt.shiftBitsDone = 0;
        nxt.shiftPeriod = 0;
        nxt.phaseActive = 0;
        nxt.phasePrepared = 0;
      }
    };

    const advancePc = () => {
      if (this.loopActive && ((this.pc + 1) & 0xFF) === this.loopEnd) {
        if (this.loopRemaining > 1) {
          nxt.pc = this.loopStart;
          nxt.loopRemaining = (this.loopRemaining - 1) & 0xFF;
        } else {
          nxt.pc = this.loopEnd;
          nxt.loopRemaining = 0;
          nxt.loopActive = 0;
        }
      } else {
        nxt.pc = (this.pc + 1) & 0xFF;
      }
    };

    const capturePhaseSample = () => {
      nxt.shiftRxData = rxNext;
      nxt.phasePrepared = 0;
      if (this.shiftBitsDone === 7) {
        nxt.shiftActive = 0;
        nxt.shiftBitsDone = 0;
        nxt.phaseActive = 0;
      } else {
        nxt.shiftBitsDone = (this.shiftBitsDone + 1) & 0x7;
      }
      nxt.shiftPeriod = 0;
      nxt.waitLeft = 0;
      advancePc();
      nxt.state = RUN;
    };

    if (!engineRstN) {
      for (const k of Object.keys(nxt)) nxt[k] = 0;
      nxt.state = RUN;
    } else if (ena) {
      if (this.state === HALTED || this.state === FAULTED) {
        // terminal
      } else if (this.state === WAITING) {
        if (this.shiftPeriod === 1) {
          if (!this.phaseActive || !this.phasePrepared || !this.shiftActive) {
            nxt.state = FAULTED;
            nxt.waitLeft = 0;
          } else if (this.waitLeft > 1) {
            nxt.waitLeft = this.waitLeft - 1;
          } else {
            capturePhaseSample();
          }
        } else if (this.shiftPeriod >= 2) {
          if (this.waitLeft > 1) {
            nxt.waitLeft = this.waitLeft - 1;
          } else if (this.shiftActive) {
            nxt.gpioValue = ((this.gpioValue & ~txMask) | (selTxBit ? txMask : 0)) & 0xFF;
            nxt.gpioOe = ((this.gpioOe | txMask) & ~rxMask) & 0xFF;
            nxt.shiftRxData = rxNext;
            nxt.shiftTxData = this.shiftMsbFirst ? ((this.shiftTxData << 1) & 0xFF) : (this.shiftTxData >>> 1);
            if (this.shiftBitsDone === 7) {
              nxt.shiftActive = 0;
              nxt.shiftBitsDone = 0;
              nxt.shiftTxSlot = isMin7 ? 0 : (this.shiftTxSlot ^ 1);
              nxt.waitLeft = (this.shiftPeriod - 1) & 0xFFFF;
            } else {
              nxt.shiftBitsDone = (this.shiftBitsDone + 1) & 0x7;
              nxt.waitLeft = this.shiftPeriod;
            }
          } else {
            nxt.waitLeft = 0;
            nxt.shiftPeriod = 0;
            advancePc();
            nxt.state = RUN;
          }
        } else if (this.waitIsInput && latchedInput === this.waitLevel) {
          nxt.waitLeft = 0;
          advancePc();
          nxt.state = RUN;
          nxt.waitIsInput = 0;
        } else if (this.waitIsInput && this.waitLeft === 1) {
          nxt.waitLeft = 0;
          nxt.waitIsInput = 0;
          if (this.waitTimeoutJump) {
            abortTo(this.waitFailurePc, isCouncil2b11 && this.waitTimeoutSkip !== 0);
          } else if (this.waitTimeoutSkip && !this.loopActive && this.pc <= 253) {
            nxt.pc = (this.pc + 2) & 0xFF;
            nxt.state = RUN;
          } else {
            nxt.state = FAULTED;
          }
        } else if (this.waitLeft > (this.fault === 'M01_WAIT_OFF_BY_ONE' ? 2 : 1)) {
          nxt.waitLeft = this.waitLeft - 1;
        } else {
          nxt.waitLeft = 0;
          advancePc();
          nxt.state = RUN;
        }
      } else {
        // RUN
        if (!instructionValid) {
          nxt.state = FAULTED;
          nxt.waitLeft = 0;
        } else if (opcode === OP_SET) {
          if (!setValid) {
            nxt.state = FAULTED;
            nxt.waitLeft = 0;
          } else {
            const m = (instruction >>> 16) & 0xFF;
            const e = (instruction >>> 8) & 0xFF;
            const v = instruction & 0xFF;
            if (this.fault === 'M04_SET_OE_VAL_SWAP') {
              nxt.gpioValue = ((this.gpioValue & ~m) | (e & m)) & 0xFF;
              nxt.gpioOe = ((this.gpioOe & ~m) | (v & m)) & 0xFF;
            } else {
              nxt.gpioValue = ((this.gpioValue & ~m) | (v & m)) & 0xFF;
              nxt.gpioOe = ((this.gpioOe & ~m) | (e & m)) & 0xFF;
            }
            advancePc();
            nxt.waitLeft = 0;
          }
        } else if (opcode === OP_WAIT) {
          nxt.waitIsInput = 0;
          if ((instruction >>> 29) & 1) {
            if (!loopValid || !loopTargetValid || this.loopActive) {
              nxt.state = FAULTED;
              nxt.waitLeft = 0;
            } else if ((instruction & 0xFF) === 0) {
              nxt.pc = loopTargetWide & 0xFF;
              nxt.waitLeft = 0;
            } else {
              nxt.loopActive = 1;
              nxt.loopStart = (this.pc + 1) & 0xFF;
              nxt.loopEnd = loopTargetWide & 0xFF;
              nxt.loopRemaining = instruction & 0xFF;
              nxt.pc = (this.pc + 1) & 0xFF;
              nxt.waitLeft = 0;
            }
          } else if (!waitValid) {
            nxt.state = FAULTED;
            nxt.waitLeft = 0;
          } else if ((instruction & 0xFFFF) === 0) {
            advancePc();
            nxt.waitLeft = 0;
          } else {
            nxt.state = WAITING;
            nxt.waitLeft = instruction & 0xFFFF;
          }
        } else if (opcode === OP_HALT) {
          nxt.waitIsInput = 0;
          nxt.waitLeft = 0;
          if (!((instruction >>> 29) & 1)) {
            nxt.state = (haltValid && !this.loopActive && !this.shiftActive) ? HALTED : FAULTED;
          } else if (phaseDriveWord) {
            if (!phaseDriveValid) {
              nxt.state = FAULTED;
            } else {
              nxt.gpioValue = (
                (this.gpioValue & ~phaseAuxMask & ~txMask) |
                (phaseAuxValue & phaseAuxMask) |
                serialDriveValue
              ) & 0xFF;
              nxt.gpioOe = (
                ((this.gpioOe | phaseAuxMask) & ~txMask & ~rxMask) |
                serialDriveOe
              ) & 0xFF;
              nxt.phaseActive = 1;
              nxt.phasePrepared = 1;
              nxt.shiftPeriod = 0;
              if (!this.shiftActive) {
                nxt.shiftActive = 1;
                nxt.shiftBitsDone = 0;
                nxt.shiftRxData = 0;
                nxt.shiftMsbFirst = instOrder;
                nxt.shiftTxPin = instTxPin;
                nxt.shiftRxPin = instRxPin;
                nxt.shiftTxData = instOrder ? ((selPayload << 1) & 0xFF) : (selPayload >>> 1);
              } else {
                nxt.shiftTxData = this.shiftMsbFirst ? ((this.shiftTxData << 1) & 0xFF) : (this.shiftTxData >>> 1);
              }
              advancePc();
            }
          } else if (phaseSampleWord) {
            if (!phaseSampleValid) {
              nxt.state = FAULTED;
            } else if (phaseDelay === 0) {
              capturePhaseSample();
            } else {
              nxt.state = WAITING;
              nxt.waitLeft = phaseDelay;
              nxt.shiftPeriod = 1;
            }
          } else if (!shiftValid || this.phaseActive || (this.shiftActive && !shiftConfigMatches)) {
            nxt.state = FAULTED;
          } else {
            nxt.gpioValue = ((this.gpioValue & ~txMask) | serialDriveValue) & 0xFF;
            nxt.gpioOe = ((this.gpioOe & ~txMask & ~rxMask) | serialDriveOe) & 0xFF;
            nxt.shiftRxData = rxNext;
            if (!this.shiftActive) {
              nxt.shiftActive = 1;
              nxt.shiftBitsDone = 1;
              nxt.shiftMsbFirst = instOrder;
              nxt.shiftTxPin = instTxPin;
              nxt.shiftRxPin = instRxPin;
              nxt.shiftPeriod = instShiftBurst ? instShiftPeriod : 0;
              nxt.shiftTxData = instOrder ? ((selPayload << 1) & 0xFF) : (selPayload >>> 1);
            } else {
              nxt.shiftTxData = this.shiftMsbFirst ? ((this.shiftTxData << 1) & 0xFF) : (this.shiftTxData >>> 1);
              if (this.shiftBitsDone === 7) {
                nxt.shiftActive = 0;
                nxt.shiftBitsDone = 0;
              } else {
                nxt.shiftBitsDone = (this.shiftBitsDone + 1) & 0x7;
              }
            }
            if (instShiftBurst) {
              nxt.state = WAITING;
              nxt.waitLeft = instShiftPeriod;
            } else {
              advancePc();
            }
          }
        } else if (opcode === OP_WAIT_PIN) {
          if (!waitPinValid) {
            nxt.state = FAULTED;
            nxt.waitLeft = 0;
          } else if (selectedInput === ((instruction >>> 26) & 1)) {
            advancePc();
            nxt.waitLeft = 0;
          } else if ((instruction & 0xFFFF) === 0) {
            nxt.waitLeft = 0;
            if (bit24) {
              abortTo((instruction >>> 16) & 0xFF, isCouncil2b11 && bit25 !== 0);
            } else if (bit25 && !this.loopActive && this.pc <= 253) {
              nxt.pc = (this.pc + 2) & 0xFF;
              if (this.fault === 'M06_WAIT_PIN_SKIP_CLEARS_SHIFT') {
                nxt.shiftActive = 0;
              }
            } else {
              nxt.state = FAULTED;
            }
          } else {
            nxt.state = WAITING;
            nxt.waitLeft = instruction & 0xFFFF;
            nxt.waitIsInput = 1;
            nxt.waitPin = (instruction >>> 27) & 0x7;
            nxt.waitLevel = (instruction >>> 26) & 1;
            nxt.waitTimeoutSkip = bit25;
            nxt.waitTimeoutJump = bit24;
            nxt.waitFailurePc = (instruction >>> 16) & 0xFF;
          }
        }
      }
    }
    return [nxt, shiftResultWrite, shiftResultData];
  }

  outputs(uiIn = 0) {
    uiIn &= 0xFF;
    const loadMode = (uiIn >>> 7) & 1;
    const loadWrite = (uiIn >>> 6) & 1;
    const loadRegister = (uiIn >>> 5) & 1;
    const addr = uiIn & 0x1F;

    let regRaw = 0;
    if (addr === 1) regRaw = this.txPayload;
    else if (addr === 2) regRaw = this.rxResult;
    else if (addr === 3) regRaw = this.rxValid & 1;
    else if (addr === 4) regRaw = this.txPayloadAlt;

    let regOut = regRaw;
    if (addr === 5) regOut = this.programBank & 0xF;
    else if (addr === 6) regOut = this.pc & 0xFF;
    else if (addr === 7) regOut = 0x22;

    const readWord = this.readPresent ? this.memoryData : 0;
    const progOut = loadRegister ? this.programLength : ((readWord >>> (this.readLane * 8)) & 0xFF);
    const loaderOut = (loadRegister && addr !== 0) ? regOut : progOut;

    const uioOut = loadMode ? loaderOut : this.gpioValue;
    const uioOe = loadMode ? (loadWrite ? 0x00 : 0xFF) : this.gpioOe;
    const runtimeRead = (!loadMode) && (loadWrite !== 0) && (loadRegister !== 0);
    const uoOut = runtimeRead ? regOut : ((this.state << 6) | (this.programReady << 5) | (this.pc & 0x1F));
    return { uoOut: uoOut & 0xFF, uioOut: uioOut & 0xFF, uioOe: uioOe & 0xFF };
  }

  tick({ rstN = 1, ena = 1, uiIn = 0, uioIn = 0 } = {}) {
    rstN = rstN ? 1 : 0;
    ena = ena ? 1 : 0;
    uiIn &= 0xFF;
    uioIn &= 0xFF;

    const loadMode = (uiIn >>> 7) & 1;
    const loadWrite = (uiIn >>> 6) & 1;
    const loadRegister = (uiIn >>> 5) & 1;
    const addr = uiIn & 0x1F;

    const engineRstN = (rstN && this.programReady && !loadMode) ? 1 : 0;
    const programStoreSelected = (loadMode && (!loadRegister || addr === 0 || addr === 5)) ? 1 : 0;
    const dataStoreSelected = (loadMode && loadRegister) ? 1 : 0;
    const loadLength = loadRegister;
    const loadBank = (loadRegister && addr === 5) ? 1 : 0;
    const programAccess = (programStoreSelected && !loadLength && !loadBank) ? 1 : 0;
    const programWrite = (rstN && ena && programAccess && loadWrite) ? 1 : 0;

    const [engNxt, shiftResultWrite, shiftResultData] = this._engineComb(engineRstN, ena);
    const prefetchPc = engNxt.pc;
    const memoryAddress = programAccess ? ((this.programBank << 3) | (addr >>> 2)) : prefetchPc;
    const byteShift = (addr & 3) * 8;
    const byteMask = (0xFF << byteShift) >>> 0;
    const writeMask = this._isWordValid(memoryAddress) ? byteMask : 0xFFFFFFFF;
    const writeData = (uioIn << byteShift) >>> 0;

    const syncMetaNext = rstN ? uioIn : 0;
    const syncSampNext = rstN
      ? (this.fault === 'M26_SYNC_SINGLE_STAGE' ? uioIn : this.metastabilityStage)
      : 0;

    let tx0Next = 0, tx1Next = 0, rxNext = 0, rxvNext = 0;
    if (rstN) {
      tx0Next = this.txPayload;
      tx1Next = this.txPayloadAlt;
      rxNext = this.rxResult;
      rxvNext = this.rxValid;
      if (shiftResultWrite) {
        rxNext = shiftResultData & 0xFF;
        rxvNext = 1;
      }
      if (ena && dataStoreSelected && loadWrite && addr === 1) {
        tx0Next = uioIn;
        rxvNext = 0;
      }
      if (ena && dataStoreSelected && loadWrite && addr === 4) {
        tx1Next = uioIn;
        rxvNext = 0;
      }
    }

    let wvNext = [0, 0, 0, 0];
    let wzNext = 0;
    let plenNext = 0, prdyNext = 0, pbankNext = 0;
    let raddrNext = 0, rlaneNext = 0, rpresNext = 0;
    let mdataNext = this.memoryData;

    if (rstN) {
      if (programWrite) {
        const updated = ((this.sram[memoryAddress] & (~writeMask >>> 0)) | (writeData & writeMask)) >>> 0;
        this.sram[memoryAddress] = updated;
        mdataNext = updated;
      } else {
        mdataNext = this.sram[memoryAddress];
      }
      raddrNext = memoryAddress & 0xFF;
      rlaneNext = addr & 3;
      rpresNext = (programWrite || (memoryAddress < 128 && this._isWordValid(memoryAddress))) ? 1 : 0;
      wvNext = [...this.wordValid];
      wzNext = this.wordZero;
      if (programWrite) {
        this._setWordValid(wvNext, memoryAddress);
        if (memoryAddress === 0) {
          wzNext = ((wzNext & (~byteMask >>> 0)) | writeData) >>> 0;
        }
      }
      plenNext = this.programLength;
      prdyNext = this.programReady;
      pbankNext = this.programBank;
      if (ena && programStoreSelected && loadWrite) {
        if (loadBank) {
          pbankNext = uioIn < 16 ? (uioIn & 0xF) : 0;
          plenNext = 0;
          prdyNext = 0;
        } else if (loadLength) {
          pbankNext = 0;
          if (uioIn >= 1 && uioIn <= 128) {
            plenNext = uioIn;
            prdyNext = 1;
          } else {
            plenNext = 0;
            prdyNext = 0;
          }
        } else {
          prdyNext = 0;
        }
      }
    }

    this.metastabilityStage = syncMetaNext;
    this.sampledInputs = syncSampNext;
    this.txPayload = tx0Next;
    this.txPayloadAlt = tx1Next;
    this.rxResult = rxNext;
    this.rxValid = rxvNext;
    this.memoryData = mdataNext;
    this.wordValid = wvNext;
    this.wordZero = wzNext;
    this.programLength = plenNext;
    this.programReady = prdyNext;
    this.programBank = pbankNext;
    this.readAddress = raddrNext;
    this.readLane = rlaneNext;
    this.readPresent = rpresNext;
    Object.assign(this, engNxt);

    return this.outputs(uiIn);
  }

  /** Execute the exact public-pin bank-write + commit + flush load sequence (interface 0x22). */
  loadWordsPublic(words, { tx0 = 0, tx1 = 0, idleInputs = 0 } = {}) {
    this.resetState();
    this.tick({ rstN: 0, ena: 0, uiIn: 0, uioIn: 0 });
    const bytes = [];
    for (const w of words) {
      bytes.push(w & 0xFF, (w >>> 8) & 0xFF, (w >>> 16) & 0xFF, (w >>> 24) & 0xFF);
    }
    let edges = 1;
    for (let offset = 0; offset < bytes.length; offset++) {
      if (offset % 32 === 0) {
        this.tick({ rstN: 1, ena: 1, uiIn: 0xE5, uioIn: Math.floor(offset / 32) });
        edges++;
      }
      this.tick({ rstN: 1, ena: 1, uiIn: 0xC0 | (offset % 32), uioIn: bytes[offset] });
      edges++;
    }
    this.tick({ rstN: 1, ena: 1, uiIn: 0xE0, uioIn: words.length });
    this.tick({ rstN: 1, ena: 1, uiIn: 0xE1, uioIn: tx0 & 0xFF });
    this.tick({ rstN: 1, ena: 1, uiIn: 0xE4, uioIn: tx1 & 0xFF });
    this.tick({ rstN: 1, ena: 0, uiIn: 0x00, uioIn: idleInputs & 0xFF });
    this.tick({ rstN: 1, ena: 0, uiIn: 0x00, uioIn: idleInputs & 0xFF });
    return edges + 5;
  }

  snapshot() {
    return {
      pc: this.pc,
      state: this.state,
      stateName: STATE_NAMES[this.state],
      uioOut: this.gpioValue,
      uioOe: this.gpioOe,
      sampledInputs: this.sampledInputs,
      tx0: this.txPayload,
      tx1: this.txPayloadAlt,
      rx: this.rxResult,
      rxValid: this.rxValid,
      waitLeft: this.waitLeft,
      waitIsInput: this.waitIsInput,
      loopActive: this.loopActive,
      loopRemaining: this.loopRemaining,
      shiftActive: this.shiftActive,
      shiftBitsDone: this.shiftBitsDone,
      phaseActive: this.phaseActive,
      phasePrepared: this.phasePrepared,
      programLength: this.programLength,
    };
  }
}

/** Run an od128-sram-v1 program (source or assembled image) with optional RTL fault injection. */
export function runProgram(asmSourceOrImage, opts = {}) {
  const image = typeof asmSourceOrImage === 'string' ? assemble(asmSourceOrImage) : asmSourceOrImage;
  const {
    isaVariant = 'v0.1.0',
    fault = 'NONE',
    tx0 = image.payloads.TX0 ?? 0,
    tx1 = image.payloads.TX1 ?? 0,
    idleInputs = image.idleInputs ?? 0,
    maxCycles = 12000,
    uioInTrace = null,
    stimulusFn = null,
    uiInTrace = null,
  } = opts;

  const chip = new Od128Chip(isaVariant, fault);
  const loadEdges = chip.loadWordsPublic(image.words, { tx0, tx1, idleInputs });
  const trace = [];
  let haltEdge = null;
  let faultEdge = null;

  for (let cyc = 0; cyc < maxCycles; cyc++) {
    const uiIn = (uiInTrace && cyc < uiInTrace.length) ? (uiInTrace[cyc] & 0xFF) : 0x00;
    let uioIn;
    if (uioInTrace && cyc < uioInTrace.length) {
      uioIn = uioInTrace[cyc] & 0xFF;
    } else if (typeof stimulusFn === 'function') {
      uioIn = stimulusFn(cyc, chip) & 0xFF;
    } else {
      // Driven pins read back; released pins rest at the declared idle level.
      uioIn = (chip.gpioValue & chip.gpioOe) | (idleInputs & ~chip.gpioOe & 0xFF);
    }

    const prePc = chip.pc;
    const preState = chip.state;
    const out = chip.tick({ rstN: 1, ena: 1, uiIn, uioIn });
    trace.push({
      cycle: cyc,
      pc: prePc,
      nextPc: chip.pc,
      state: preState,
      nextState: chip.state,
      uoOut: out.uoOut,
      uioOut: out.uioOut,
      uioOe: out.uioOe,
      uioIn,
      rx: chip.rxResult,
      rxValid: chip.rxValid,
      waitLeft: chip.waitLeft,
      loopActive: chip.loopActive,
      loopRemaining: chip.loopRemaining,
      shiftActive: chip.shiftActive,
      shiftBitsDone: chip.shiftBitsDone,
    });

    if (chip.state === HALTED) { haltEdge = cyc; break; }
    if (chip.state === FAULTED) { faultEdge = cyc; break; }
  }

  return {
    image,
    isaVariant,
    fault: chip.fault,
    loadEdges,
    cycles: trace.length,
    haltEdge,
    faultEdge,
    terminalState: STATE_NAMES[chip.state],
    finalSnap: chip.snapshot(),
    trace,
  };
}

/**
 * Run BOTH the golden chip (fault='NONE') and a mutated chip (fault=faultId) on identical stimulus,
 * returning { faultId, killed, golden, mutated, firstMismatchCycle, mismatchCount, diffs }.
 */
export function runFaultComparison(asmSource, opts = {}, faultId = 'NONE') {
  const image = typeof asmSource === 'string' ? assemble(asmSource) : asmSource;
  const resolvedFault = faultId || 'NONE';
  if (!VALID_FAULTS.has(resolvedFault)) {
    throw new Error(`Unknown RTL fault id: ${resolvedFault}`);
  }
  const maxDiffs = opts.maxDiffs ?? 256;

  const golden = runProgram(image, { ...opts, fault: 'NONE' });
  const identicalUioIn = opts.uioInTrace ?? golden.trace.map((r) => r.uioIn);
  const mutated = runProgram(image, {
    ...opts,
    fault: resolvedFault,
    uioInTrace: identicalUioIn,
  });

  const gTrace = golden.trace;
  const mTrace = mutated.trace;
  const maxLen = Math.max(gTrace.length, mTrace.length);
  const gLast = gTrace[gTrace.length - 1] ?? null;
  const mLast = mTrace[mTrace.length - 1] ?? null;

  let firstMismatchCycle = null;
  let mismatchCount = 0;
  const diffs = [];

  for (let c = 0; c < maxLen; c++) {
    const gRow = c < gTrace.length ? gTrace[c] : gLast;
    const mRow = c < mTrace.length ? mTrace[c] : mLast;
    const gEnded = c >= gTrace.length;
    const mEnded = c >= mTrace.length;

    const changedFields = [];
    if (!gRow || !mRow) {
      changedFields.push('traceLength');
    } else {
      if (gRow.uoOut !== mRow.uoOut) changedFields.push('uoOut');
      if (gRow.uioOut !== mRow.uioOut) changedFields.push('uioOut');
      if (gRow.uioOe !== mRow.uioOe) changedFields.push('uioOe');
      if (gRow.nextPc !== mRow.nextPc) changedFields.push('pc');
      if (gRow.nextState !== mRow.nextState) changedFields.push('state');
      if (gRow.rx !== mRow.rx) changedFields.push('rx');
      if (gRow.rxValid !== mRow.rxValid) changedFields.push('rxValid');
      if (gEnded !== mEnded && changedFields.length === 0) changedFields.push('traceLength');
    }

    if (changedFields.length > 0) {
      if (firstMismatchCycle === null) firstMismatchCycle = c;
      mismatchCount++;
      if (diffs.length < maxDiffs && gRow && mRow) {
        diffs.push({
          cycle: c,
          changedFields,
          changedUioOutMask: (gRow.uioOut ^ mRow.uioOut) & 0xFF,
          changedUioOeMask: (gRow.uioOe ^ mRow.uioOe) & 0xFF,
          golden: {
            pc: gRow.pc,
            nextPc: gRow.nextPc,
            state: gRow.nextState,
            stateName: STATE_NAMES[gRow.nextState],
            uoOut: gRow.uoOut,
            uioOut: gRow.uioOut,
            uioOe: gRow.uioOe,
            uioIn: gRow.uioIn,
            rx: gRow.rx,
            rxValid: gRow.rxValid,
            shiftActive: gRow.shiftActive,
            waitLeft: gRow.waitLeft,
            ended: gEnded,
          },
          mutated: {
            pc: mRow.pc,
            nextPc: mRow.nextPc,
            state: mRow.nextState,
            stateName: STATE_NAMES[mRow.nextState],
            uoOut: mRow.uoOut,
            uioOut: mRow.uioOut,
            uioOe: mRow.uioOe,
            uioIn: mRow.uioIn,
            rx: mRow.rx,
            rxValid: mRow.rxValid,
            shiftActive: mRow.shiftActive,
            waitLeft: mRow.waitLeft,
            ended: mEnded,
          },
        });
      }
    }
  }

  return {
    faultId: resolvedFault,
    killed: firstMismatchCycle !== null,
    golden,
    mutated,
    firstMismatchCycle,
    mismatchCount,
    diffs,
  };
}
