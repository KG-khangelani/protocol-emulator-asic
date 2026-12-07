// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { cssVar, isDarkTheme, parseHexByte, setupCanvasHiDPI } from './canvasUtils';
import { assemble, STATE_NAMES, type AssembledImage } from './od128_engine.mjs';
import { runWithPeer, type SimRunResult } from './peers.mjs';
import type { IsaVariant, PeerConfig, Preset, StudioData } from './types';

interface Props {
  data: StudioData;
  themeKey: string;
  presetId: string;
  onSelectPresetId: (id: string) => void;
  onOpenDvTab?: () => void;
}

const DEFAULT_PEER_CONFIG: PeerConfig = {
  driftPct: 0,
  rxByte: 0xa5,
  injectViolation: false,
  injectContention: false,
  jtagDrInit: 0xc3,
  scancode: 0x1c,
  badParity: false,
  stallClock: false,
  spiReply: 0xc3,
  i2cStretchClks: 0,
  i2cNack: false,
  i2cReadByte: 0x5a,
  rxByte0: 0x55,
  rxByte1: 0xaa,
  badStop: false,
};

const CLOCK_OPTIONS: [string, string][] = [
  ['50.0', '50.00 MHz (TT Flow Target)'],
  ['12.5', '12.50 MHz (FabricFox FPGA)'],
  ['69.42', '69.42 MHz (Slow STA Fmax)'],
  ['89.98', '89.98 MHz (Typ STA Fmax)'],
];

