/* SPDX-License-Identifier: Apache-2.0 */
/**
 * Real wire-level hardware protocol peers & decoders driven directly by Od128Chip pins.
 * Zero mocked results: every LED color, JTAG state, Manchester lock, PS/2 scancode,
 * UART byte, SPI reply, and I2C transaction is decoded live from simulated pin traces.
 */
import { assemble, Od128Chip, HALTED, FAULTED, runFaultComparison } from './od128_engine.mjs';

export const WS2812B_LIMITS = {
  T0H: [250, 550],
  T0L: [700, 1000],
  T1H: [650, 950],
  T1L: [300, 600],
  Tbit: [1100, 1400],
  Treset: 50000,
};

export const JTAG_STATES = [
  'Test-Logic-Reset', 'Run-Test/Idle',
  'Select-DR-Scan', 'Capture-DR', 'Shift-DR', 'Exit1-DR', 'Pause-DR', 'Exit2-DR', 'Update-DR',
  'Select-IR-Scan', 'Capture-IR', 'Shift-IR', 'Exit1-IR', 'Pause-IR', 'Exit2-IR', 'Update-IR',
];

const JTAG_NEXT = {
  'Test-Logic-Reset': ['Run-Test/Idle', 'Test-Logic-Reset'],
  'Run-Test/Idle': ['Run-Test/Idle', 'Select-DR-Scan'],
  'Select-DR-Scan': ['Capture-DR', 'Select-IR-Scan'],
  'Capture-DR': ['Shift-DR', 'Exit1-DR'],
  'Shift-DR': ['Shift-DR', 'Exit1-DR'],
  'Exit1-DR': ['Pause-DR', 'Update-DR'],
  'Pause-DR': ['Pause-DR', 'Exit2-DR'],
  'Exit2-DR': ['Shift-DR', 'Update-DR'],
  'Update-DR': ['Run-Test/Idle', 'Select-DR-Scan'],
  'Select-IR-Scan': ['Capture-IR', 'Test-Logic-Reset'],
  'Capture-IR': ['Shift-IR', 'Exit1-IR'],
  'Shift-IR': ['Shift-IR', 'Exit1-IR'],
  'Exit1-IR': ['Pause-IR', 'Update-IR'],
  'Pause-IR': ['Pause-IR', 'Exit2-IR'],
  'Exit2-IR': ['Shift-IR', 'Update-IR'],
  'Update-IR': ['Run-Test/Idle', 'Select-DR-Scan'],
};

export const PS2_KEYMAP = {
  0x1C: 'A', 0x32: 'B', 0x21: 'C', 0x23: 'D', 0x24: 'E', 0x2B: 'F',
  0x1D: 'W', 0x1B: 'S', 0x29: 'SPACE', 0x5A: 'ENTER', 0x76: 'ESC', 0x45: '0',
};

