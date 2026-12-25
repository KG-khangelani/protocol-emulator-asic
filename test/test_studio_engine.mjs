/* SPDX-License-Identifier: Apache-2.0 */
/**
 * Bit-exact cross-verification of site/studio/od128_engine.mjs against Python
 * tools/assembler.py + tools/od128_sim.py (which itself is verified 0-mismatch across
 * 30,053 Icarus/Verilator RTL edges and 9,087 submitted CMOS5L netlist edges in E0073).
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  assemble,
  FAULT_CATALOG,
  Od128Chip,
  HALTED,
  FAULTED,
  runFaultComparison,
  runProgram,
} from '../web/src/studio/od128_engine.mjs';
import { runPeerFaultComparison, runWithPeer } from '../web/src/studio/peers.mjs';

const ROOT = resolve(fileURLToPath(new URL('..', import.meta.url)));
const VENV_PYTHON = resolve(ROOT, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
const PYTHON = process.env.ATLAS_PYTHON ?? (existsSync(VENV_PYTHON) ? VENV_PYTHON : (process.platform === 'win32' ? 'python' : 'python3'));

const REAL_PROGRAMS = [
  'programs/od128-sram-v1/uart_tx.asm',
  'programs/od128-sram-v1/uart_rx.asm',
  'programs/od128-sram-v1/spi_mode0_msb.asm',
  'programs/od128-sram-v1/spi_mode3_lsb.asm',
  'programs/od128-sram-v1/i2c_write_read.asm',
  'programs/od128-sram-v1/i2c_write.asm',
  'experiments/protocol_pack/ws2812b_tx.asm',
  'experiments/protocol_pack/jtag_tap_scan.asm',
  'experiments/protocol_pack/ps2_rx.asm',
  'experiments/manchester/manchester_tx.asm',
  'experiments/manchester/manchester_rx.asm',
  'experiments/v1_protocols/i2s_stereo_tx.asm',
  'experiments/v1_protocols/dmx512_tx.asm',
];

function pyOracle(script, inputObj) {
  const out = execFileSync(PYTHON, ['-c', script], {
    cwd: ROOT,
    input: JSON.stringify(inputObj),
    encoding: 'utf8',
    maxBuffer: 32 * 1024 * 1024,
  });
  return JSON.parse(out);
}

test('JS assembler produces byte-identical 32-bit machine words to tools/assembler.py across all 13 repo programs', () => {
  const pyOut = pyOracle(
    `import json, sys
sys.path.insert(0, '.')
from tools.assembler import assemble
paths = json.loads(sys.stdin.read())
res = {}
for p in paths:
    img = assemble(open(p, encoding='utf-8').read())
    res[p] = {
        'words': [int(inst['word'], 16) for inst in img['instructions']],
        'payloads': img['payloads'],
        'idle': img['idle_inputs'],
    }
print(json.dumps(res))`,
    REAL_PROGRAMS,
  );
  for (const rel of REAL_PROGRAMS) {
    const src = readFileSync(resolve(ROOT, rel), 'utf8');
    const jsImg = assemble(src);
    assert.deepEqual(jsImg.words, pyOut[rel].words, `word mismatch in ${rel}`);
    assert.equal(jsImg.payloads.TX0, pyOut[rel].payloads.TX0, `TX0 mismatch in ${rel}`);
    assert.equal(jsImg.payloads.TX1, pyOut[rel].payloads.TX1, `TX1 mismatch in ${rel}`);
    assert.equal(jsImg.idleInputs, pyOut[rel].idle, `idle mismatch in ${rel}`);
  }
});

test('JS assembler accepts, rejects and encodes edge cases exactly as tools/assembler.py does', () => {
  const T = '.target od128-sram-v1\n';
  const wait = (expr) => `${T}WAIT cycles=${expr}\nHALT`;
  const loop = (body, count = 2) => `${T}LOOP count=${count} end=done\n${body}\ndone: HALT`;
  const rejected = [
    loop('HALT'), loop('LOOP count=0 end=inner\nWAIT cycles=0\ninner: WAIT cycles=0'),
    loop('WAIT_PIN pin=0 level=1 timeout=1 on_timeout=skip\nWAIT cycles=0'),
    wait('constructor'), wait('toString'), wait('__proto__'), `${T}constructor a=1`,
    `${T}.data toString 1\nHALT`, wait('1<<64'), wait('(1<<63)*4>>66'), wait('1<<31'), wait('010'),
    wait('1__0'), wait('5//0'), wait(Array(33).fill('1').join('+')), wait('-1'),
  ];
  const accepted = [
    loop('HALT', 0), loop('WAIT_PIN pin=0 level=1 timeout=1 on_timeout=done'),
    wait('(1<<31)>>31'), wait('(1<<63)>>63'), wait('~(-8//3)'), wait('0xFFFFFFFF&0xFF'), wait('1_0'),
    `${T}.const A (1<<60)+1\nWAIT cycles=A&0xF\nHALT`, `${T}.const constructor 7\nWAIT cycles=constructor\nHALT`,
    `${T}__proto__: WAIT cycles=__proto__\nHALT`, wait(Array(21).fill('1').join('+')),
  ];
  const sources = [...rejected, ...accepted];
  const py = pyOracle(
    `import json, sys
sys.path.insert(0, '.')
from tools.assembler import AssemblyError, assemble
out = []
for source in json.loads(sys.stdin.read()):
    try:
        out.append([int(w, 16) for w in assemble(source)['words']])
    except AssemblyError as error:
        out.append({'line': error.line})
print(json.dumps(out))`,
    sources,
  );
  sources.forEach((source, i) => {
    let js;
    try { js = assemble(source).words; } catch (error) {
      assert.equal(error.name, 'Error', source);
      assert.equal(typeof error.line, 'number', `${source}: ${error}`);
      js = { line: error.line };
    }
    assert.deepEqual(js, py[i], source);
    assert.equal(Array.isArray(js), i >= rejected.length, `unexpected verdict: ${source}`);
  });
});

test('Released pins rest at the declared idle level, as in tools/od128_sim.py --pad-feedback', () => {
  const rel = 'programs/od128-sram-v1/i2c_write.asm';
  const image = assemble(readFileSync(resolve(ROOT, rel), 'utf8'));
  const py = pyOracle(
    `import json, sys
sys.path.insert(0, '.')
from tools.assembler import assemble
from tools.od128_sim import Od128Chip, HALTED, FAULTED
image = assemble(open(json.loads(sys.stdin.read()), encoding='utf-8').read())
chip = Od128Chip()
chip.load_program(image)
cycles = 0
while cycles < 12000 and chip.state not in (HALTED, FAULTED):
    chip.tick(rst_n=1, ena=1, ui_in=0, uio_in=(chip.gpio_value & chip.gpio_oe)
              | (image['idle_inputs'] & ~chip.gpio_oe & 0xFF))
    cycles += 1
print(json.dumps({'cycles': cycles, 'pc': chip.pc, 'state': chip.state, 'rx': chip.rx_result}))`,
    rel,
  );
  assert.equal(py.state, HALTED);
  const { TX0: tx0, TX1: tx1 } = image.payloads;
  for (const run of [runProgram(image), runWithPeer(image, { peerMode: 'generic', tx0, tx1 })]) {
    const last = run.trace.at(-1);
    assert.deepEqual({ cycles: run.trace.length, pc: last.nextPc, state: last.nextState, rx: last.rx }, py);
  }
});

test('JS Od128Chip matches tools/od128_sim.py edge-for-edge across real protocols and randomized stress traces', () => {
  const cases = [
    { rel: 'programs/od128-sram-v1/uart_tx.asm', tx0: 0x55, tx1: 0xAA, cycles: 500, padFb: false },
    { rel: 'programs/od128-sram-v1/spi_mode0_msb.asm', tx0: 0xA5, tx1: 0x3C, cycles: 600, padFb: false },
    { rel: 'programs/od128-sram-v1/i2c_write.asm', tx0: 0xA5, tx1: 0x3C, cycles: 500, padFb: false },
    { rel: 'experiments/protocol_pack/ws2812b_tx.asm', tx0: 0xA5, tx1: 0x3C, cycles: 1200, padFb: false },
    { rel: 'experiments/protocol_pack/jtag_tap_scan.asm', tx0: 0xA5, tx1: 0x3C, cycles: 800, padFb: false },
    { rel: 'experiments/manchester/manchester_tx.asm', tx0: 0xA5, tx1: 0x00, cycles: 650, padFb: true },
  ];

  const pyRes = pyOracle(
    `import json, sys, hashlib
sys.path.insert(0, '.')
from tools.assembler import assemble
from tools.od128_sim import Od128Chip, HALTED, FAULTED
cases = json.loads(sys.stdin.read())
out = []
for c in cases:
    img = assemble(open(c['rel'], encoding='utf-8').read())
    chip = Od128Chip()
    chip.load_program(img, payloads={'TX0': c['tx0'], 'TX1': c['tx1']})
    h = hashlib.sha256()
    edges = 0
    for i in range(c['cycles']):
        uio_in = ((chip.gpio_value & chip.gpio_oe) if c['padFb'] else ((i * 37) & 0xFF))
        o = chip.tick(rst_n=1, ena=1, ui_in=0, uio_in=uio_in)
        h.update(bytes([o['uo_out'], o['uio_out'], o['uio_oe'], chip.pc, chip.state]))
        edges += 1
        if chip.state in (HALTED, FAULTED):
            break
    out.append({'rel': c['rel'], 'edges': edges, 'state': chip.state, 'pc': chip.pc, 'rx': chip.rx_result, 'sha': h.hexdigest()})
print(json.dumps(out))`,
    cases,
  );

  const crypto = globalThis.crypto;
  // Use Node crypto for deterministic sync SHA-256
  return import('node:crypto').then(({ createHash }) => {
    for (let idx = 0; idx < cases.length; idx++) {
      const c = cases[idx];
      const img = assemble(readFileSync(resolve(ROOT, c.rel), 'utf8'));
      const chip = new Od128Chip('v0.1.0');
      chip.loadWordsPublic(img.words, { tx0: c.tx0, tx1: c.tx1, idleInputs: img.idleInputs });
      const h = createHash('sha256');
      let edges = 0;
      for (let i = 0; i < c.cycles; i++) {
        const uioIn = c.padFb ? ((chip.gpioValue & chip.gpioOe) & 0xFF) : ((i * 37) & 0xFF);
        const o = chip.tick({ rstN: 1, ena: 1, uiIn: 0, uioIn });
        h.update(Buffer.from([o.uoOut, o.uioOut, o.uioOe, chip.pc, chip.state]));
        edges++;
        if (chip.state === HALTED || chip.state === FAULTED) break;
      }
      assert.equal(edges, pyRes[idx].edges, `${c.rel} edge count`);
      assert.equal(chip.state, pyRes[idx].state, `${c.rel} terminal state`);
      assert.equal(chip.pc, pyRes[idx].pc, `${c.rel} terminal pc`);
      assert.equal(chip.rxResult, pyRes[idx].rx, `${c.rel} rx_result`);
      assert.equal(h.digest('hex'), pyRes[idx].sha, `${c.rel} edge-by-edge trace digest mismatch!`);
    }
  });
});

test('JS Od128Chip supports ISA variant switching: od128-min faults SHIFT_BURST while council-2b11 preserves shift on timeout jump', () => {
  const uartImg = assemble(readFileSync(resolve(ROOT, 'programs/od128-sram-v1/uart_tx.asm'), 'utf8'));
  const chipMin = new Od128Chip('od128-min');
  chipMin.loadWordsPublic(uartImg.words, { tx0: 0x55, tx1: 0xAA });
  let sawFault = false;
  for (let i = 0; i < 600; i++) {
    chipMin.tick({ rstN: 1, ena: 1, uiIn: 0, uioIn: 0 });
    if (chipMin.state === FAULTED) { sawFault = true; break; }
  }
  assert.equal(sawFault, true, 'od128-min must fault on SHIFT_BURST');

  // Test council_non_abort_waitpin (2'b11) preserves active shift across timeout jump
  const prog2b11 = assemble([
    '.target od128-sram-v1',
    '.data TX0 0xa5',
    'entry:',
    '  DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0',
    '  WAIT_PIN pin=2 level=1 timeout=0 on_timeout=preserve:cont',
    '  HALT',
    'cont:',
    '  SAMPLE tx=0 rx=1 order=msb delay=0',
    '  SET mask=0x01 value=0x00 oe=0x01',
    '  HALT',
  ].join('\n'));
  const chipV0 = new Od128Chip('v0.1.0');
  chipV0.loadWordsPublic(prog2b11.words, { tx0: 0xA5 });
  chipV0.tick({ rstN: 1, ena: 1 });
  chipV0.tick({ rstN: 1, ena: 1 });
  assert.equal(chipV0.state, FAULTED, 'v0.1.0 must fault on WAIT_PIN[25:24]=2b11');

  const chip2b11 = new Od128Chip('council-2b11');
  chip2b11.loadWordsPublic(prog2b11.words, { tx0: 0xA5 });
  chip2b11.tick({ rstN: 1, ena: 1 }); // DRIVE -> shiftActive=1, phaseActive=1
  assert.equal(chip2b11.shiftActive, 1);
  chip2b11.tick({ rstN: 1, ena: 1 }); // WAIT_PIN preserve:cont -> jumps to cont keeping shiftActive=1!
  assert.equal(chip2b11.pc, 3);
  assert.equal(chip2b11.shiftActive, 1);
  assert.equal(chip2b11.phaseActive, 1);
  chip2b11.tick({ rstN: 1, ena: 1 }); // SAMPLE succeeds (bits_done=1, no fault!)
  assert.equal(chip2b11.shiftBitsDone, 1);
});

test('Opt-in E0089 RTL fault injection: fault=NONE is 0-diff across all 13 programs and all 6 faults diverge deterministically', () => {
  assert.equal(FAULT_CATALOG.length, 7, 'Expected NONE + 6 E0089 RTL faults');

  // 1. Verify fault='NONE' produces 0 diffs on every one of the 13 repo programs
  for (const rel of REAL_PROGRAMS) {
    const src = readFileSync(resolve(ROOT, rel), 'utf8');
    const base = runFaultComparison(src, { maxCycles: 400 }, 'NONE');
    assert.equal(base.killed, false, `${rel} fault=NONE must not diverge`);
    assert.equal(base.firstMismatchCycle, null, `${rel} fault=NONE firstMismatchCycle must be null`);
    assert.equal(base.mismatchCount, 0, `${rel} fault=NONE mismatchCount must be 0`);
    assert.equal(base.diffs.length, 0, `${rel} fault=NONE diffs must be empty`);
  }

  // 2. Verify all 6 real E0089 faults diverge deterministically on their matching presets
  const faultChecks = [
    {
      faultId: 'M01_WAIT_OFF_BY_ONE',
      rel: 'experiments/protocol_pack/ws2812b_tx.asm',
      opts: { tx0: 0xA5, tx1: 0x3C, peerMode: 'ws2812b', maxCycles: 4200, clockMhz: 50.0 },
      expectField: 'uoOut',
    },
    {
      faultId: 'M04_SET_OE_VAL_SWAP',
      rel: 'programs/od128-sram-v1/uart_tx.asm',
      opts: { tx0: 0x55, tx1: 0xAA, peerMode: 'uart_tx', maxCycles: 10000, clockMhz: 50.0, peerConfig: { bitClks: 434 } },
      expectField: 'uioOe',
    },
    {
      faultId: 'M06_WAIT_PIN_SKIP_CLEARS_SHIFT',
      rel: 'experiments/manchester/manchester_tx.asm',
      opts: { tx0: 0xA5, tx1: 0x00, peerMode: 'manchester_tx', maxCycles: 900, clockMhz: 50.0 },
      expectField: 'state',
    },
    {
      faultId: 'M10_SHIFT_BIT_ORDER_FLIP',
      rel: 'programs/od128-sram-v1/uart_tx.asm',
      opts: { tx0: 0x55, tx1: 0xAA, peerMode: 'uart_tx', maxCycles: 10000, clockMhz: 50.0, peerConfig: { bitClks: 434 } },
      expectField: 'uioOut',
    },
    {
      faultId: 'M11_OPEN_DRAIN_OE_BROKEN',
      rel: 'programs/od128-sram-v1/i2c_write_read.asm',
      opts: { tx0: 0xA5, tx1: 0x3C, peerMode: 'i2c', maxCycles: 20000, clockMhz: 50.0 },
      expectField: 'uioOe',
    },
    {
      faultId: 'M26_SYNC_SINGLE_STAGE',
      rel: 'programs/od128-sram-v1/i2c_write_read.asm',
      opts: { tx0: 0xA5, tx1: 0x3C, peerMode: 'i2c', maxCycles: 20000, clockMhz: 50.0 },
      expectField: 'pc',
    },
  ];

  for (const fc of faultChecks) {
    const src = readFileSync(resolve(ROOT, fc.rel), 'utf8');
    const r1 = runPeerFaultComparison(src, fc.opts, fc.faultId);
    const r2 = runPeerFaultComparison(src, fc.opts, fc.faultId);
    assert.equal(r1.killed, true, `${fc.faultId} must be killed on ${fc.rel}`);
    assert.ok(r1.firstMismatchCycle !== null && r1.firstMismatchCycle >= 0, `${fc.faultId} needs valid firstMismatchCycle`);
    assert.ok(r1.mismatchCount > 0, `${fc.faultId} mismatchCount must be > 0`);
    assert.ok(r1.diffs.length > 0, `${fc.faultId} diffs must be non-empty`);
    assert.equal(r1.firstMismatchCycle, r2.firstMismatchCycle, `${fc.faultId} must be deterministic`);
    assert.equal(r1.mismatchCount, r2.mismatchCount, `${fc.faultId} mismatchCount must be deterministic`);
    assert.ok(
      r1.diffs[0].changedFields.includes(fc.expectField),
      `${fc.faultId} first diff expected field '${fc.expectField}', got [${r1.diffs[0].changedFields.join(', ')}]`,
    );
  }

  // 3. Direct standalone runFaultComparison check on M06 (no peer helper needed)
  const manSrc = readFileSync(resolve(ROOT, 'experiments/manchester/manchester_tx.asm'), 'utf8');
  const m06Direct = runFaultComparison(manSrc, { tx0: 0xA5, tx1: 0x00, maxCycles: 900 }, 'M06_WAIT_PIN_SKIP_CLEARS_SHIFT');
  assert.equal(m06Direct.killed, true);
  assert.equal(m06Direct.mutated.terminalState, 'FAULTED', 'M06 must fault on subsequent SAMPLE after shiftActive cleared');
  assert.equal(m06Direct.golden.terminalState, 'HALTED');

  // 4. Unknown fault ID fails closed
  assert.throws(() => new Od128Chip('v0.1.0', 'M99_DOES_NOT_EXIST'), /Unknown RTL fault id/);
});