export function LiveLab({ data, themeKey, presetId, onSelectPresetId, onOpenDvTab }: Props) {
  const preset: Preset = useMemo(
    () => data.presets.find((p) => p.id === presetId) ?? data.presets[0],
    [data.presets, presetId],
  );

  const [asmText, setAsmText] = useState(preset.asm);
  const [isaVariant, setIsaVariant] = useState<IsaVariant>(preset.defaultIsa || 'v0.1.0');
  const [clockStr, setClockStr] = useState<string>(() => {
    const match = CLOCK_OPTIONS.find(([v]) => Math.abs(parseFloat(v) - (preset.defaultClockMhz || 50)) < 0.05);
    return match ? match[0] : '50.0';
  });
  const [tx0Str, setTx0Str] = useState(() => (preset.tx0 ?? 0xa5).toString(16).toUpperCase().padStart(2, '0'));
  const [tx1Str, setTx1Str] = useState(() => (preset.tx1 ?? 0x3c).toString(16).toUpperCase().padStart(2, '0'));
  const [peerConfig, setPeerConfig] = useState<PeerConfig>(() => ({
    ...DEFAULT_PEER_CONFIG,
    ...(preset.bitClks ? { bitClks: preset.bitClks } : {}),
  }));

  const [cursor, setCursor] = useState(0);
  const [viewStart, setViewStart] = useState(0);
  const [viewSpan, setViewSpan] = useState(220);
  const [caliperA, setCaliperA] = useState<number | null>(null);
  const [caliperB, setCaliperB] = useState<number | null>(null);

  const draggingRef = useRef(false);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const prevPresetIdRef = useRef<string>(preset.id);

  // Sync editor and defaults when preset changes
  useEffect(() => {
    if (prevPresetIdRef.current === preset.id) return;
    prevPresetIdRef.current = preset.id;
    setAsmText(preset.asm);
    setIsaVariant(preset.defaultIsa || 'v0.1.0');
    const match = CLOCK_OPTIONS.find(([v]) => Math.abs(parseFloat(v) - (preset.defaultClockMhz || 50)) < 0.05);
    setClockStr(match ? match[0] : '50.0');
    setTx0Str((preset.tx0 ?? 0xa5).toString(16).toUpperCase().padStart(2, '0'));
    setTx1Str((preset.tx1 ?? 0x3c).toString(16).toUpperCase().padStart(2, '0'));
    setPeerConfig((prev) => {
      const next: PeerConfig = { ...prev };
      if (preset.bitClks) next.bitClks = preset.bitClks;
      else delete next.bitClks;
      return next;
    });
    setCaliperA(null);
    setCaliperB(null);
  }, [preset]);

  // Assemble + simulate live
  const { image, asmError, sim } = useMemo<{
    image: AssembledImage | null;
    asmError: string | null;
    sim: SimRunResult | null;
  }>(() => {
    try {
      const img = assemble(asmText);
      const clockMhz = parseFloat(clockStr) || 50.0;
      const tx0 = parseHexByte(tx0Str, img.payloads.TX0);
      const tx1 = parseHexByte(tx1Str, img.payloads.TX1);
      const res = runWithPeer(img, {
        isaVariant,
        clockMhz,
        tx0,
        tx1,
        peerMode: preset.peerMode || 'generic',
        maxCycles: preset.maxCycles || 10000,
        peerConfig,
      });
      return { image: img, asmError: null, sim: res };
    } catch (err: unknown) {
      return {
        image: null,
        asmError: err instanceof Error ? err.message : String(err),
        sim: null,
      };
    }
  }, [asmText, isaVariant, clockStr, tx0Str, tx1Str, preset.peerMode, preset.maxCycles, peerConfig]);

  // Reset viewport when preset changes
  useEffect(() => {
    if (!sim) return;
    const maxIdx = Math.max(0, sim.trace.length - 1);
    setCursor(Math.min(maxIdx, 24));
    setViewStart(0);
    setViewSpan(Math.max(30, Math.min(sim.trace.length, 320)));
  }, [preset.id, sim?.trace.length]);

  const maxIdx = Math.max(0, (sim?.trace.length ?? 1) - 1);
  const clampedCursor = Math.max(0, Math.min(maxIdx, cursor));

  const moveCursor = useCallback(
    (idx: number, centerView: boolean) => {
      if (!sim || !sim.trace.length) return;
      const m = sim.trace.length - 1;
      const c = Math.max(0, Math.min(m, idx));
      setCursor(c);
      if (centerView) {
        setViewStart(Math.max(0, Math.min(m - viewSpan + 1, Math.round(c - viewSpan * 0.35))));
      }
    },
    [sim, viewSpan],
  );

  // Waveform HiDPI Canvas draw
  const drawWaveform = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas || !sim) return;
    const { ctx, w, h } = setupCanvasHiDPI(canvas);
    const trace = sim.trace;
    const dark = isDarkTheme();

    ctx.fillStyle = cssVar('--bg');
    ctx.fillRect(0, 0, w, h);
    if (!trace.length) return;

    const labelW = 104;
    const plotW = w - labelW - 12;
    const ribbonH = 26;
    const channels = preset.channels?.length
      ? preset.channels
      : [
          { bit: 0, name: 'uio[0]' },
          { bit: 1, name: 'uio[1]' },
          { bit: 2, name: 'uio[2]' },
          { bit: 3, name: 'uio[3]' },
        ];
    const rowH = Math.min(54, Math.floor((h - ribbonH - 22) / channels.length));
    const start = Math.max(0, Math.floor(viewStart));
    const span = Math.max(8, viewSpan);
    const end = Math.min(trace.length, start + Math.ceil(span));
    const pxPerClk = plotW / span;

    ctx.font = '10.5px ' + cssVar('--mono');
    const tickStep = Math.max(1, Math.pow(10, Math.floor(Math.log10(span / 6))));
    const niceStep = span / tickStep > 12 ? tickStep * 2 : tickStep;

    for (let c = Math.ceil(start / niceStep) * niceStep; c < end; c += niceStep) {
      const x = labelW + (c - start) * pxPerClk;
      ctx.strokeStyle = dark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.07)';
      ctx.beginPath(); ctx.moveTo(x, ribbonH); ctx.lineTo(x, h - 18); ctx.stroke();
      ctx.fillStyle = cssVar('--muted');
      ctx.fillText(`${c}`, x + 2, h - 5);
    }

    // Opcode execution ribbon
    ctx.fillStyle = cssVar('--region');
    ctx.fillRect(0, 0, w, ribbonH);
    ctx.fillStyle = cssVar('--muted');
    ctx.fillText('EXEC PC/OP', 8, 16);
    let runStart = start;
    while (runStart < end) {
      const pc = trace[runStart].pc;
      let runEnd = runStart + 1;
      while (runEnd < end && trace[runEnd].pc === pc) runEnd++;
      const x0 = labelW + (runStart - start) * pxPerClk;
      const x1 = labelW + (runEnd - start) * pxPerClk;
      const bw = x1 - x0;
      const inst = image?.instructions[pc];
      ctx.fillStyle = dark ? '#222634' : '#e4ebf8';
      ctx.fillRect(x0 + 0.5, 3, Math.max(1, bw - 1), ribbonH - 6);
      ctx.strokeStyle = cssVar('--border-strong');
      ctx.strokeRect(x0 + 0.5, 3, Math.max(1, bw - 1), ribbonH - 6);
      if (bw > 28 && inst) {
        ctx.fillStyle = cssVar('--ink');
        ctx.fillText(`${pc}:${inst.opcode.slice(0, 6)}`, x0 + 4, 16);
      }
      runStart = runEnd;
    }

    const colDrive = cssVar('--ok');
    const colIn = cssVar('--engine');
    const colHz = cssVar('--muted');
    channels.forEach((ch, rowIdx) => {
      const yTop = ribbonH + rowIdx * rowH + 6;
      const yBot = yTop + rowH - 14;
      const yMid = (yTop + yBot) / 2;

      ctx.fillStyle = cssVar('--ink');
      ctx.font = 'bold 11.5px ' + cssVar('--mono');
      ctx.fillText(ch.name, 8, yMid + 4);
      ctx.strokeStyle = cssVar('--border');
      ctx.beginPath(); ctx.moveTo(0, yBot + 7); ctx.lineTo(w, yBot + 7); ctx.stroke();

      const mask = 1 << ch.bit;
      let prevY: number | null = null;
      for (let c = start; c < end; c++) {
        const r = trace[c];
        const x0 = labelW + (c - start) * pxPerClk;
        const x1 = labelW + (c + 1 - start) * pxPerClk;
        const driven = (r.uioOe & mask) !== 0;
        const outBit = (r.uioOut & mask) !== 0;
        const inBit = (r.uioIn & mask) !== 0;

        if (driven) {
          const y = outBit ? yTop : yBot;
          if (outBit) {
            ctx.fillStyle = dark ? 'rgba(66,190,101,0.12)' : 'rgba(25,128,56,0.09)';
            ctx.fillRect(x0, yTop, Math.max(1, x1 - x0), yBot - yTop);
          }
          ctx.strokeStyle = colDrive;
          ctx.lineWidth = 2;
          ctx.beginPath();
          if (prevY !== null && prevY !== y) { ctx.moveTo(x0, prevY); ctx.lineTo(x0, y); }
          else ctx.moveTo(x0, y);
          ctx.lineTo(x1, y);
          ctx.stroke();
          prevY = y;
        } else {
          ctx.strokeStyle = colHz;
          ctx.lineWidth = 1;
          ctx.setLineDash([2, 3]);
          ctx.beginPath(); ctx.moveTo(x0, yMid); ctx.lineTo(x1, yMid); ctx.stroke();
          ctx.setLineDash([]);

          const yIn = inBit ? yTop : yBot;
          ctx.strokeStyle = colIn;
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          if (prevY !== null && prevY !== yIn) { ctx.moveTo(x0, prevY); ctx.lineTo(x0, yIn); }
          else ctx.moveTo(x0, yIn);
          ctx.lineTo(x1, yIn);
          ctx.stroke();
          prevY = yIn;
        }
      }
      ctx.lineWidth = 1;
    });

    if (caliperA !== null && caliperB !== null && caliperA !== caliperB) {
      const a = Math.min(caliperA, caliperB);
      const b = Math.max(caliperA, caliperB);
      const xa = labelW + (a - start) * pxPerClk;
      const xb = labelW + (b - start) * pxPerClk;
      ctx.fillStyle = 'rgba(69, 137, 255, 0.16)';
      ctx.fillRect(xa, ribbonH, xb - xa, h - ribbonH - 18);
      ctx.strokeStyle = cssVar('--accent');
      ctx.beginPath();
      ctx.moveTo(xa, ribbonH); ctx.lineTo(xa, h - 18);
      ctx.moveTo(xb, ribbonH); ctx.lineTo(xb, h - 18);
      ctx.stroke();
    }

    if (clampedCursor >= start && clampedCursor <= end) {
      const xc = labelW + (clampedCursor - start) * pxPerClk;
      ctx.strokeStyle = cssVar('--crit');
      ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.moveTo(xc, 0); ctx.lineTo(xc, h - 18); ctx.stroke();
      ctx.lineWidth = 1;
    }
  }, [sim, image, preset.channels, viewStart, viewSpan, caliperA, caliperB, clampedCursor]);

  useEffect(() => {
    const raf = requestAnimationFrame(drawWaveform);
    window.addEventListener('resize', drawWaveform);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', drawWaveform);
    };
  }, [drawWaveform, themeKey]);

  const cycleAtClientX = useCallback(
    (clientX: number) => {
      const canvas = canvasRef.current;
      if (!canvas || !sim) return 0;
      const rect = canvas.getBoundingClientRect();
      const labelW = 104;
      const plotW = Math.max(10, rect.width - labelW - 12);
      const frac = Math.max(0, Math.min(1, (clientX - rect.left - labelW) / plotW));
      return Math.max(0, Math.min(sim.trace.length - 1, Math.round(viewStart + frac * viewSpan)));
    },
    [sim, viewStart, viewSpan],
  );

  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      if (!draggingRef.current) return;
      setCaliperB(cycleAtClientX(e.clientX));
    };
    const onUp = () => {
      draggingRef.current = false;
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, [cycleAtClientX]);

  const activeRow = sim?.trace[clampedCursor];
  const tclkNs = sim ? 1000.0 / sim.clockMhz : 20.0;
  const dtClks = caliperA !== null && caliperB !== null ? Math.abs(caliperB - caliperA) : 0;
  const wordCount = image?.wordCount ?? 0;
  const banks = Math.ceil(wordCount / 8);

  const runBadge = asmError
    ? { cls: 'badge-err', text: 'ASM ERROR' }
    : !sim
      ? { cls: 'badge-neutral', text: 'READY' }
      : sim.terminalState === 'HALTED'
        ? { cls: 'badge-ok', text: `HALTED @ edge ${sim.haltEdge}` }
        : sim.terminalState === 'FAULTED'
          ? { cls: 'badge-err', text: `FAULTED @ edge ${sim.faultEdge}` }
          : { cls: 'badge-warn', text: `${sim.terminalState} (${sim.cycles} clks)` };

  const activeInst = activeRow && image ? image.instructions[activeRow.pc] : null;
  const regCells: [string, string][] = activeRow
    ? [
        ['PC', `${activeRow.pc} (${activeInst ? activeInst.opcode : '—'})`],
        ['STATE', STATE_NAMES[activeRow.nextState] ?? '—'],
        ['UIO_OUT', `0x${activeRow.uioOut.toString(16).padStart(2, '0').toUpperCase()}`],
        ['UIO_OE', `0x${activeRow.uioOe.toString(16).padStart(2, '0').toUpperCase()}`],
        ['UIO_IN', `0x${activeRow.uioIn.toString(16).padStart(2, '0').toUpperCase()}`],
        ['RX0 / V', `0x${activeRow.rx.toString(16).padStart(2, '0').toUpperCase()} (${activeRow.rxValid ? 'VALID' : '—'})`],
        ['SHIFT', activeRow.shiftActive ? `BIT ${activeRow.shiftBitsDone}/7` : 'IDLE'],
        ['LOOP', activeRow.loopActive ? `REM ${activeRow.loopRemaining}` : 'IDLE'],
        ['WAIT', activeRow.waitLeft ? `${activeRow.waitLeft} clks` : '0'],
      ]
    : [];

  return (
    <div>
      <div className="control-bar">
        <div className="field" style={{ minWidth: 255 }}>
          <label htmlFor="preset-select">Qualified / Z3 Firmware Program</label>
          <select id="preset-select" value={preset.id} onChange={(e) => onSelectPresetId(e.target.value)}>
            {data.presets.map((p) => (
              <option key={p.id} value={p.id}>{p.label}</option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor="isa-select">Silicon ISA Variant</label>
          <select
            id="isa-select"
            value={isaVariant}
            onChange={(e) => setIsaVariant(e.target.value as IsaVariant)}
          >
            <option value="v0.1.0">v0.1.0 (9-op Frozen)</option>
            <option value="od128-min">od128-min (7-op Routed)</option>
            <option value="council-2b11">council 2&apos;b11 (SPI Ext)</option>
          </select>
        </div>

        <div className="field">
          <label htmlFor="clock-select">Clock Domain (E0074 STA)</label>
          <select id="clock-select" value={clockStr} onChange={(e) => setClockStr(e.target.value)}>
            {CLOCK_OPTIONS.map(([val, lbl]) => (
              <option key={val} value={val}>{lbl}</option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor="tx0-input">TX0 (Hex)</label>
          <input
            id="tx0-input"
            className="hex-input"
            type="text"
            value={tx0Str}
            maxLength={4}
            onChange={(e) => setTx0Str(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="tx1-input">TX1 (Hex)</label>
          <input
            id="tx1-input"
            className="hex-input"
            type="text"
            value={tx1Str}
            maxLength={4}
            onChange={(e) => setTx1Str(e.target.value)}
          />
        </div>

        <div className="field" style={{ marginLeft: 'auto' }}>
          <label>Execution</label>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
            <button type="button" className="btn" onClick={() => moveCursor(clampedCursor + 1, true)}>
              Step +1
            </button>
            {onOpenDvTab && (
              <button
                type="button"
                className="btn btn-sm"
                title="Open Verification & DV Proof Lab to inject real E0089 RTL faults"
                onClick={onOpenDvTab}
              >
                Inject RTL Bug →
              </button>
            )}
            <span id="run-badge" className={`badge ${runBadge.cls}`}>{runBadge.text}</span>
          </div>
        </div>
      </div>

      <div className="lab-grid">
        {/* Left: Live Assembler + SRAM Meter + Disassembly */}
        <div className="card">
          <div className="card-head">
            <span className="card-title">Live od128-sram-v1 Assembly</span>
            <span className="badge badge-info">{wordCount} / 128 words</span>
          </div>
          <div className="card-body">
            <textarea
              id="asm-editor"
              className="asm-editor"
              spellCheck={false}
              aria-label="od128-sram-v1 assembly source"
              value={asmText}
              onChange={(e) => setAsmText(e.target.value)}
            />
            {asmError && <div className="asm-error">{asmError}</div>}
            <div className="sram-meter">
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11.5 }}>
                <span className="mono">SRAM 256×32 ({wordCount}/128w · {banks}/16 banks)</span>
                <span className="mono">Public load: {sim?.loadEdges ?? 0} clks</span>
              </div>
              <div className="sram-bar-track">
                <div className="sram-bar-fill" style={{ width: `${Math.min(100, (wordCount / 128) * 100).toFixed(1)}%` }} />
              </div>
            </div>
            <div className="listing-wrap" aria-label="Compiled instruction listing">
              {image?.instructions.map((inst) => (
                <div
                  key={inst.pc}
                  className={`listing-row ${inst.pc === activeRow?.pc ? 'active-pc' : ''}`}
                  onClick={() => {
                    const hit = sim?.trace.findIndex((r) => r.pc === inst.pc) ?? -1;
                    if (hit >= 0) moveCursor(hit, true);
                  }}
                >
                  <span className="listing-pc">{String(inst.pc).padStart(3, '0')}</span>
                  <span className="listing-hex">{inst.hex}</span>
                  <span>{inst.source}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Logic Analyzer + Interactive Hardware Peer */}
        <div className="right-stack">
          <div className="card">
            <div className="wave-toolbar">
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <span className="card-title">Cycle-Exact Logic Analyzer</span>
                <span className={`badge ${dtClks > 0 ? 'badge-info' : 'badge-neutral'}`}>
                  {dtClks > 0 && sim
                    ? `Δ = ${dtClks} clks (${(dtClks * tclkNs).toFixed(1)} ns · ${(sim.clockMhz / dtClks).toFixed(3)} MHz)`
                    : 'Drag on waveform to measure Δt'}
                </span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    const maxLen = Math.max(20, sim?.trace.length || 200);
                    const nextSpan = Math.min(maxLen, viewSpan * 1.6);
                    setViewSpan(nextSpan);
                    setViewStart((s) => Math.max(0, Math.min(maxLen - nextSpan, s)));
                  }}
                >
                  − Zoom
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setViewSpan((s) => Math.max(20, s * 0.6))}
                >
                  + Zoom
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    setViewStart(0);
                    setViewSpan(Math.max(20, sim?.trace.length || 200));
                    setCaliperA(null);
                    setCaliperB(null);
                  }}
                >
                  Fit
                </button>
              </div>
            </div>
            <div className="wave-canvas-wrap">
              <canvas
                ref={canvasRef}
                className="wave-canvas"
                onMouseDown={(e) => {
                  const c = cycleAtClientX(e.clientX);
                  draggingRef.current = true;
                  setCaliperA(c);
                  setCaliperB(c);
                  moveCursor(c, false);
                }}
                onWheel={(e) => {
                  e.preventDefault();
                  if (!sim) return;
                  const maxLen = Math.max(16, sim.trace.length);
                  const factor = e.deltaY > 0 ? 1.28 : 0.78;
                  const anchor = cycleAtClientX(e.clientX);
                  const rel = (anchor - viewStart) / viewSpan;
                  const nextSpan = Math.max(20, Math.min(maxLen, viewSpan * factor));
                  setViewSpan(nextSpan);
                  setViewStart(Math.max(0, Math.min(maxLen - nextSpan, anchor - rel * nextSpan)));
                }}
              />
            </div>
            <div className="wave-scroll-row">
              <span className="mono">
                {activeRow && sim
                  ? `Edge ${activeRow.cycle} / ${sim.trace.length - 1} (${(activeRow.cycle * tclkNs).toFixed(1)} ns @ ${sim.clockMhz} MHz)`
                  : 'Edge 0 / 0'}
              </span>
              <input
                type="range"
                min={0}
                max={maxIdx}
                value={clampedCursor}
                aria-label="Cycle cursor scrubber"
                onChange={(e) => moveCursor(Number(e.target.value), true)}
              />
            </div>
            <div className="reg-grid">
              {regCells.map(([k, v]) => (
                <div key={k} className="reg-cell">
                  <div className="reg-label">{k}</div>
                  <div className="reg-val">{v}</div>
                </div>
              ))}
            </div>
          </div>

          <PeerPanel
            sim={sim}
            cursor={clampedCursor}
            peerConfig={peerConfig}
            setPeerConfig={setPeerConfig}
            onSelectClock={setClockStr}
            onSelectPresetId={onSelectPresetId}
          />
        </div>
      </div>
    </div>
  );
}

interface PeerPanelProps {
  sim: SimRunResult | null;
  cursor: number;
  peerConfig: PeerConfig;
  setPeerConfig: React.Dispatch<React.SetStateAction<PeerConfig>>;
  onSelectClock: (clockStr: string) => void;
  onSelectPresetId: (id: string) => void;
}

function PeerPanel({ sim, cursor, peerConfig, setPeerConfig, onSelectClock, onSelectPresetId }: PeerPanelProps) {
  const dec = sim?.decoded;
  if (!dec || !sim) return null;

  if (dec.kind === 'ws2812b') {
    const { r, g, b } = dec.rgb as { r: number; g: number; b: number };
    const ledColor = dec.valid ? `rgb(${r},${g},${b})` : '#3f1d1d';
    const ledGlow = dec.valid ? `0 0 22px rgba(${r},${g},${b},0.75)` : 'none';
    const bars: [string, number | null, number, number][] = [
      ['T0H', dec.t0hNs, 250, 550],
      ['T0L', dec.t0lNs, 700, 1000],
      ['T1H', dec.t1hNs, 650, 950],
      ['T1L', dec.t1lNs, 300, 600],
    ];
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">WS2812B 800 kHz NeoPixel LED Decoder (Worldsemi ±150 ns Spec)</span>
          <span className={`badge ${dec.valid ? 'badge-ok' : 'badge-err'}`}>{dec.valid ? 'TIMING PASS' : 'TIMING VIOLATION'}</span>
        </div>
        <div className="card-body">
          <div className="peer-grid">
            <div>
              <div className="led-preview">
                <div className="led-orb" style={{ background: ledColor, boxShadow: ledGlow }} />
                <div>
                  <div className="mono" style={{ fontWeight: 700 }}>
                    Decoded GRB Bytes: 0x{dec.bytes[0].toString(16).padStart(2, '0').toUpperCase()}, 0x
                    {dec.bytes[1].toString(16).padStart(2, '0').toUpperCase()}
                  </div>
                  <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 3 }}>
                    {dec.valid ? (
                      `Reset latch: ${dec.resetUs} µs (≥ 50 µs) · Clock: ${sim.clockMhz} MHz`
                    ) : (
                      <span style={{ color: 'var(--err)', fontWeight: 600 }}>{dec.violation || 'Pulse width out of spec'}</span>
                    )}
                  </div>
                </div>
              </div>
              <div style={{ marginTop: 10, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                <button type="button" className="btn btn-sm" onClick={() => onSelectClock('12.5')}>
                  Test 50MHz code @ 12.5MHz (breaks!)
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => onSelectPresetId('z3_ws2812b_12p5mhz_fabricfox')}
                >
                  Load Z3 12.5MHz Fix
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => onSelectPresetId('z3_ws2812b_69p42mhz_slow_fmax')}
                >
                  Load Z3 69.42MHz Fmax
                </button>
              </div>
            </div>
            <div className="timing-bars">
              {bars.map(([name, val, lo, hi]) => {
                const ok = val !== null && val >= lo && val <= hi;
                const pct = val !== null ? Math.min(100, Math.max(0, (val / 1200) * 100)) : 0;
                return (
                  <div key={name} className="tbar-row">
                    <span>{name}</span>
                    <div className="tbar-track">
                      <div className="tbar-window" style={{ left: `${(lo / 1200) * 100}%`, width: `${((hi - lo) / 1200) * 100}%` }} />
                      <div className={`tbar-marker ${ok ? '' : 'bad'}`} style={{ left: `${pct}%` }} />
                    </div>
                    <span>{val !== null ? `${val.toFixed(0)} ns` : '—'}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (dec.kind === 'manchester_rx') {
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">Self-Clocking Manchester Per-Bit CDR Lab (Single-Wire Hi-Z RX)</span>
          <span className={`badge ${dec.locked ? 'badge-ok' : 'badge-err'}`}>
            {dec.locked
              ? `CDR LOCKED · RX=0x${dec.rxByte.toString(16).padStart(2, '0').toUpperCase()}`
              : dec.frameErr
                ? 'FRAME_ERR TRIPPED'
                : 'UNLOCKED'}
          </span>
        </div>
        <div className="card-body">
          <div className="peer-controls">
            <div className="field">
              <label htmlFor="man-drift">
                Sender Clock Drift: <strong>{dec.driftPct >= 0 ? '+' : ''}{dec.driftPct}%</strong> (H={dec.senderH} clks)
              </label>
              <input
                id="man-drift"
                type="range"
                min={-25}
                max={25}
                step={1}
                value={peerConfig.driftPct}
                style={{ width: 220 }}
                onChange={(e) => setPeerConfig((p) => ({ ...p, driftPct: Number(e.target.value) }))}
              />
            </div>
            <div className="field">
              <label htmlFor="man-rxbyte">Injected Byte (Hex)</label>
              <input
                id="man-rxbyte"
                className="hex-input"
                type="text"
                defaultValue={peerConfig.rxByte.toString(16).toUpperCase().padStart(2, '0')}
                onBlur={(e) => setPeerConfig((p) => ({ ...p, rxByte: parseHexByte(e.target.value, 0xa5) }))}
              />
            </div>
            <label className="layer-item" style={{ marginTop: 12 }}>
              <input
                type="checkbox"
                checked={peerConfig.injectViolation}
                onChange={(e) => setPeerConfig((p) => ({ ...p, injectViolation: e.target.checked }))}
              />
              Inject Mid-Frame Coding Violation
            </label>
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', fontSize: 12.5 }} className="mono">
            <span className={`badge ${dec.highZClean ? 'badge-ok' : 'badge-err'}`}>
              OE[1:0]==0: {dec.highZClean ? 'CLEAN Hi-Z' : 'CONTENTION'}
            </span>
            <span className={`badge ${dec.frameErr ? 'badge-err' : 'badge-ok'}`}>
              FRAME_ERR (uio[4]): {dec.frameErr ? '1 (REJECTED)' : '0 (VALID)'}
            </span>
            <span className="badge badge-info">
              RX0 = 0x{dec.rxByte.toString(16).padStart(2, '0').toUpperCase()} (expected 0x
              {dec.expectedByte.toString(16).padStart(2, '0').toUpperCase()})
            </span>
            <span className="badge badge-neutral">Qualified lock range: −13.8% (H=29) to +19.0% (H=21)</span>
          </div>
        </div>
      </div>
    );
  }

  if (dec.kind === 'manchester_tx') {
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">G.E. Thomas Self-Clocking Manchester TX (0-Clock Skew Pad Self-Sense)</span>
          <span className={`badge ${dec.valid ? 'badge-ok' : 'badge-err'}`}>
            {dec.valid
              ? `0-SKEW · ${dec.bitrateMbps} Mbit/s · 0x${dec.decodedByte.toString(16).padStart(2, '0').toUpperCase()}`
              : 'CODING / CONTENTION FAULT'}
          </span>
        </div>
        <div className="card-body">
          <div className="peer-controls">
            <label className="layer-item">
              <input
                type="checkbox"
                checked={peerConfig.injectContention}
                onChange={(e) => setPeerConfig((p) => ({ ...p, injectContention: e.target.checked }))}
              />
              Inject External Pad Contention (Force uio_in[0]=0)
            </label>
            <span className="badge badge-info">
              Half-bit H = {dec.halfBitClks} clks ({((dec.halfBitClks * 1000) / sim.clockMhz).toFixed(1)} ns)
            </span>
            <span className="badge badge-neutral">SFD: [{dec.sfd.join(', ')}]</span>
          </div>
          <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap', fontFamily: 'var(--mono)', fontSize: 11.5 }}>
            {dec.bitDetails.map((b: { idx: number; bit: number; h1: number; h2: number; ok: boolean }) => (
              <div
                key={b.idx}
                style={{
                  padding: '4px 7px',
                  borderRadius: 5,
                  border: '1px solid var(--border)',
                  background: b.ok ? 'var(--ok-soft)' : 'var(--err-soft)',
                }}
              >
                {b.idx < 2 ? 'SFD' : `B${9 - b.idx}`}: <strong>{b.bit}</strong> ({b.h1}→{b.h2})
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  }

  if (dec.kind === 'jtag') {
    const curJtag = sim.trace[cursor]?.jtagState || dec.finalState;
    const visited = new Set<string>(['Test-Logic-Reset', ...dec.history.map((h: { to: string }) => h.to)]);
    const coords: Record<string, [number, number]> = {
      'Test-Logic-Reset': [60, 26], 'Run-Test/Idle': [60, 72],
      'Select-DR-Scan': [190, 26], 'Capture-DR': [190, 68], 'Shift-DR': [190, 108],
      'Exit1-DR': [190, 148], 'Pause-DR': [295, 148], 'Exit2-DR': [295, 108], 'Update-DR': [190, 192],
      'Select-IR-Scan': [430, 26], 'Capture-IR': [430, 68], 'Shift-IR': [430, 108],
      'Exit1-IR': [430, 148], 'Pause-IR': [535, 148], 'Exit2-IR': [535, 108], 'Update-IR': [430, 192],
    };
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">IEEE 1149.1 JTAG 16-State TAP Controller (Live FSM Traversal)</span>
          <span className={`badge ${dec.rxValid ? 'badge-ok' : 'badge-warn'}`}>
            IR=0x{dec.irCaptured.toString(16).padStart(2, '0').toUpperCase()} · Chip RX0=0x
            {dec.drCapturedByChip.toString(16).padStart(2, '0').toUpperCase()} · {dec.transitions} TCK edges
          </span>
        </div>
        <div className="card-body">
          <div className="peer-controls">
            <div className="field">
              <label htmlFor="jtag-dr-in">Target TDO / DR Byte (Hex)</label>
              <input
                id="jtag-dr-in"
                className="hex-input"
                type="text"
                defaultValue={peerConfig.jtagDrInit.toString(16).toUpperCase().padStart(2, '0')}
                onBlur={(e) => setPeerConfig((p) => ({ ...p, jtagDrInit: parseHexByte(e.target.value, 0xc3) }))}
              />
            </div>
            <span className="badge badge-info">Cursor TAP State: {curJtag}</span>
            <span className="badge badge-neutral">
              Visited {visited.size}/16 states · TDI→DR=0x{dec.drOutFromChip.toString(16).padStart(2, '0').toUpperCase()}
            </span>
          </div>
          <svg className="jtag-svg" viewBox="0 0 600 218" role="img" aria-label="IEEE 1149.1 16-state JTAG TAP controller diagram">
            {Object.entries(coords).map(([st, [x, y]]) => {
              const cls = st === curJtag ? 'jtag-node current' : visited.has(st) ? 'jtag-node visited' : 'jtag-node';
              return (
                <g key={st} className={cls} transform={`translate(${x - 47},${y - 13})`}>
                  <rect width={94} height={26} />
                  <text x={47} y={13}>{st.replace('-Scan', '')}</text>
                </g>
              );
            })}
          </svg>
        </div>
      </div>
    );
  }

  if (dec.kind === 'ps2_rx') {
    const keys: [number, string][] = [
      [0x76, 'ESC'], [0x1d, 'W'], [0x1c, 'A'], [0x1b, 'S'], [0x23, 'D'], [0x29, 'SPACE'], [0x5a, 'ENTER'],
    ];
    const ok = !dec.timedOut && dec.parityOk && dec.scancode === dec.expectedScancode;
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">PS/2 Open-Drain Keyboard Scancode Peer (11-bit Odd Parity + Watchdog)</span>
          <span className={`badge ${ok ? 'badge-ok' : 'badge-err'}`}>
            {dec.timedOut
              ? 'CLK WATCHDOG ABORT'
              : dec.parityOk
                ? `KEY ${dec.keyLabel} (0x${dec.scancode.toString(16).padStart(2, '0').toUpperCase()})`
                : 'ODD PARITY FAIL'}
          </span>
        </div>
        <div className="card-body">
          <div className="peer-controls">
            <div className="kbd-grid">
              {keys.map(([code, lbl]) => (
                <button
                  key={code}
                  type="button"
                  className={`key-cap ${code === dec.expectedScancode ? 'active' : ''}`}
                  onClick={() => setPeerConfig((p) => ({ ...p, scancode: code }))}
                >
                  {lbl} (0x{code.toString(16).toUpperCase()})
                </button>
              ))}
            </div>
          </div>
          <div className="peer-controls">
            <label className="layer-item">
              <input
                type="checkbox"
                checked={peerConfig.badParity}
                onChange={(e) => setPeerConfig((p) => ({ ...p, badParity: e.target.checked }))}
              />
              Inject Parity Bit Error
            </label>
            <label className="layer-item">
              <input
                type="checkbox"
                checked={peerConfig.stallClock}
                onChange={(e) => setPeerConfig((p) => ({ ...p, stallClock: e.target.checked }))}
              />
              Stall PS2_CLK (Test 4,000-clk Watchdog)
            </label>
            <span className={`badge ${dec.parityOk ? 'badge-ok' : 'badge-err'}`}>
              ODD PARITY (uio[4]={dec.parityBit}): {dec.parityOk ? 'VALID' : 'ERROR'}
            </span>
          </div>
        </div>
      </div>
    );
  }

  if (dec.kind === 'i2c') {
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">I²C 100 kHz Open-Drain Target Peer (Clock Stretching &amp; NACK Faults)</span>
          <span className={`badge ${dec.rxValid && !dec.nackInjected ? 'badge-ok' : 'badge-warn'}`}>
            {dec.rxValid
              ? `RX0 = 0x${dec.rxByte.toString(16).padStart(2, '0').toUpperCase()}`
              : dec.nackInjected
                ? 'ADDRESS NACK CLEANUP'
                : 'NO RX'}
          </span>
        </div>
        <div className="card-body">
          <div className="peer-controls">
            <div className="field">
              <label htmlFor="i2c-stretch">Target Clock Stretch: <strong>{dec.stretchClks} clks</strong></label>
              <input
                id="i2c-stretch"
                type="range"
                min={0}
                max={600}
                step={20}
                value={peerConfig.i2cStretchClks}
                style={{ width: 180 }}
                onChange={(e) => setPeerConfig((p) => ({ ...p, i2cStretchClks: Number(e.target.value) }))}
              />
            </div>
            <div className="field">
              <label htmlFor="i2c-rbyte">Target Read Byte</label>
              <input
                id="i2c-rbyte"
                className="hex-input"
                type="text"
                defaultValue={peerConfig.i2cReadByte.toString(16).toUpperCase().padStart(2, '0')}
                onBlur={(e) => setPeerConfig((p) => ({ ...p, i2cReadByte: parseHexByte(e.target.value, 0x5a) }))}
              />
            </div>
            <label className="layer-item" style={{ marginTop: 12 }}>
              <input
                type="checkbox"
                checked={peerConfig.i2cNack}
                onChange={(e) => setPeerConfig((p) => ({ ...p, i2cNack: e.target.checked }))}
              />
              Inject Address NACK
            </label>
          </div>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }} className="mono">
            {dec.events.length ? (
              dec.events.map((ev: { cycle: number; event: string }, i: number) => (
                <span key={i} className="badge badge-neutral">@{ev.cycle}: {ev.event}</span>
              ))
            ) : (
              <span style={{ color: 'var(--muted)' }}>No bus events decoded</span>
            )}
          </div>
        </div>
      </div>
    );
  }

  if (dec.kind === 'spi') {
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">SPI Target Peer (Full-Duplex MOSI/MISO)</span>
          <span className={`badge ${dec.rxValid ? 'badge-ok' : 'badge-warn'}`}>
            MOSI=0x{dec.mosiDecoded.toString(16).padStart(2, '0').toUpperCase()} · RX0=0x
            {dec.misoReceivedByChip.toString(16).padStart(2, '0').toUpperCase()}
          </span>
        </div>
        <div className="card-body">
          <div className="peer-controls">
            <div className="field">
              <label htmlFor="spi-reply">Target MISO Reply Byte (Hex)</label>
              <input
                id="spi-reply"
                className="hex-input"
                type="text"
                defaultValue={peerConfig.spiReply.toString(16).toUpperCase().padStart(2, '0')}
                onBlur={(e) => setPeerConfig((p) => ({ ...p, spiReply: parseHexByte(e.target.value, 0xc3) }))}
              />
            </div>
            <span className="badge badge-info">Clocked {dec.bitsClocked} bits</span>
          </div>
        </div>
      </div>
    );
  }

  if (dec.kind === 'uart_tx') {
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">UART 8N1 Independent Wire Decoder</span>
          <span className={`badge ${dec.bytes.length ? 'badge-ok' : 'badge-warn'}`}>
            {dec.bytes.length
              ? `Decoded: ${dec.bytes.map((b: number) => '0x' + b.toString(16).padStart(2, '0').toUpperCase()).join(', ')}`
              : 'NO FRAME'}
          </span>
        </div>
        <div className="card-body">
          <div className="mono" style={{ fontSize: 12.5 }}>
            Effective baud rate: <strong>{dec.baud} baud</strong> (period = {dec.bitClks} clocks @ {sim.clockMhz} MHz)
          </div>
        </div>
      </div>
    );
  }

  if (dec.kind === 'uart_rx') {
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">UART 8N1 Frame Injector (2-Byte Batch + Stop-Bit Fault)</span>
          <span className={`badge ${!dec.faulted && dec.rxValid ? 'badge-ok' : 'badge-err'}`}>
            {dec.faulted ? 'FRAMING FAULT' : `RX0 = 0x${dec.rxByte.toString(16).padStart(2, '0').toUpperCase()}`}
          </span>
        </div>
        <div className="card-body">
          <div className="peer-controls">
            <label className="layer-item">
              <input
                type="checkbox"
                checked={peerConfig.badStop}
                onChange={(e) => setPeerConfig((p) => ({ ...p, badStop: e.target.checked }))}
              />
              Inject Framing Fault (Bad Stop Bit)
            </label>
            <span className="badge badge-info">
              Injected batch: 0x{peerConfig.rxByte0.toString(16).toUpperCase()}, 0x
              {peerConfig.rxByte1.toString(16).toUpperCase()}
            </span>
          </div>
        </div>
      </div>
    );
  }

  if (dec.kind === 'i2s') {
    const lPct = ((dec.leftByte / 255) * 100).toFixed(1);
    const rPct = ((dec.rightByte / 255) * 100).toFixed(1);
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">Philips I²S Stereo Digital Audio DAC Peer (1-BCLK MSB Delay · E0082)</span>
          <span className={`badge ${dec.valid ? 'badge-ok' : 'badge-err'}`}>
            {dec.valid
              ? `I²S LOCKED · L=0x${dec.leftByte.toString(16).padStart(2, '0').toUpperCase()} · R=0x${dec.rightByte.toString(16).padStart(2, '0').toUpperCase()}`
              : 'I²S FRAMING ERROR'}
          </span>
        </div>
        <div className="card-body">
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }} className="mono">
            <div className="reg-cell">
              <div className="reg-label">Left PCM (WS=0 · TX0)</div>
              <div className="reg-val">0x{dec.leftByte.toString(16).padStart(2, '0').toUpperCase()} ({dec.leftByte}/255)</div>
              <div className="sram-bar-track" style={{ marginTop: 6 }}>
                <div className="sram-bar-fill" style={{ width: `${lPct}%`, background: 'var(--accent)' }} />
              </div>
            </div>
            <div className="reg-cell">
              <div className="reg-label">Right PCM (WS=1 · TX1)</div>
              <div className="reg-val">0x{dec.rightByte.toString(16).padStart(2, '0').toUpperCase()} ({dec.rightByte}/255)</div>
              <div className="sram-bar-track" style={{ marginTop: 6 }}>
                <div className="sram-bar-fill" style={{ width: `${rPct}%`, background: 'var(--sram)' }} />
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 10 }} className="mono">
            <span className="badge badge-info">BCLK {dec.bclkMhz.toFixed(3)} MHz</span>
            <span className="badge badge-ok">Half-Period: {dec.halfMin}..{dec.halfMax} clks (0 jitter)</span>
            <span className="badge badge-neutral">{dec.risingEdges} rising BCLK edges · Philips 1-BCLK offset ✓</span>
          </div>
        </div>
      </div>
    );
  }

  if (dec.kind === 'dmx512') {
    const c1Pct = ((dec.ch1 / 255) * 100).toFixed(1);
    const c2Pct = ((dec.ch2 / 255) * 100).toFixed(1);
    return (
      <div className="card">
        <div className="card-head">
          <span className="card-title">ANSI E1.11 DMX512-A Stage Dimmer Fixture Peer (250 kbaud 8N2 · E0082)</span>
          <span className={`badge ${dec.valid ? 'badge-ok' : 'badge-err'}`}>
            {dec.valid
              ? `DMX512 VALID · SC=0x00 · CH1=${dec.ch1} · CH2=${dec.ch2}`
              : 'DMX512 TIMING VIOLATION'}
          </span>
        </div>
        <div className="card-body">
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }} className="mono">
            <div className="reg-cell">
              <div className="reg-label">Slot 1 Warm Dimmer (TX0)</div>
              <div className="reg-val">0x{dec.ch1.toString(16).padStart(2, '0').toUpperCase()} ({c1Pct}%)</div>
              <div className="sram-bar-track" style={{ marginTop: 6 }}>
                <div className="sram-bar-fill" style={{ width: `${c1Pct}%`, background: '#f59e0b' }} />
              </div>
            </div>
            <div className="reg-cell">
              <div className="reg-label">Slot 2 Cool Dimmer (TX1)</div>
              <div className="reg-val">0x{dec.ch2.toString(16).padStart(2, '0').toUpperCase()} ({c2Pct}%)</div>
              <div className="sram-bar-track" style={{ marginTop: 6 }}>
                <div className="sram-bar-fill" style={{ width: `${c2Pct}%`, background: '#38bdf8' }} />
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 10 }} className="mono">
            <span className={`badge ${dec.breakUs >= 92 ? 'badge-ok' : 'badge-err'}`}>BREAK {dec.breakUs} µs (≥ 92 µs)</span>
            <span className={`badge ${dec.mabUs >= 12 ? 'badge-ok' : 'badge-err'}`}>MAB {dec.mabUs} µs (≥ 12 µs)</span>
            <span className="badge badge-info">{dec.baudKhz} kbaud 8N2</span>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="card">
      <div className="card-head">
        <span className="card-title">Generic Pin Monitor</span>
        <span className="badge badge-neutral">RX0=0x{(dec.rx ?? 0).toString(16).padStart(2, '0').toUpperCase()}</span>
      </div>
      <div className="card-body" style={{ fontSize: 12.5, color: 'var(--muted)' }}>
        Edit assembly above and inspect every pin transition on the logic analyzer.
      </div>
    </div>
  );
}