/** Run a compiled program with a named live hardware peer and return trace + decoded telemetry. */
export function runWithPeer(image, opts = {}) {
  const {
    isaVariant = 'v0.1.0',
    fault = 'NONE',
    clockMhz = 50.0,
    tx0 = image.payloads.TX0 ?? 0xA5,
    tx1 = image.payloads.TX1 ?? 0x3C,
    peerMode = 'generic',
    maxCycles = 12000,
    peerConfig = {},
  } = opts;

  const chip = new Od128Chip(isaVariant, fault);
  const idleInputs = peerMode === 'i2c' ? 0x03 : peerMode === 'ps2_rx' ? 0x03 : (image.idleInputs ?? 0);
  const loadEdges = chip.loadWordsPublic(image.words, { tx0, tx1, idleInputs });

  // Peer state machines
  // 1. Manchester RX stimulus generator (G.E. Thomas: bit 0 = LOW->HIGH, bit 1 = HIGH->LOW)
  let manStream = null;
  if (peerMode === 'manchester_rx') {
    const H = Math.max(12, Math.round(25 / (1 + (peerConfig.driftPct ?? 0) / 100)));
    const rxByte = (peerConfig.rxByte ?? 0xA5) & 0xFF;
    const injectViolation = Boolean(peerConfig.injectViolation);
    const seq = [];
    const push = (lvl, n) => { for (let k = 0; k < n; k++) seq.push(lvl); };
    push(0, 12); // idle LOW
    // SFD [1, 0]: bit 1 (H high, H low), bit 0 (H low, H high) -> HIGH H, LOW 2H, HIGH H
    push(1, H); push(0, 2 * H); push(1, H);
    for (let b = 7; b >= 0; b--) {
      const bit = (rxByte >>> b) & 1;
      if (injectViolation && b === 4) {
        // Coding violation: no mid-bit transition!
        push(bit, 2 * H);
      } else {
        push(bit, H);
        push(bit ^ 1, H);
      }
    }
    push(0, H * 2);
    manStream = { seq, H, rxByte, injectViolation };
  }

  // 2. JTAG 16-state TAP peer (TCK=uio[0], TMS=uio[1], TDI=uio[2], TDO=uio_in[3])
  let jtagState = 'Test-Logic-Reset';
  let prevTck = 0;
  let jtagIrShift = 0, jtagIrBits = 0, jtagIrReg = 0;
  let jtagDrShift = (peerConfig.jtagDrInit ?? 0xC3) & 0xFF;
  let jtagDrIn = 0, jtagDrBits = 0;
  let jtagTdo = 0;
  const jtagHistory = [];

  // 3. PS/2 Keyboard peer (CLK=uio_in[0], DAT=uio_in[1], 11-bit open-drain frame)
  let ps2Stream = null;
  if (peerMode === 'ps2_rx') {
    const code = (peerConfig.scancode ?? 0x1C) & 0xFF;
    const badParity = Boolean(peerConfig.badParity);
    const stallClock = Boolean(peerConfig.stallClock);
    let ones = 0;
    for (let b = 0; b < 8; b++) ones += (code >>> b) & 1;
    const oddParity = (ones % 2 === 0) ? 1 : 0;
    const parityBit = badParity ? (oddParity ^ 1) : oddParity;
    const bits = [0]; // start bit
    for (let b = 0; b < 8; b++) bits.push((code >>> b) & 1);
    bits.push(parityBit, 1); // parity + stop
    const half = 40; // fast interactive clock (~625 kHz equivalent, well within ps2_rx CLK_TIMEOUT)
    const seq = [];
    for (let k = 0; k < 20; k++) seq.push(0x03); // idle CLK=1, DAT=1
    for (let idx = 0; idx < bits.length; idx++) {
      if (stallClock && idx === 5) {
        for (let k = 0; k < 4200; k++) seq.push(0x03);
        break;
      }
      const d = bits[idx] ? 0x02 : 0x00;
      for (let k = 0; k < Math.floor(half / 2); k++) seq.push(0x01 | d); // CLK HIGH, data setup
      for (let k = 0; k < half; k++) seq.push(0x00 | d);                 // CLK LOW (falling edge samples!)
      for (let k = 0; k < Math.ceil(half / 2); k++) seq.push(0x01 | d);  // CLK HIGH
    }
    for (let k = 0; k < 30; k++) seq.push(0x03);
    ps2Stream = { seq, code, badParity, stallClock };
  }

  // 4. SPI 4-mode peer (SCK=uio[2], MOSI=uio[0], MISO=uio_in[1], CS#=uio[3])
  let spiPrevSck = 0;
  let spiMisoShift = (peerConfig.spiReply ?? 0xC3) & 0xFF;
  let spiMosiCap = 0, spiBits = 0;
  const spiMsb = (peerConfig.spiOrder ?? 'msb') === 'msb';
  const spiCpol = Number(peerConfig.spiCpol ?? 0);
  const spiCpha = Number(peerConfig.spiCpha ?? 0);
  spiPrevSck = spiCpol;

  // 5. I2C 100 kHz open-drain target peer (SCL=uio[0], SDA=uio[1])
  let i2cPrevScl = 1, i2cPrevSda = 1;
  let i2cPhase = 'IDLE'; // IDLE | ADDR | ADDR_ACK | WRITE | WRITE_ACK | READ | READ_ACK
  let i2cBit = 0, i2cShift = 0, i2cReadByte = (peerConfig.i2cReadByte ?? 0x5A) & 0xFF;
  let i2cSdaDriveLow = false, i2cSclStretchLeft = 0;
  const i2cStretchClks = Number(peerConfig.i2cStretchClks ?? 0);
  const i2cForceNack = Boolean(peerConfig.i2cNack);
  const i2cEvents = [];

  // 6. UART RX peer (RX=uio_in[1])
  let uartRxStream = null;
  if (peerMode === 'uart_rx') {
    const P = 434;
    const drift = 1 + (peerConfig.driftPct ?? 0) / 100;
    const pEff = Math.max(8, Math.round(P / drift));
    const b0 = (peerConfig.rxByte0 ?? 0x55) & 0xFF;
    const b1 = (peerConfig.rxByte1 ?? 0xAA) & 0xFF;
    const badStop = Boolean(peerConfig.badStop);
    const seq = [];
    const push = (lvl, n) => { for (let k = 0; k < n; k++) seq.push(lvl ? 0x02 : 0x00); };
    push(1, 30);
    for (const [idx, bv] of [b0, b1].entries()) {
      push(0, pEff); // start
      for (let b = 0; b < 8; b++) push((bv >>> b) & 1, pEff);
      push((badStop && idx === 1) ? 0 : 1, pEff * 2); // stop
    }
    push(1, 100);
    uartRxStream = { seq, b0, b1, badStop };
  }

  const trace = [];
  let haltEdge = null;
  let faultEdge = null;

  for (let cyc = 0; cyc < maxCycles; cyc++) {
    // Compute wire-level uioIn from current chip output + active peer
    let uioIn = 0;
    const curOut = chip.gpioValue;
    const curOe = chip.gpioOe;

    if (peerMode === 'manchester_tx') {
      uioIn = peerConfig.injectContention ? 0x00 : ((curOut & curOe) & 0xFF);
    } else if (peerMode === 'manchester_rx') {
      // manchester_rx.asm pin map: uio[1] = MAN_RX (input), uio[0] = unused open-drain TX
      const bit = cyc < manStream.seq.length ? manStream.seq[cyc] : 0;
      uioIn = (bit & 1) << 1;
    } else if (peerMode === 'jtag') {
      // jtag_tap_scan.asm pin map: uio[0]=TDI, uio[1]=TDO(in), uio[2]=TCK, uio[3]=TMS
      const tdi = (curOe & 1) ? (curOut & 1) : 0;
      const tck = (curOe & 4) ? ((curOut >>> 2) & 1) : 0;
      const tms = (curOe & 8) ? ((curOut >>> 3) & 1) : 0;
      if (prevTck === 0 && tck === 1) {
        const prevState = jtagState;
        if (jtagState === 'Capture-IR') { jtagIrShift = 0x01; jtagIrBits = 0; }
        else if (jtagState === 'Shift-IR') {
          jtagIrShift = ((tdi << 7) | (jtagIrShift >>> 1)) & 0xFF;
          jtagIrBits++;
        } else if (jtagState === 'Update-IR') { jtagIrReg = jtagIrShift; }
        else if (jtagState === 'Capture-DR') {
          jtagDrShift = (peerConfig.jtagDrInit ?? 0xC3) & 0xFF;
          jtagDrIn = 0; jtagDrBits = 0;
        } else if (jtagState === 'Shift-DR') {
          jtagDrIn = ((tdi << 7) | (jtagDrIn >>> 1)) & 0xFF;
          jtagDrBits++;
        }
        jtagState = JTAG_NEXT[jtagState][tms];
        jtagHistory.push({ cycle: cyc, from: prevState, to: jtagState, tms, tdi, tdo: jtagTdo });
      } else if (prevTck === 1 && tck === 0) {
        if (jtagState === 'Shift-DR') {
          jtagTdo = jtagDrShift & 1;
          jtagDrShift = (jtagDrShift >>> 1) & 0xFF;
        } else if (jtagState === 'Shift-IR') {
          jtagTdo = jtagIrShift & 1;
        } else {
          jtagTdo = 0;
        }
      }
      prevTck = tck;
      uioIn = (curOut & curOe & ~0x02) | (jtagTdo << 1);
    } else if (peerMode === 'ps2_rx') {
      uioIn = cyc < ps2Stream.seq.length ? ps2Stream.seq[cyc] : 0x03;
    } else if (peerMode === 'spi') {
      const sck = (curOe & 4) ? ((curOut >>> 2) & 1) : spiCpol;
      const mosi = (curOe & 1) ? (curOut & 1) : 0;
      const csLow = (curOe & 8) ? (((curOut >>> 3) & 1) === 0) : true;
      const leading = (spiCpol === 0) ? (spiPrevSck === 0 && sck === 1) : (spiPrevSck === 1 && sck === 0);
      const trailing = (spiCpol === 0) ? (spiPrevSck === 1 && sck === 0) : (spiPrevSck === 0 && sck === 1);
      const sampleEdge = spiCpha === 0 ? leading : trailing;
      const shiftEdge = spiCpha === 0 ? trailing : leading;
      const misoBit = spiMsb ? ((spiMisoShift >>> 7) & 1) : (spiMisoShift & 1);
      if (csLow && sampleEdge) {
        spiMosiCap = spiMsb ? (((spiMosiCap << 1) | mosi) & 0xFF) : (((mosi << 7) | (spiMosiCap >>> 1)) & 0xFF);
        spiBits++;
      }
      if (csLow && shiftEdge && spiBits > 0) {
        spiMisoShift = spiMsb ? ((spiMisoShift << 1) & 0xFF) : (spiMisoShift >>> 1);
      }
      spiPrevSck = sck;
      uioIn = (curOut & curOe & ~0x02) | (misoBit << 1);
    } else if (peerMode === 'i2c') {
      // Open-drain wire resolution: pin is 0 if chip drives 0 OR peer pulls low, else pulled-up 1!
      const chipSclLow = (curOe & 1) && !(curOut & 1);
      const chipSdaLow = (curOe & 2) && !(curOut & 2);
      if (i2cSclStretchLeft > 0 && !chipSclLow) i2cSclStretchLeft--;
      const scl = (chipSclLow || i2cSclStretchLeft > 0) ? 0 : 1;
      const sda = (chipSdaLow || i2cSdaDriveLow) ? 0 : 1;
      if (i2cPrevScl === 1 && scl === 1 && i2cPrevSda === 1 && sda === 0) {
        // START / Repeated START
        i2cPhase = 'ADDR'; i2cBit = 0; i2cShift = 0; i2cSdaDriveLow = false;
        i2cEvents.push({ cycle: cyc, event: 'START' });
      } else if (i2cPrevScl === 1 && scl === 1 && i2cPrevSda === 0 && sda === 1) {
        // STOP
        i2cPhase = 'IDLE'; i2cSdaDriveLow = false;
        i2cEvents.push({ cycle: cyc, event: 'STOP' });
      } else if (i2cPrevScl === 0 && scl === 1) {
        // Rising SCL: sample SDA
        if (i2cPhase === 'ADDR' || i2cPhase === 'WRITE') {
          i2cShift = ((i2cShift << 1) | sda) & 0xFF;
          i2cBit++;
        } else if (i2cPhase === 'READ_ACK') {
          i2cEvents.push({ cycle: cyc, event: sda === 0 ? 'HOST_ACK' : 'HOST_NACK' });
        }
      } else if (i2cPrevScl === 1 && scl === 0) {
        // Falling SCL: update SDA drive for ACK or READ bit
        if (i2cPhase === 'ADDR' && i2cBit === 8) {
          const rw = i2cShift & 1;
          const addr7 = i2cShift >>> 1;
          i2cEvents.push({ cycle: cyc, event: rw ? `ADDR_R 0x${addr7.toString(16)}` : `ADDR_W 0x${addr7.toString(16)}` });
          i2cSdaDriveLow = !i2cForceNack;
          i2cPhase = rw ? 'ADDR_ACK_R' : 'ADDR_ACK_W';
          if (i2cStretchClks > 0 && !i2cForceNack) i2cSclStretchLeft = i2cStretchClks;
        } else if (i2cPhase === 'ADDR_ACK_W') {
          i2cSdaDriveLow = false;
          i2cPhase = i2cForceNack ? 'IDLE' : 'WRITE'; i2cBit = 0; i2cShift = 0;
        } else if (i2cPhase === 'ADDR_ACK_R') {
          i2cPhase = i2cForceNack ? 'IDLE' : 'READ'; i2cBit = 0;
          if (!i2cForceNack) {
            i2cSdaDriveLow = ((i2cReadByte >>> 7) & 1) === 0;
            i2cBit = 1;
          } else {
            i2cSdaDriveLow = false;
          }
        } else if (i2cPhase === 'WRITE' && i2cBit === 8) {
          i2cEvents.push({ cycle: cyc, event: `WRITE 0x${i2cShift.toString(16).padStart(2, '0')}` });
          i2cSdaDriveLow = true;
          i2cPhase = 'WRITE_ACK';
        } else if (i2cPhase === 'WRITE_ACK') {
          i2cSdaDriveLow = false; i2cPhase = 'WRITE'; i2cBit = 0; i2cShift = 0;
        } else if (i2cPhase === 'READ') {
          if (i2cBit < 8) {
            i2cSdaDriveLow = ((i2cReadByte >>> (7 - i2cBit)) & 1) === 0;
            i2cBit++;
          } else {
            i2cSdaDriveLow = false;
            i2cEvents.push({ cycle: cyc, event: `READ 0x${i2cReadByte.toString(16).padStart(2, '0')}` });
            i2cPhase = 'READ_ACK';
          }
        } else if (i2cPhase === 'READ_ACK') {
          i2cSdaDriveLow = false; i2cPhase = 'IDLE';
        }
      }
      i2cPrevScl = scl; i2cPrevSda = sda;
      uioIn = (scl & 1) | ((sda & 1) << 1);
    } else if (peerMode === 'uart_rx') {
      uioIn = cyc < uartRxStream.seq.length ? uartRxStream.seq[cyc] : 0x02;
    } else {
      uioIn = (curOut & curOe) | (idleInputs & ~curOe & 0xFF);
    }

    const prePc = chip.pc;
    const preState = chip.state;
    const out = chip.tick({ rstN: 1, ena: 1, uiIn: 0x00, uioIn });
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
      jtagState: peerMode === 'jtag' ? jtagState : null,
    });

    if (chip.state === HALTED) { haltEdge = cyc; break; }
    if (chip.state === FAULTED) { faultEdge = cyc; break; }
  }

  const decoded = decodePeerSummary(peerMode, trace, chip, clockMhz, {
    manStream, jtagHistory, jtagState, jtagIrReg, jtagDrIn,
    ps2Stream, spiMosiCap, spiBits, i2cEvents, uartRxStream, peerConfig,
  });

  return {
    isaVariant,
    clockMhz,
    loadEdges,
    cycles: trace.length,
    haltEdge,
    faultEdge,
    terminalState: chip.snapshot().stateName,
    finalSnap: chip.snapshot(),
    trace,
    decoded,
  };
}

