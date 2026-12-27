// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { cssVar, isDarkTheme, setupCanvasHiDPI } from '../canvasUtils';
import {
  FAULT_CATALOG,
  type FaultCatalogEntry,
  type FaultId,
} from '../od128_engine.mjs';
import { runPeerFaultComparison, type PeerFaultComparisonResult } from '../peers.mjs';
import type { CoverageMetricStat, Preset, StudioData } from '../types';

interface Props {
  data: StudioData;
  themeKey: string;
}

type ModuleFilter =
  | 'all'
  | 'src/m1_engine.v'
  | 'src/m1_program_store.v'
  | 'src/m1_data_store.v'
  | 'src/m1_input_sync.v'
  | 'src/project.v';

type ComplementarityFilter = 'all' | 'formal_only' | 'sim_only' | 'fuzzer_blind' | 'live_injectable';

const PLAYGROUND_PRESET_IDS: readonly string[] = [
  'uart_tx_115200',
  'spi_mode0_msb',
  'i2c_write_read',
  'manchester_tx_1m',
  'ws2812b_50mhz',
  'manchester_rx_cdr',
  'jtag_tap_scan',
  'ps2_rx',
  'uart_rx_115200',
  'i2s_stereo_audio',
  'dmx512_stage_lighting',
];

const MODULE_ORDER: readonly Exclude<ModuleFilter, 'all'>[] = [
  'src/m1_engine.v',
  'src/m1_program_store.v',
  'src/m1_data_store.v',
  'src/m1_input_sync.v',
  'src/project.v',
];

function hex2(v: number): string {
  return `0x${(v & 0xff).toString(16).toUpperCase().padStart(2, '0')}`;
}