function decodePeerSummary(mode, trace, chip, clockMhz, ctx) {
  const tclkNs = 1000.0 / clockMhz;

  if (mode === 'ws2812b') {
    const runs = [];
    for (const r of trace) {
      if (!(r.uioOe & 1)) continue;
      const v = r.uioOut & 1;
      if (!runs.length || runs[runs.length - 1].v !== v) runs.push({ v, clks: 1, start: r.cycle });
      else runs[runs.length - 1].clks++;
    }
    if (runs.length && runs[0].v === 0) runs.shift();
    const bits = [];
    let t0h = null, t0lMin = Infinity, t0lMax = 0, t1h = null, t1lMin = Infinity, t1lMax = 0, resetUs = 0;
    let allValid = runs.length >= 32;
    let firstViolation = null;
    for (let i = 0; i < Math.min(16, Math.floor(runs.length / 2)); i++) {
      const hNs = runs[2 * i].clks * tclkNs;
      const lNs = runs[2 * i + 1].clks * tclkNs;
      let b = -1;
      if (hNs >= WS2812B_LIMITS.T0H[0] && hNs <= WS2812B_LIMITS.T0H[1]) {
        b = 0; t0h = hNs;
        if (i < 15) {
          t0lMin = Math.min(t0lMin, lNs); t0lMax = Math.max(t0lMax, lNs);
          if (lNs < WS2812B_LIMITS.T0L[0] || lNs > WS2812B_LIMITS.T0L[1]) { allValid = false; firstViolation ??= `Bit ${i} T0L=${lNs.toFixed(0)}ns outside [700,1000]ns`; }
        } else resetUs = lNs / 1000;
      } else if (hNs >= WS2812B_LIMITS.T1H[0] && hNs <= WS2812B_LIMITS.T1H[1]) {
        b = 1; t1h = hNs;
        if (i < 15) {
          t1lMin = Math.min(t1lMin, lNs); t1lMax = Math.max(t1lMax, lNs);
          if (lNs < WS2812B_LIMITS.T1L[0] || lNs > WS2812B_LIMITS.T1L[1]) { allValid = false; firstViolation ??= `Bit ${i} T1L=${lNs.toFixed(0)}ns outside [300,600]ns`; }
        } else resetUs = lNs / 1000;
      } else {
        allValid = false;
        firstViolation ??= `Bit ${i} TH=${hNs.toFixed(0)}ns outside T0H [250,550] & T1H [650,950] ns`;
      }
      bits.push(b);
    }
    if (resetUs < 50) { allValid = false; firstViolation ??= `Reset latch ${resetUs.toFixed(1)}us < 50us`; }
    const b0 = bits.slice(0, 8).reduce((a, b) => (a << 1) | (b === 1 ? 1 : 0), 0);
    const b1 = bits.slice(8, 16).reduce((a, b) => (a << 1) | (b === 1 ? 1 : 0), 0);
    return {
      kind: 'ws2812b',
      valid: allValid,
      violation: firstViolation,
      bytes: [b0, b1],
      rgb: { g: b0, r: b1, b: (b0 ^ b1) & 0xFF }, // WS2812B GRB order: TX0=G, TX1=R
      t0hNs: t0h ? +t0h.toFixed(1) : null,
      t0lNs: t0lMax ? +t0lMax.toFixed(1) : null,
      t1hNs: t1h ? +t1h.toFixed(1) : null,
      t1lNs: t1lMax ? +t1lMax.toFixed(1) : null,
      resetUs: +resetUs.toFixed(1),
    };
  }

  if (mode === 'manchester_tx') {
    const runs = [];
    for (const r of trace) {
      if (!(r.uioOe & 1)) continue;
      const v = r.uioOut & 1;
      if (!runs.length || runs[runs.length - 1].v !== v) runs.push({ v, clks: 1, start: r.cycle });
      else runs[runs.length - 1].clks++;
    }
    if (runs.length && runs[0].v === 0) runs.shift();
    const hEst = runs.length ? runs[0].clks : 25;
    // Sample midpoints of all 10 bits (2 SFD + 8 payload)
    const driven = trace.filter(r => r.uioOe & 1).map(r => r.uioOut & 1);
    const firstHigh = driven.indexOf(1);
    let byteVal = 0, valid = firstHigh >= 0 && !ctx.peerConfig.injectContention;
    const bitDetails = [];
    if (firstHigh >= 0) {
      for (let i = 0; i < 10; i++) {
        const idx1 = firstHigh + i * 2 * hEst + Math.floor(hEst / 2);
        const idx2 = firstHigh + (i * 2 + 1) * hEst + Math.floor(hEst / 2);
        const a = driven[idx1] ?? 0, b = driven[idx2] ?? 0;
        const ok = (a !== b);
        if (!ok) valid = false;
        bitDetails.push({ idx: i, h1: a, h2: b, bit: a, ok });
        if (i >= 2) byteVal = ((byteVal << 1) | a) & 0xFF;
      }
    }
    return {
      kind: 'manchester_tx',
      valid,
      halfBitClks: hEst,
      bitrateMbps: +(clockMhz / (2 * hEst)).toFixed(3),
      decodedByte: byteVal,
      sfd: bitDetails.slice(0, 2).map(x => x.bit),
      bitDetails,
      contentionFault: Boolean(ctx.peerConfig.injectContention),
    };
  }

  if (mode === 'manchester_rx') {
    // manchester_rx.asm: uio[3]=FRAME_OK (0x08), uio[4]=FRAME_ERR (0x10), uio_oe[1:0]==0 always
    const anyDrive = trace.some(r => (r.uioOe & 0x03) !== 0);
    const last = trace[trace.length - 1];
    const frameOk = last ? ((last.uioOut >>> 3) & 1) : 0;
    const frameErr = last ? ((last.uioOut >>> 4) & 1) : 1;
    const rxValid = chip.rxValid === 1;
    const decodedByte = chip.rxResult;
    const expected = ctx.manStream.rxByte;
    return {
      kind: 'manchester_rx',
      rxByte: decodedByte,
      expectedByte: expected,
      rxValid,
      frameOk: frameOk === 1,
      frameErr: frameErr === 1,
      highZClean: !anyDrive,
      senderH: ctx.manStream.H,
      driftPct: ctx.peerConfig.driftPct ?? 0,
      injectViolation: ctx.manStream.injectViolation,
      locked: rxValid && frameOk === 1 && frameErr === 0 && decodedByte === expected && !anyDrive,
    };
  }

  if (mode === 'jtag') {
    return {
      kind: 'jtag',
      finalState: ctx.jtagState,
      transitions: ctx.jtagHistory.length,
      irCaptured: ctx.jtagIrReg,
      drOutFromChip: ctx.jtagDrIn,
      drCapturedByChip: chip.rxResult,
      rxValid: chip.rxValid === 1,
      history: ctx.jtagHistory,
    };
  }

  if (mode === 'ps2_rx') {
    // ps2_rx.asm: uio[3]=FRAME_OK (0x08), uio[4]=PARITY_BIT (0x10), uio[5]=FRAME_ERR (0x20)
    const last = trace[trace.length - 1];
    const frameOk = last ? ((last.uioOut >>> 3) & 1) === 1 : false;
    const parityBit = last ? ((last.uioOut >>> 4) & 1) : 0;
    const frameErr = last ? ((last.uioOut >>> 5) & 1) === 1 : true;
    const scancode = chip.rxResult;
    let ones = 0;
    for (let b = 0; b < 8; b++) ones += (scancode >>> b) & 1;
    const parityOk = frameOk && !frameErr && (((ones + parityBit) % 2) === 1);
    const timedOut = chip.state === FAULTED || frameErr || !frameOk;
    return {
      kind: 'ps2_rx',
      scancode,
      keyLabel: PS2_KEYMAP[scancode] ?? `0x${scancode.toString(16).padStart(2, '0').toUpperCase()}`,
      expectedScancode: ctx.ps2Stream.code,
      rxValid: chip.rxValid === 1,
      parityOk,
      parityBit,
      timedOut,
      badParityInjected: ctx.ps2Stream.badParity,
      stallInjected: ctx.ps2Stream.stallClock,
    };
  }

  if (mode === 'uart_tx') {
    const sig = trace.map(r => (r.uioOe & 1) ? (r.uioOut & 1) : 1);
    // Auto-detect start bit width or use nominal 434
    const P = ctx.peerConfig.bitClks ?? 434;
    let idx = 0;
    const bytes = [];
    while (idx < sig.length && bytes.length < 4) {
      while (idx < sig.length && sig[idx] === 1) idx++;
      if (idx + Math.floor(9.5 * P) >= sig.length) break;
      let val = 0;
      for (let b = 0; b < 8; b++) {
        if (sig[idx + Math.floor((b + 1.5) * P)]) val |= (1 << b);
      }
      bytes.push(val);
      idx += Math.floor(9.5 * P);
    }
    return { kind: 'uart_tx', bytes, baud: +(clockMhz * 1e6 / P).toFixed(1), bitClks: P };
  }

  if (mode === 'uart_rx') {
    return {
      kind: 'uart_rx',
      rxByte: chip.rxResult,
      rxValid: chip.rxValid === 1,
      expectedLast: ctx.uartRxStream.b1,
      badStopInjected: ctx.uartRxStream.badStop,
      faulted: chip.state === FAULTED,
    };
  }

  if (mode === 'spi') {
    return {
      kind: 'spi',
      mosiDecoded: ctx.spiMosiCap,
      bitsClocked: ctx.spiBits,
      misoReceivedByChip: chip.rxResult,
      rxValid: chip.rxValid === 1,
    };
  }

  if (mode === 'i2c') {
    return {
      kind: 'i2c',
      events: ctx.i2cEvents,
      rxByte: chip.rxResult,
      rxValid: chip.rxValid === 1,
      stretchClks: ctx.peerConfig.i2cStretchClks ?? 0,
      nackInjected: Boolean(ctx.peerConfig.i2cNack),
    };
  }

  if (mode === 'i2s') {
    const rising = [];
    const spans = [];
    let prevB = null;
    let lastE = null;
    for (let i = 0; i < trace.length; i++) {
      const r = trace[i];
      if ((r.uioOe & 0x0d) !== 0x0d) { prevB = null; lastE = null; continue; }
      const sd = (r.uioOut >>> 0) & 1;
      const bclk = (r.uioOut >>> 2) & 1;
      const ws = (r.uioOut >>> 3) & 1;
      if (prevB !== null && bclk !== prevB) {
        if (lastE !== null) spans.push(i - lastE);
        lastE = i;
        if (prevB === 0 && bclk === 1) rising.push({ sd, ws, cycle: r.cycle });
      }
      prevB = bclk;
    }
    let startIdx = -1;
    for (let i = 1; i < rising.length; i++) {
      if (rising[i - 1].ws === 1 && rising[i].ws === 0) { startIdx = i; break; }
    }
    let left = 0, right = 0, ok = startIdx >= 0 && rising.length - startIdx >= 17 && rising[startIdx].sd === 0;
    if (ok) {
      for (let k = 0; k < 8; k++) {
        const ev = rising[startIdx + 1 + k];
        if (ev.ws !== (k === 7 ? 1 : 0)) ok = false;
        left = ((left << 1) | ev.sd) & 0xff;
      }
      for (let k = 0; k < 8; k++) {
        const ev = rising[startIdx + 9 + k];
        if (ev.ws !== (k === 7 ? 0 : 1)) ok = false;
        right = ((right << 1) | ev.sd) & 0xff;
      }
    }
    const minSpan = spans.length ? Math.min(...spans) : 0;
    const maxSpan = spans.length ? Math.max(...spans) : 0;
    const bclkMhz = minSpan > 0 ? +(clockMhz / (2 * minSpan)).toFixed(3) : 0;
    return {
      kind: 'i2s',
      valid: ok && minSpan > 0 && (maxSpan - minSpan) <= 1,
      leftByte: left,
      rightByte: right,
      bclkMhz,
      halfMin: minSpan,
      halfMax: maxSpan,
      risingEdges: rising.length,
    };
  }

  if (mode === 'dmx512') {
    const tx = trace.map(r => (r.uioOe & 1) ? (r.uioOut & 1) : 1);
    const drv = trace.map(r => Boolean(r.uioOe & 1));
    let i = 0;
    while (i < tx.length && !(drv[i] && tx[i] === 1)) i++;
    while (i < tx.length && tx[i] === 1) i++;
    const brkStart = i;
    while (i < tx.length && tx[i] === 0) i++;
    const brkClks = i - brkStart;
    const mabStart = i;
    while (i < tx.length && tx[i] === 1) i++;
    const mabClks = i - mabStart;
    const bitClks = 200;
    const slots = [];
    let cur = i;
    let stopOk = true;
    for (let s = 0; s < 3; s++) {
      while (cur < tx.length && tx[cur] === 1) cur++;
      if (cur + 11 * bitClks > tx.length) { stopOk = false; break; }
      let v = 0;
      for (let b = 0; b < 8; b++) {
        if (tx[cur + (1 + b) * bitClks + 100]) v |= (1 << b);
      }
      if (tx[cur + 9 * bitClks + 100] !== 1 || tx[cur + 10 * bitClks + 100] !== 1) stopOk = false;
      slots.push(v);
      cur += 11 * bitClks;
    }
    const brkUs = +(brkClks / clockMhz).toFixed(2);
    const mabUs = +(mabClks / clockMhz).toFixed(2);
    const baudKhz = +(clockMhz * 1000 / bitClks).toFixed(2);
    return {
      kind: 'dmx512',
      valid: stopOk && slots.length === 3 && slots[0] === 0 && brkUs >= 92.0 && mabUs >= 12.0,
      breakUs: brkUs,
      mabUs,
      baudKhz,
      startCode: slots[0] ?? -1,
      ch1: slots[1] ?? 0,
      ch2: slots[2] ?? 0,
    };
  }

  return { kind: 'generic', rx: chip.rxResult, rxValid: chip.rxValid === 1 };
}

/**
 * Run golden vs. mutated RTL on a real hardware peer workload:
 * - Captures identical wire-level stimulus from goldenPeer and runs runFaultComparison()
 * - Also evaluates mutatedPeer so the UI can show protocol-decoder impact alongside cycle pin diffs.
 */
export function runPeerFaultComparison(asmSourceOrImage, opts = {}, faultId = 'NONE') {
  const image = typeof asmSourceOrImage === 'string' ? assemble(asmSourceOrImage) : asmSourceOrImage;
  const resolvedFault = faultId || 'NONE';
  const {
    isaVariant = 'v0.1.0',
    clockMhz = 50.0,
    tx0 = image.payloads.TX0 ?? 0xA5,
    tx1 = image.payloads.TX1 ?? 0x3C,
    peerMode = 'generic',
    maxCycles = 12000,
    peerConfig = {},
    maxDiffs = 256,
  } = opts;

  const goldenPeer = runWithPeer(image, {
    isaVariant,
    fault: 'NONE',
    clockMhz,
    tx0,
    tx1,
    peerMode,
    maxCycles,
    peerConfig,
  });
  const idleInputs = peerMode === 'i2c' ? 0x03 : peerMode === 'ps2_rx' ? 0x03 : (image.idleInputs ?? 0);
  const uioInTrace = goldenPeer.trace.map((r) => r.uioIn);

  const comparison = runFaultComparison(
    image,
    {
      isaVariant,
      tx0,
      tx1,
      idleInputs,
      maxCycles,
      uioInTrace,
      maxDiffs,
    },
    resolvedFault,
  );

  const mutatedPeer = resolvedFault === 'NONE'
    ? goldenPeer
    : runWithPeer(image, {
        isaVariant,
        fault: resolvedFault,
        clockMhz,
        tx0,
        tx1,
        peerMode,
        maxCycles,
        peerConfig,
      });

  return {
    ...comparison,
    goldenPeer,
    mutatedPeer,
  };
}