function shortMod(mod: string): string {
  return mod.replace(/^src\//, '');
}

function formatPeerOutcome(peerMode: string, dec: Record<string, unknown>, terminalState: string): string {
  if (peerMode === 'uart_tx') {
    const bytes = Array.isArray(dec.bytes) ? (dec.bytes as number[]).map(hex2).join(', ') : '—';
    return `${terminalState} · TX [${bytes || 'none'}]`;
  }
  if (peerMode === 'spi') {
    return `${terminalState} · MOSI=${hex2(Number(dec.mosiDecoded ?? 0))} · MISO=${hex2(Number(dec.misoReceivedByChip ?? 0))} (${dec.bitsClocked ?? 0}b)`;
  }
  if (peerMode === 'i2c') {
    const evCount = Array.isArray(dec.events) ? dec.events.length : 0;
    return `${terminalState} · ${evCount} bus events · RX=${hex2(Number(dec.rxByte ?? 0))} (${dec.rxValid ? 'VALID' : '—'})`;
  }
  if (peerMode === 'manchester_tx') {
    return `${terminalState} · ${dec.valid ? `0-SKEW ${hex2(Number(dec.decodedByte ?? 0))}` : 'CODING FAULT'}`;
  }
  if (peerMode === 'manchester_rx') {
    return `${terminalState} · ${dec.locked ? `CDR LOCKED ${hex2(Number(dec.rxByte ?? 0))}` : dec.frameErr ? 'FRAME_ERR' : 'UNLOCKED'} · ${dec.highZClean ? 'Hi-Z OK' : 'OE CONTENTION'}`;
  }
  if (peerMode === 'ws2812b') {
    const bytes = Array.isArray(dec.bytes) ? (dec.bytes as number[]).map(hex2).join(',') : '—';
    return `${terminalState} · ${dec.valid ? `TIMING PASS [${bytes}]` : `VIOLATION (${String(dec.violation ?? 'pulse')})`}`;
  }
  if (peerMode === 'jtag') {
    return `${terminalState} · IR=${hex2(Number(dec.irCaptured ?? 0))} · DR=${hex2(Number(dec.drCapturedByChip ?? 0))} (${dec.transitions ?? 0} edges)`;
  }
  if (peerMode === 'ps2_rx') {
    return `${terminalState} · Key=${String(dec.keyLabel ?? '—')} · ${dec.parityOk ? 'PARITY OK' : 'PARITY/TIMEOUT ERR'}`;
  }
  if (peerMode === 'uart_rx') {
    return `${terminalState} · RX=${hex2(Number(dec.rxByte ?? 0))} (${dec.rxValid ? 'VALID' : '—'})`;
  }
  if (peerMode === 'i2s') {
    return `${terminalState} · ${dec.valid ? `L=${hex2(Number(dec.leftByte ?? 0))} R=${hex2(Number(dec.rightByte ?? 0))}` : 'FRAME ERR'}`;
  }
  if (peerMode === 'dmx512') {
    return `${terminalState} · ${dec.valid ? `CH1=${dec.ch1} CH2=${dec.ch2}` : 'DMX ERR'}`;
  }
  return terminalState;
}

function BitDiffStrip({ value, xorMask }: { value: number; xorMask: number }) {
  return (
    <span className="dv-bit-strip" aria-hidden="true">
      {[7, 6, 5, 4, 3, 2, 1, 0].map((b) => {
        const bit = (value >>> b) & 1;
        const diff = ((xorMask >>> b) & 1) !== 0;
        return (
          <span key={b} className={diff ? 'dv-bit-diff' : 'dv-bit-same'}>
            {bit}
          </span>
        );
      })}
    </span>
  );
}

function CovBarCell({ stat }: { stat: CoverageMetricStat }) {
  if (stat.total === 0 || stat.pct === null) {
    return <span className="mono" style={{ color: 'var(--muted)', fontSize: 11.5 }}>N/A (0 proc)</span>;
  }
  const pct = stat.pct;
  const color = pct >= 99.99 ? 'var(--ok)' : pct >= 95.0 ? 'var(--accent)' : 'var(--warn)';
  return (
    <div className="dv-cov-cell">
      <div className="dv-cov-top">
        <strong style={{ color }}>{pct.toFixed(2)}%</strong>
        <span style={{ color: 'var(--muted)' }}>
          {stat.covered}/{stat.total}
        </span>
      </div>
      <div className="dv-cov-track">
        <div className="dv-cov-fill" style={{ width: `${Math.min(100, pct)}%`, background: color }} />
      </div>
    </div>
  );
}

export function VerificationDVView({ data, themeKey }: Props) {
  const dv = data.dv_verification;
  const playgroundPresets = useMemo<Preset[]>(() => {
    const byId = new Map(data.presets.map((p) => [p.id, p]));
    const ordered = PLAYGROUND_PRESET_IDS.map((id) => byId.get(id)).filter((p): p is Preset => Boolean(p));
    return ordered.length > 0 ? ordered : data.presets;
  }, [data.presets]);

  const [presetId, setPresetId] = useState<string>(() => playgroundPresets[0]?.id ?? 'uart_tx_115200');
  const [faultId, setFaultId] = useState<FaultId>('NONE');
  const [selectedDiffIdx, setSelectedDiffIdx] = useState<number>(0);
  const [viewStart, setViewStart] = useState<number>(0);
  const [viewSpan, setViewSpan] = useState<number>(120);
  const [cursorCycle, setCursorCycle] = useState<number>(0);

  const [modFilter, setModFilter] = useState<ModuleFilter>('all');
  const [compFilter, setCompFilter] = useState<ComplementarityFilter>('all');

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const playgroundRef = useRef<HTMLDivElement | null>(null);

  const preset = useMemo<Preset>(
    () => playgroundPresets.find((p) => p.id === presetId) ?? playgroundPresets[0],
    [playgroundPresets, presetId],
  );

  const faultMeta = useMemo<FaultCatalogEntry>(
    () => FAULT_CATALOG.find((f) => f.id === faultId) ?? FAULT_CATALOG[0],
    [faultId],
  );

  const comparison = useMemo<PeerFaultComparisonResult>(() => {
    return runPeerFaultComparison(
      preset.asm,
      {
        isaVariant: preset.defaultIsa || 'v0.1.0',
        clockMhz: preset.defaultClockMhz || 50.0,
        tx0: preset.tx0,
        tx1: preset.tx1,
        peerMode: preset.peerMode || 'generic',
        maxCycles: preset.maxCycles || 12000,
        peerConfig: preset.bitClks ? { bitClks: preset.bitClks } : {},
        maxDiffs: 256,
      },
      faultId,
    );
  }, [preset, faultId]);

  const maxTraceLen = Math.max(comparison.golden.trace.length, comparison.mutated.trace.length, 1);

  // Center dual-trace viewport around first mismatch (or start on golden baseline)
  useEffect(() => {
    setSelectedDiffIdx(0);
    if (comparison.firstMismatchCycle !== null) {
      const span = Math.min(maxTraceLen, 120);
      const start = Math.max(0, Math.min(maxTraceLen - span, comparison.firstMismatchCycle - Math.floor(span * 0.25)));
      setViewSpan(Math.max(24, span));
      setViewStart(start);
      setCursorCycle(comparison.firstMismatchCycle);
    } else {
      setViewStart(0);
      setViewSpan(Math.max(24, Math.min(maxTraceLen, 160)));
      setCursorCycle(0);
    }
  }, [preset.id, faultId, comparison.firstMismatchCycle, maxTraceLen]);

  const activeDiff = comparison.diffs[selectedDiffIdx] ?? comparison.diffs[0] ?? null;

  const focusCycle = useCallback(
    (cyc: number) => {
      const clamped = Math.max(0, Math.min(maxTraceLen - 1, cyc));
      setCursorCycle(clamped);
      const half = Math.floor(viewSpan * 0.35);
      setViewStart(Math.max(0, Math.min(Math.max(0, maxTraceLen - viewSpan), clamped - half)));
    },
    [maxTraceLen, viewSpan],
  );

  // Dual-Trace Pin Diff HiDPI Canvas
  const drawDiffCanvas = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const { ctx, w, h } = setupCanvasHiDPI(canvas);
    const dark = isDarkTheme();

    ctx.fillStyle = cssVar('--bg');
    ctx.fillRect(0, 0, w, h);

    const gTrace = comparison.golden.trace;
    const mTrace = comparison.mutated.trace;
    if (!gTrace.length && !mTrace.length) return;

    const labelW = 122;
    const plotW = Math.max(20, w - labelW - 14);
    const topBandH = 24;
    const bottomAxisH = 20;
    const channels = (preset.channels?.length
      ? preset.channels
      : [
          { bit: 0, name: 'uio[0]' },
          { bit: 1, name: 'uio[1]' },
        ]
    ).slice(0, 4);

    const availH = Math.max(60, h - topBandH - bottomAxisH);
    const rowH = availH / channels.length;

    const start = Math.max(0, Math.floor(viewStart));
    const span = Math.max(12, viewSpan);
    const end = Math.min(maxTraceLen, start + Math.ceil(span));
    const pxPerClk = plotW / span;

    // Header bar
    ctx.fillStyle = cssVar('--region');
    ctx.fillRect(0, 0, w, topBandH);
    ctx.fillStyle = cssVar('--muted');
    ctx.font = 'bold 10.5px ' + cssVar('--mono');
    ctx.fillText('PIN / RAIL', 8, 15);
    ctx.fillText('TOP = GOLDEN v1.0.0   ·   BOTTOM = MUTATED RTL', labelW + 6, 15);

    // Grid ticks
    ctx.font = '10px ' + cssVar('--mono');
    const tickStep = Math.max(1, Math.pow(10, Math.floor(Math.log10(span / 6))));
    const niceStep = span / tickStep > 12 ? tickStep * 2 : tickStep;
    for (let c = Math.ceil(start / niceStep) * niceStep; c < end; c += niceStep) {
      const x = labelW + (c - start) * pxPerClk;
      ctx.strokeStyle = dark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.07)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, topBandH);
      ctx.lineTo(x, h - bottomAxisH);
      ctx.stroke();
      ctx.fillStyle = cssVar('--muted');
      ctx.fillText(`${c}`, x + 2, h - 5);
    }

    // Mismatch shaded columns
    const gLast = gTrace[gTrace.length - 1];
    const mLast = mTrace[mTrace.length - 1];
    for (let c = start; c < end; c++) {
      const gr = c < gTrace.length ? gTrace[c] : gLast;
      const mr = c < mTrace.length ? mTrace[c] : mLast;
      const differs =
        !gr ||
        !mr ||
        gr.uoOut !== mr.uoOut ||
        gr.uioOut !== mr.uioOut ||
        gr.uioOe !== mr.uioOe ||
        gr.nextPc !== mr.nextPc ||
        gr.nextState !== mr.nextState ||
        gr.rx !== mr.rx ||
        gr.rxValid !== mr.rxValid;
      if (differs) {
        const x0 = labelW + (c - start) * pxPerClk;
        ctx.fillStyle = dark ? 'rgba(255, 107, 114, 0.16)' : 'rgba(218, 30, 40, 0.12)';
        ctx.fillRect(x0, topBandH, Math.max(1.5, pxPerClk), h - topBandH - bottomAxisH);
      }
    }

    const colGold = cssVar('--ok');
    const colMutOk = cssVar('--accent');
    const colMutDiff = cssVar('--err');
    const colHz = cssVar('--muted');

    channels.forEach((ch, rowIdx) => {
      const yRow = topBandH + rowIdx * rowH;
      const pad = Math.min(8, rowH * 0.12);
      const railGap = Math.min(8, rowH * 0.12);
      const railH = Math.max(10, (rowH - pad * 2 - railGap) / 2);

      const gTop = yRow + pad;
      const gBot = gTop + railH;
      const gMid = (gTop + gBot) / 2;
      const mTop = gBot + railGap;
      const mBot = mTop + railH;
      const mMid = (mTop + mBot) / 2;

      // Labels
      ctx.fillStyle = cssVar('--ink');
      ctx.font = 'bold 11px ' + cssVar('--mono');
      ctx.fillText(ch.name, 8, gMid + 4);
      ctx.fillStyle = cssVar('--ok');
      ctx.font = '9.5px ' + cssVar('--mono');
      ctx.fillText('G', labelW - 14, gMid + 3);
      ctx.fillStyle = comparison.killed ? cssVar('--err') : cssVar('--accent');
      ctx.fillText('M', labelW - 14, mMid + 3);

      // Row divider
      ctx.strokeStyle = cssVar('--border');
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, yRow + rowH);
      ctx.lineTo(w, yRow + rowH);
      ctx.stroke();

      const mask = 1 << ch.bit;

      // Draw Golden rail (top)
      let prevGY: number | null = null;
      for (let c = start; c < end; c++) {
        const gr = c < gTrace.length ? gTrace[c] : gLast;
        if (!gr) continue;
        const x0 = labelW + (c - start) * pxPerClk;
        const x1 = labelW + (c + 1 - start) * pxPerClk;
        const driven = (gr.uioOe & mask) !== 0;
        const bit = driven ? (gr.uioOut & mask) !== 0 : (gr.uioIn & mask) !== 0;
        const y = bit ? gTop : gBot;
        if (driven) {
          ctx.strokeStyle = colGold;
          ctx.lineWidth = 1.9;
          ctx.setLineDash([]);
        } else {
          ctx.strokeStyle = colHz;
          ctx.lineWidth = 1.2;
          ctx.setLineDash([2, 2]);
        }
        ctx.beginPath();
        if (prevGY !== null && prevGY !== y) {
          ctx.moveTo(x0, prevGY);
          ctx.lineTo(x0, y);
        } else {
          ctx.moveTo(x0, y);
        }
        ctx.lineTo(x1, y);
        ctx.stroke();
        prevGY = y;
      }
      ctx.setLineDash([]);

      // Draw Mutated rail (bottom)
      let prevMY: number | null = null;
      for (let c = start; c < end; c++) {
        const gr = c < gTrace.length ? gTrace[c] : gLast;
        const mr = c < mTrace.length ? mTrace[c] : mLast;
        if (!mr) continue;
        const x0 = labelW + (c - start) * pxPerClk;
        const x1 = labelW + (c + 1 - start) * pxPerClk;
        const driven = (mr.uioOe & mask) !== 0;
        const bit = driven ? (mr.uioOut & mask) !== 0 : (mr.uioIn & mask) !== 0;
        const gDriven = gr ? (gr.uioOe & mask) !== 0 : false;
        const gBit = gr ? (gDriven ? (gr.uioOut & mask) !== 0 : (gr.uioIn & mask) !== 0) : false;
        const pinDiff = driven !== gDriven || bit !== gBit;
        const y = bit ? mTop : mBot;

        if (pinDiff) {
          ctx.strokeStyle = colMutDiff;
          ctx.lineWidth = 2.3;
          ctx.setLineDash(driven ? [] : [3, 2]);
        } else if (driven) {
          ctx.strokeStyle = colMutOk;
          ctx.lineWidth = 1.8;
          ctx.setLineDash([]);
        } else {
          ctx.strokeStyle = colHz;
          ctx.lineWidth = 1.2;
          ctx.setLineDash([2, 2]);
        }
        ctx.beginPath();
        if (prevMY !== null && prevMY !== y) {
          ctx.moveTo(x0, prevMY);
          ctx.lineTo(x0, y);
        } else {
          ctx.moveTo(x0, y);
        }
        ctx.lineTo(x1, y);
        ctx.stroke();
        prevMY = y;
      }
      ctx.setLineDash([]);
      ctx.lineWidth = 1;
      // Avoid unused warning for midpoints if needed
      void gMid;
      void mMid;
    });

    // First mismatch marker line + tag
    if (comparison.firstMismatchCycle !== null) {
      const fc = comparison.firstMismatchCycle;
      if (fc >= start && fc <= end) {
        const xf = labelW + (fc - start) * pxPerClk;
        ctx.strokeStyle = cssVar('--err');
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(xf, topBandH);
        ctx.lineTo(xf, h - bottomAxisH);
        ctx.stroke();

        const tag = `1ST KILL @ #${fc}`;
        ctx.font = 'bold 10px ' + cssVar('--mono');
        const tw = ctx.measureText(tag).width + 10;
        const tx = xf + tw + 6 > w ? Math.max(labelW + 2, xf - tw - 4) : xf + 4;
        ctx.fillStyle = cssVar('--err');
        ctx.fillRect(tx, topBandH + 3, tw, 15);
        ctx.fillStyle = '#ffffff';
        ctx.fillText(tag, tx + 5, topBandH + 13.5);
      }
    }

    // Active cursor marker
    if (cursorCycle >= start && cursorCycle <= end && cursorCycle !== comparison.firstMismatchCycle) {
      const xc = labelW + (cursorCycle - start) * pxPerClk;
      ctx.strokeStyle = cssVar('--clock');
      ctx.lineWidth = 1.4;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(xc, topBandH);
      ctx.lineTo(xc, h - bottomAxisH);
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }, [comparison, preset.channels, viewStart, viewSpan, maxTraceLen, cursorCycle]);

  useEffect(() => {
    const raf = requestAnimationFrame(drawDiffCanvas);
    window.addEventListener('resize', drawDiffCanvas);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', drawDiffCanvas);
    };
  }, [drawDiffCanvas, themeKey]);

  const handleCanvasClick = (clientX: number) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const labelW = 122;
    const plotW = Math.max(10, rect.width - labelW - 14);
    const frac = Math.max(0, Math.min(1, (clientX - rect.left - labelW) / plotW));
    const cyc = Math.max(0, Math.min(maxTraceLen - 1, Math.round(viewStart + frac * viewSpan)));
    setCursorCycle(cyc);
    const diffIdx = comparison.diffs.findIndex((d) => d.cycle === cyc);
    if (diffIdx >= 0) setSelectedDiffIdx(diffIdx);
  };

  const handleInjectFromMatrix = (targetFaultId: FaultId) => {
    const meta = FAULT_CATALOG.find((f) => f.id === targetFaultId);
    setFaultId(targetFaultId);
    if (meta && playgroundPresets.some((p) => p.id === meta.recommendedPresetId)) {
      setPresetId(meta.recommendedPresetId);
    }
    playgroundRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  if (!dv) {
    return (
      <div className="card">
        <div className="card-body mono">
          DV verification dataset (<code>dv_verification</code> from E0089/E0090) not found in studio_data.json.
        </div>
      </div>
    );
  }

  const { mutation_matrix: mm, verilator_coverage: vc, functional_covergroups: fc, formal_summary: fs } = dv;

  const filteredMutants = mm.mutants.filter((m) => {
    if (modFilter !== 'all' && m.module !== modFilter) return false;
    if (compFilter === 'formal_only') return !m.layer1_killed && !m.layer2_killed && m.layer3_formal_killed;
    if (compFilter === 'sim_only') return (m.layer1_killed || m.layer2_killed) && !m.layer3_formal_killed;
    if (compFilter === 'fuzzer_blind') return m.layer1_killed && !m.layer2_killed;
    if (compFilter === 'live_injectable') return Boolean(m.playground_fault_id);
    return true;
  });

  const recPreset = playgroundPresets.find((p) => p.id === faultMeta.recommendedPresetId);
  const activeInst =
    activeDiff !== null ? comparison.golden.image.instructions[activeDiff.golden.pc] ?? null : null;

  return (
    <div>
      {/* Top KPI Strip */}
      <div className="kpi-strip">
        <div className="kpi-card">
          <div className="kpi-label">RTL Mutation Kill Rate ({mm.experiment_id})</div>
          <div className="kpi-val" style={{ color: 'var(--ok)' }}>
            {mm.summary.killed_by_any}/{mm.summary.total_mutants} ({mm.summary.overall_kill_rate_pct.toFixed(0)}%)
          </div>
          <div className="kpi-sub">
            L1 {mm.summary.layer1_killed}/{mm.summary.total_mutants} · L2 {mm.summary.layer2_killed}/{mm.summary.total_mutants} · L3 Formal {mm.summary.layer3_formal_killed}/{mm.summary.total_mutants} · {mm.summary.survivor_count} survivors
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Verilator 5.051 RTL Coverage ({vc.experiment_id})</div>
          <div className="kpi-val" style={{ color: 'var(--accent)' }}>
            {vc.aggregate.toggle.pct?.toFixed(2)}% Toggle
          </div>
          <div className="kpi-sub">
            {vc.aggregate.branch.pct?.toFixed(2)}% Branch · {vc.aggregate.expr.pct?.toFixed(2)}% MC/DC · {vc.aggregate.line.pct?.toFixed(2)}% Line · {vc.unexplained_gap_count} unexplained gaps
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Functional Covergroups &amp; Fuzzer ({vc.experiment_id})</div>
          <div className="kpi-val" style={{ color: 'var(--buf)' }}>
            {fc.total_bins_hit}/{fc.total_bins} ({fc.overall_coverage_pct.toFixed(0)}%)
          </div>
          <div className="kpi-sub">
            {fc.covergroups.length} covergroups · {fc.total_edges.toLocaleString()} Verilator edges · {fc.mismatches} mismatches
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Formal RTL↔Routed EQY + Z3 (E0077 / E0073)</div>
          <div className="kpi-val" style={{ color: 'var(--sram)' }}>
            {fs.eqy_v010_proven}/{fs.eqy_v010_total} EQY
          </div>
          <div className="kpi-sub">
            {fs.eqy_chips_proven}/3 chips proven · Z3 T1–T3 k-induction {fs.e0073_prove_status ?? 'PASS'} · mutant caught
          </div>
        </div>
      </div>

      {/* Interactive "Inject a Real E0089 RTL Bug" Proof Playground */}
      <div className="card" style={{ marginBottom: 14 }} ref={playgroundRef} id="dv-playground">
        <div className="card-head">
          <span className="card-title">
            Interactive Proof Lab · Inject a Real E0089 RTL Bug (Live Golden vs. Mutated Browser Engine)
          </span>
          <span
            id="dv-verdict-badge"
            className={`badge ${
              faultId === 'NONE' ? 'badge-ok' : comparison.killed ? 'badge-err' : 'badge-warn'
            }`}
          >
            {faultId === 'NONE'
              ? 'BASELINE GOLDEN — 0 DIFFS'
              : comparison.killed
                ? `KILLED AT CYCLE #${comparison.firstMismatchCycle} (${comparison.mismatchCount.toLocaleString()} diffs)`
                : 'SURVIVED ON THIS WORKLOAD — 0 DIFFS'}
          </span>
        </div>

        <div className="card-body">
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: '10px 14px',
              alignItems: 'flex-end',
              marginBottom: 10,
            }}
          >
            <div className="field" style={{ minWidth: 265 }}>
              <label htmlFor="dv-preset-select">Protocol Workload</label>
              <select
                id="dv-preset-select"
                value={preset.id}
                onChange={(e) => setPresetId(e.target.value)}
              >
                {playgroundPresets.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="field" style={{ minWidth: 265 }}>
              <label htmlFor="dv-fault-select">Injected E0089 RTL Mutant</label>
              <select
                id="dv-fault-select"
                value={faultId}
                onChange={(e) => setFaultId(e.target.value as FaultId)}
              >
                {FAULT_CATALOG.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="field" style={{ flex: 1 }}>
              <label>One-Click Fault Injection</label>
              <div className="dv-pill-row">
                {FAULT_CATALOG.map((f) => {
                  const isActive = f.id === faultId;
                  const cls = isActive
                    ? f.id === 'NONE'
                      ? 'dv-fault-pill active-golden'
                      : 'dv-fault-pill active-fault'
                    : 'dv-fault-pill';
                  return (
                    <button
                      key={f.id}
                      type="button"
                      className={cls}
                      title={f.description}
                      onClick={() => setFaultId(f.id)}
                    >
                      {f.shortLabel}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <div className="dv-meta-strip">
            <div>
              <strong className="mono">{faultMeta.mutantId}</strong>{' '}
              <span className="mono" style={{ color: 'var(--muted)' }}>
                ({faultMeta.module})
              </span>
              : {faultMeta.description}
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span className="badge badge-info">{faultMeta.killedLayers}</span>
              {faultId !== 'NONE' && !comparison.killed && recPreset && (
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => setPresetId(recPreset.id)}
                >
                  Run {recPreset.label.split(' (')[0]} (kills {faultMeta.mutantId}) →
                </button>
              )}
            </div>
          </div>

          <div className="dv-playground-grid">
            {/* Left: Exact First-Diverging Cycle Side-by-Side Diff */}
            <div className="card">
              <div className="card-head">
                <span className="card-title">
                  {activeDiff
                    ? `Divergence Inspector · Cycle #${activeDiff.cycle}`
                    : `Golden Parity Inspector (${comparison.golden.cycles.toLocaleString()} cycles)`}
                </span>
                {activeDiff && (
                  <span className="badge badge-err">
                    {activeDiff.changedFields.join(' · ')}
                  </span>
                )}
              </div>
              <div className="card-body">
                {activeDiff ? (
                  <>
                    <div className="mono" style={{ fontSize: 11.5, marginBottom: 8, color: 'var(--muted)' }}>
                      Instruction @ PC {activeDiff.golden.pc}:{' '}
                      <strong style={{ color: 'var(--ink)' }}>
                        {activeInst ? `${activeInst.opcode} ${activeInst.source.replace(/^\S+\s*/, '')}` : '—'}
                      </strong>
                    </div>

                    <table className="data-table" style={{ marginBottom: 10 }}>
                      <thead>
                        <tr>
                          <th>Signal</th>
                          <th>Golden (v1.0.0)</th>
                          <th>Mutated ({faultMeta.mutantId})</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr>
                          <td className="mono"><strong>uo_out</strong></td>
                          <td className="mono">{hex2(activeDiff.golden.uoOut)}</td>
                          <td
                            className={`mono ${activeDiff.golden.uoOut !== activeDiff.mutated.uoOut ? 'dv-diff-cell-changed' : ''}`}
                          >
                            {hex2(activeDiff.mutated.uoOut)}
                          </td>
                        </tr>
                        <tr>
                          <td className="mono"><strong>uio_out</strong></td>
                          <td className="mono">
                            {hex2(activeDiff.golden.uioOut)}
                            <BitDiffStrip value={activeDiff.golden.uioOut} xorMask={activeDiff.changedUioOutMask} />
                          </td>
                          <td
                            className={`mono ${activeDiff.changedUioOutMask ? 'dv-diff-cell-changed' : ''}`}
                          >
                            {hex2(activeDiff.mutated.uioOut)}
                            <BitDiffStrip value={activeDiff.mutated.uioOut} xorMask={activeDiff.changedUioOutMask} />
                          </td>
                        </tr>
                        <tr>
                          <td className="mono"><strong>uio_oe</strong></td>
                          <td className="mono">
                            {hex2(activeDiff.golden.uioOe)}
                            <BitDiffStrip value={activeDiff.golden.uioOe} xorMask={activeDiff.changedUioOeMask} />
                          </td>
                          <td
                            className={`mono ${activeDiff.changedUioOeMask ? 'dv-diff-cell-changed' : ''}`}
                          >
                            {hex2(activeDiff.mutated.uioOe)}
                            <BitDiffStrip value={activeDiff.mutated.uioOe} xorMask={activeDiff.changedUioOeMask} />
                          </td>
                        </tr>
                        <tr>
                          <td className="mono"><strong>pc</strong></td>
                          <td className="mono">
                            {activeDiff.golden.pc} → {activeDiff.golden.nextPc}
                          </td>
                          <td
                            className={`mono ${activeDiff.golden.nextPc !== activeDiff.mutated.nextPc ? 'dv-diff-cell-changed' : ''}`}
                          >
                            {activeDiff.mutated.pc} → {activeDiff.mutated.nextPc}
                          </td>
                        </tr>
                        <tr>
                          <td className="mono"><strong>state</strong></td>
                          <td className="mono">{activeDiff.golden.stateName}</td>
                          <td
                            className={`mono ${activeDiff.golden.state !== activeDiff.mutated.state ? 'dv-diff-cell-changed' : ''}`}
                          >
                            {activeDiff.mutated.stateName}
                          </td>
                        </tr>
                        <tr>
                          <td className="mono"><strong>rx / valid</strong></td>
                          <td className="mono">
                            {hex2(activeDiff.golden.rx)} ({activeDiff.golden.rxValid ? '1' : '0'})
                          </td>
                          <td
                            className={`mono ${
                              activeDiff.golden.rx !== activeDiff.mutated.rx ||
                              activeDiff.golden.rxValid !== activeDiff.mutated.rxValid
                                ? 'dv-diff-cell-changed'
                                : ''
                            }`}
                          >
                            {hex2(activeDiff.mutated.rx)} ({activeDiff.mutated.rxValid ? '1' : '0'})
                          </td>
                        </tr>
                      </tbody>
                    </table>

                    {comparison.diffs.length > 1 && (
                      <div style={{ marginBottom: 10 }}>
                        <div style={{ fontSize: 11, color: 'var(--muted)', marginBottom: 4 }} className="mono">
                          Jump to diverging cycle (showing first {Math.min(8, comparison.diffs.length)} of{' '}
                          {comparison.mismatchCount.toLocaleString()}):
                        </div>
                        <div className="dv-pill-row">
                          {comparison.diffs.slice(0, 8).map((d, idx) => (
                            <button
                              key={d.cycle}
                              type="button"
                              className={`dv-filter-pill ${idx === selectedDiffIdx ? 'active' : ''}`}
                              onClick={() => {
                                setSelectedDiffIdx(idx);
                                focusCycle(d.cycle);
                              }}
                            >
                              #{d.cycle}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </>
                ) : (
                  <div style={{ fontSize: 12.5, lineHeight: 1.55, marginBottom: 10 }}>
                    {faultId === 'NONE' ? (
                      <>
                        <strong style={{ color: 'var(--ok)' }}>0 diverging cycles across all pins.</strong> Golden
                        browser simulation matches the frozen <code>v1.0.0</code> RTL of the 0x22 chip (<code>reference/0x22/src/*.v</code>) cycle-for-cycle.
                        Select any of the 6 real <code>E0089</code> RTL mutants above to inject a hardware bug live.
                      </>
                    ) : (
                      <>
                        <strong style={{ color: 'var(--warn)' }}>
                          Mutant {faultMeta.mutantId} survived on this workload (0 diffs).
                        </strong>{' '}
                        This protocol does not sensitize the mutated RTL path — illustrating why <code>E0089</code>{' '}
                        combines multi-protocol Layer 1 workloads, Layer 2 fuzzing, and Layer 3 formal proofs.
                      </>
                    )}
                  </div>
                )}

                <div
                  className="mono"
                  style={{
                    fontSize: 11.5,
                    padding: '7px 9px',
                    borderRadius: 6,
                    background: 'var(--region)',
                    border: '1px solid var(--border)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 4,
                  }}
                >
                  <div>
                    <span style={{ color: 'var(--ok)', fontWeight: 700 }}>Golden Peer:</span>{' '}
                    {formatPeerOutcome(preset.peerMode, comparison.goldenPeer.decoded, comparison.goldenPeer.terminalState)}
                  </div>
                  <div>
                    <span style={{ color: comparison.killed ? 'var(--err)' : 'var(--accent)', fontWeight: 700 }}>
                      Mutated Peer:
                    </span>{' '}
                    {formatPeerOutcome(
                      preset.peerMode,
                      comparison.mutatedPeer.decoded,
                      comparison.mutatedPeer.terminalState,
                    )}
                  </div>
                </div>
              </div>
            </div>

            {/* Right: Interactive Dual-Trace Pin Diff Canvas */}
            <div className="card">
              <div className="wave-toolbar">
                <span className="card-title">Dual-Trace Pin Diff Canvas (Golden vs. Mutated)</span>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  {comparison.firstMismatchCycle !== null && (
                    <button
                      type="button"
                      className="btn btn-sm btn-primary"
                      onClick={() => {
                        setSelectedDiffIdx(0);
                        focusCycle(comparison.firstMismatchCycle!);
                      }}
                    >
                      1st Kill (#{comparison.firstMismatchCycle})
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      const next = Math.min(maxTraceLen, Math.round(viewSpan * 1.6));
                      setViewSpan(next);
                      setViewStart((s) => Math.max(0, Math.min(maxTraceLen - next, s)));
                    }}
                  >
                    − Zoom
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setViewSpan((s) => Math.max(16, Math.round(s * 0.6)))}
                  >
                    + Zoom
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      setViewStart(0);
                      setViewSpan(Math.max(20, maxTraceLen));
                    }}
                  >
                    Fit
                  </button>
                </div>
              </div>
              <div className="wave-canvas-wrap">
                <canvas
                  ref={canvasRef}
                  className="dv-diff-canvas"
                  onClick={(e) => handleCanvasClick(e.clientX)}
                />
              </div>
              <div
                className="wave-scroll-row mono"
                style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}
              >
                <span>
                  Window: cycles {Math.floor(viewStart)}..{Math.min(maxTraceLen - 1, Math.floor(viewStart + viewSpan))} /{' '}
                  {maxTraceLen - 1} · Cursor #{cursorCycle}
                </span>
                <span style={{ display: 'inline-flex', gap: 10 }}>
                  <span style={{ color: 'var(--ok)' }}>━ Golden</span>
                  <span style={{ color: 'var(--accent)' }}>━ Mutated</span>
                  <span style={{ color: 'var(--err)' }}>█ Mismatch</span>
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* 3-Layer RTL Mutation Kill Matrix (E0089) */}
      <div className="card" style={{ marginBottom: 14 }} id="dv-mutation-matrix">
        <div className="card-head">
          <span className="card-title">
            {mm.experiment_id} · 3-Layer RTL Mutation Kill Matrix (All 30 Frozen-RTL Mutants · {mm.decision_id})
          </span>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <span className="badge badge-ok">
              Union {mm.summary.killed_by_any}/{mm.summary.total_mutants} ({mm.summary.overall_kill_rate_pct.toFixed(2)}%)
            </span>
            <span className="badge badge-info">
              L1 {mm.summary.layer1_killed}/{mm.summary.total_mutants} ({mm.summary.layer1_kill_rate_pct.toFixed(2)}%)
            </span>
            <span className="badge badge-info">
              L2 {mm.summary.layer2_killed}/{mm.summary.total_mutants} ({mm.summary.layer2_kill_rate_pct.toFixed(2)}%)
            </span>
            <span className="badge badge-neutral">
              L3 Formal {mm.summary.layer3_formal_killed}/{mm.summary.total_mutants} ({mm.summary.layer3_formal_kill_rate_pct.toFixed(1)}%)
            </span>
          </div>
        </div>

        {/* Per-module kill strip */}
        <div className="dv-module-strip">
          {MODULE_ORDER.map((mod) => {
            const ms = mm.by_module[mod];
            if (!ms) return null;
            return (
              <div key={mod} className="dv-module-chip">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <strong className="mono">{shortMod(mod)}</strong>
                  <span className="badge badge-ok">
                    {ms.killed_by_any}/{ms.total}
                  </span>
                </div>
                <div className="mono" style={{ fontSize: 10.5, color: 'var(--muted)', marginTop: 4 }}>
                  L1 {ms.layer1_killed}/{ms.total} · L2 {ms.layer2_killed}/{ms.total} · L3 {ms.layer3_formal_killed}/{ms.total}
                </div>
              </div>
            );
          })}
        </div>

        {/* Filters */}
        <div
          style={{
            padding: '10px 13px',
            borderBottom: '1px solid var(--border)',
            display: 'flex',
            flexWrap: 'wrap',
            gap: '8px 16px',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div className="dv-pill-row">
            <span className="mono" style={{ fontSize: 11, color: 'var(--muted)', fontWeight: 700 }}>
              MODULE:
            </span>
            <button
              type="button"
              className={`dv-filter-pill ${modFilter === 'all' ? 'active' : ''}`}
              onClick={() => setModFilter('all')}
            >
              All ({mm.summary.total_mutants})
            </button>
            {MODULE_ORDER.map((mod) => (
              <button
                key={mod}
                type="button"
                className={`dv-filter-pill ${modFilter === mod ? 'active' : ''}`}
                onClick={() => setModFilter(mod)}
              >
                {shortMod(mod)} ({mm.by_module[mod]?.total ?? 0})
              </button>
            ))}
          </div>

          <div className="dv-pill-row">
            <span className="mono" style={{ fontSize: 11, color: 'var(--muted)', fontWeight: 700 }}>
              COMPLEMENTARITY:
            </span>
            {(
              [
                ['all', 'All'],
                ['formal_only', `Formal-Only (${mm.summary.formal_only_kills.join(',')})`],
                ['sim_only', `Sim-Only (${mm.summary.simulation_only_kill_count})`],
                ['fuzzer_blind', `Fuzzer Blind Spot (${mm.summary.directed_over_fuzzer.join(',')})`],
                ['live_injectable', 'Live Playground (6)'],
              ] as [ComplementarityFilter, string][]
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                className={`dv-filter-pill ${compFilter === k ? 'active' : ''}`}
                onClick={() => setCompFilter(k)}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        <div className="card-body" style={{ padding: 0, overflowX: 'auto', maxHeight: 460 }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Module</th>
                <th>Category</th>
                <th>RTL Mutation Description</th>
                <th>L1 Directed</th>
                <th>L2 Fuzzer</th>
                <th>L3 Formal</th>
                <th>First-Fail Witness / Action</th>
              </tr>
            </thead>
            <tbody>
              {filteredMutants.map((m) => (
                <tr key={m.id}>
                  <td className="mono">
                    <strong>{m.id}</strong>
                  </td>
                  <td className="mono" style={{ fontSize: 11.5 }}>
                    {shortMod(m.module)}
                  </td>
                  <td className="mono" style={{ fontSize: 11 }}>
                    {m.category}
                  </td>
                  <td>{m.description}</td>
                  <td>
                    <span className={`dv-layer-pill ${m.layer1_killed ? 'killed' : 'missed'}`}>
                      {m.layer1_killed ? 'KILLED' : 'MISSED'}
                    </span>
                  </td>
                  <td>
                    <span className={`dv-layer-pill ${m.layer2_killed ? 'killed' : 'missed'}`}>
                      {m.layer2_killed ? 'KILLED' : 'MISSED'}
                    </span>
                  </td>
                  <td>
                    <span className={`dv-layer-pill ${m.layer3_formal_killed ? 'killed' : 'missed'}`}>
                      {m.layer3_formal_killed ? 'KILLED' : 'MISSED'}
                    </span>
                  </td>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                      <span className="mono" style={{ fontSize: 11, color: 'var(--muted)' }}>
                        {m.first_fail_summary}
                      </span>
                      {m.playground_fault_id && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          style={{ whiteSpace: 'nowrap' }}
                          onClick={() => handleInjectFromMatrix(m.playground_fault_id as FaultId)}
                        >
                          Inject ↑
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div
          style={{
            padding: '9px 13px',
            borderTop: '1px solid var(--border)',
            background: 'var(--region)',
            fontSize: 11.5,
            color: 'var(--muted)',
          }}
        >
          <strong>Baseline:</strong> {mm.baseline.layer1_checked_vectors.toLocaleString()} L1 vectors +{' '}
          {mm.baseline.layer2_checked_vectors.toLocaleString()} L2 vectors (<strong>0 mismatches</strong>) +{' '}
          {mm.baseline.layer3_formal_passed_tasks}/{mm.baseline.layer3_formal_total_tasks} Z3 k-induction proofs PASS ·{' '}
          <strong>Complementarity:</strong> <code>M27</code> is formal-only (masked at public TT pins by 2-edge loader reset),{' '}
          <code>M17</code> is a fuzzer blind spot (masked by 2-cycle flush prologue), and{' '}
          <code>{mm.summary.simulation_only_kills.join(', ')}</code> are simulation-only (outside scoped formal invariants).
        </div>
      </div>

      {/* Verilator 5.051 RTL Coverage Heatmap + Uncovered-Point Audit (E0090) */}
      <div className="card" style={{ marginBottom: 14 }} id="dv-verilator-coverage">
        <div className="card-head">
          <span className="card-title">
            {vc.experiment_id} · Verilator 5.051 0x22 RTL Coverage Heatmap (<code>reference/0x22/src/*.v</code> · Zero Exclusions)
          </span>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <span className="badge badge-ok">{vc.unexplained_gap_count} Unexplained Gaps</span>
            <span className="badge badge-info">{vc.uncovered_count} Audited Structural Points</span>
            <span className="badge badge-neutral">Neg Control: {vc.negative_control_status}</span>
          </div>
        </div>
        <div className="card-body">
          <div style={{ overflowX: 'auto' }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Frozen RTL Module</th>
                  <th>Line Coverage</th>
                  <th>Branch Coverage</th>
                  <th>Toggle Coverage</th>
                  <th>Expr (MC/DC) Coverage</th>
                </tr>
              </thead>
              <tbody>
                {MODULE_ORDER.map((mod) => {
                  const row = vc.modules[mod];
                  if (!row) return null;
                  return (
                    <tr key={mod}>
                      <td className="mono">
                        <strong>{mod}</strong>
                      </td>
                      <td><CovBarCell stat={row.line} /></td>
                      <td><CovBarCell stat={row.branch} /></td>
                      <td><CovBarCell stat={row.toggle} /></td>
                      <td><CovBarCell stat={row.expr} /></td>
                    </tr>
                  );
                })}
                <tr style={{ background: 'var(--region)' }}>
                  <td className="mono">
                    <strong>Aggregate (0x22, src/*.v)</strong>
                  </td>
                  <td><CovBarCell stat={vc.aggregate.line} /></td>
                  <td><CovBarCell stat={vc.aggregate.branch} /></td>
                  <td><CovBarCell stat={vc.aggregate.toggle} /></td>
                  <td><CovBarCell stat={vc.aggregate.expr} /></td>
                </tr>
              </tbody>
            </table>
          </div>

          <details className="dv-audit-details">
            <summary>
              Honest Uncovered-Point Audit — All {vc.uncovered_count} Structurally Unreachable / Tied-Off Points ({vc.unexplained_gap_count} Unexplained Gaps)
            </summary>
            <div style={{ overflowX: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>File:Line</th>
                    <th>Metric</th>
                    <th>Classification</th>
                    <th>Condition / Signal</th>
                    <th>Engineering Explanation</th>
                  </tr>
                </thead>
                <tbody>
                  {vc.uncovered_points.map((u, idx) => (
                    <tr key={`${u.file}-${u.line}-${u.metric}-${idx}`}>
                      <td className="mono" style={{ whiteSpace: 'nowrap', fontSize: 11.5 }}>
                        {shortMod(u.file)}:{u.line}
                      </td>
                      <td className="mono" style={{ fontSize: 11.5 }}>{u.metric}</td>
                      <td>
                        <span className="badge badge-neutral" style={{ fontSize: 10 }}>
                          {u.category}
                        </span>
                      </td>
                      <td className="mono" style={{ fontSize: 11 }}>{u.comment}</td>
                      <td style={{ fontSize: 12 }}>{u.explanation}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </div>
      </div>

      {/* Functional Covergroups (63/63 = 100%) & Verilator Differential Fuzzer (E0090) */}
      <div className="card" id="dv-functional-covergroups">
        <div className="card-head">
          <span className="card-title">
            {vc.experiment_id} · Functional Covergroups ({fc.total_bins_hit}/{fc.total_bins} = {fc.overall_coverage_pct.toFixed(2)}%) &amp; Differential Bus Fuzzer
          </span>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <span className="badge badge-ok">
              {fc.total_edges.toLocaleString()} Verilator↔Python Edges · {fc.mismatches} Mismatches
            </span>
            <span className="badge badge-info">
              {fc.num_random_programs} Random ISA · {fc.scenario_count} Scenarios · Seed {fc.master_seed_hex}
            </span>
            <span className="badge badge-neutral" title={`Full trace SHA-256: ${fc.trace_sha256}`}>
              SHA-256 {fc.trace_sha256.slice(0, 14)}…
            </span>
          </div>
        </div>
        <div className="card-body">
          <div className="dv-cg-grid">
            {fc.covergroups.map((cg) => (
              <div key={cg.name} className="dv-cg-card">
                <div className="dv-cg-head">
                  <strong className="mono" style={{ fontSize: 11.5 }}>{cg.name}</strong>
                  <span className="badge badge-ok">
                    {cg.bins_hit}/{cg.bins_total} ({cg.coverage_pct.toFixed(0)}%)
                  </span>
                </div>
                <div className="dv-bin-list">
                  {cg.bins.map((b) => (
                    <span key={b.name} className="dv-bin-chip" title={b.description}>
                      {b.name}
                      <span>×{b.hits.toLocaleString()}</span>
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
