// SPDX-License-Identifier: Apache-2.0
import { useEffect, useRef } from 'react';
import { cssVar, isDarkTheme, setupCanvasHiDPI } from './canvasUtils';
import type { StudioData } from './types';

interface Props {
  data: StudioData;
  themeKey: string;
  onOpenPresetInLab: (presetId: string) => void;
}

export function PhysicsView({ data, themeKey, onOpenPresetInLab }: Props) {
  const fmaxRef = useRef<HTMLCanvasElement | null>(null);
  const powerRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const drawAll = () => {
      drawFmax(fmaxRef.current, data);
      drawPower(powerRef.current, data);
    };
    const raf = requestAnimationFrame(drawAll);
    window.addEventListener('resize', drawAll);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', drawAll);
    };
  }, [data, themeKey]);

  const z3 = data.z3_compiler;
  const ws = z3.ws2812b_min_clock_theorem;
  const mb = z3.manchester_rate_and_10baset_theorems;

  return (
    <div>
      <div className="chart-grid">
        <div className="card">
          <div className="card-head">
            <span className="card-title">3-Corner Post-Route OpenSTA Fmax Envelope (MHz)</span>
            <span className="badge badge-info">E0074 + E0075 SPEF STA</span>
          </div>
          <canvas ref={fmaxRef} className="chart-canvas" />
        </div>
        <div className="card">
          <div className="card-head">
            <span className="card-title">3-Corner Post-Route Power vs. Clock Frequency (mW)</span>
            <span className="badge badge-info">OpenSTA 2.7.0</span>
          </div>
          <canvas ref={powerRef} className="chart-canvas" />
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <span className="card-title">Z3 4.15.5 SMT Temporal Compiler — Formal Feasibility Bounds &amp; Synthesized Firmware (E0076)</span>
          <span className="badge badge-ok">10/10 RTL Verified</span>
        </div>
        <div className="card-body">
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 10, marginBottom: 12 }}>
            <div className="reg-cell">
              <div className="reg-label">Z3 Theorem 1 · WS2812B 800 kHz Min Clock</div>
              <div className="reg-val" style={{ color: 'var(--ok)' }}>
                {ws.min_feasible_clock_mhz} MHz (UNSAT ≤ {ws.highest_unsat_below_min_mhz} MHz)
              </div>
              <div style={{ fontSize: 11.5, color: 'var(--muted)', marginTop: 2 }}>
                12.5 MHz FabricFox FPGA proved SAT (18w, +100 ns margin)
              </div>
            </div>
            <div className="reg-cell">
              <div className="reg-label">Z3 Theorem 2 · 0x22, one-pin program · Manchester Max Rate @ 50 MHz</div>
              <div className="reg-val" style={{ color: 'var(--accent)' }}>
                {mb['50_00_MHz_tt_target'].max_0skew_manchester_mbps.toFixed(2)} Mbit/s (H_min ={' '}
                {mb['50_00_MHz_tt_target'].z3_proved_h_min_clks} clks)
              </div>
              <div style={{ fontSize: 11.5, color: 'var(--muted)', marginTop: 2 }}>
                Slow STA Fmax (69.42 MHz) → {mb['69_42_MHz_slow_fmax'].max_0skew_manchester_mbps.toFixed(3)} Mbit/s
              </div>
            </div>
            <div className="reg-cell">
              <div className="reg-label">Z3 Theorem 3 · 0x22, one-pin program · 10BASE-T Bound</div>
              <div className="reg-val" style={{ color: 'var(--err)' }}>UNSAT @ 50 / 69.42 / 89.98 MHz</div>
              <div style={{ fontSize: 11.5, color: 'var(--muted)', marginTop: 2 }}>
                Requires ≥ {mb['50_00_MHz_tt_target'].min_silicon_clock_for_10baset_mhz.toFixed(0)} MHz clock (integer quantization gap @ 112 MHz).
                The entry, 0x24, sends and receives 10 Mbit/s at 60 MHz with its serial unit.
              </div>
            </div>
          </div>

          <div style={{ overflowX: 'auto' }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Z3-Synthesized Program</th>
                  <th>Protocol</th>
                  <th className="num">Clock</th>
                  <th className="num">Words</th>
                  <th>Z3-Certified Margin / Rate</th>
                  <th className="num">Icarus RTL</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {z3.synthesized_programs.map((p) => {
                  const cert = p.z3_certificate;
                  const desc =
                    p.protocol === 'ws2812b_800k'
                      ? `margin +${cert.min_datasheet_margin_ns} ns (T0H ${cert.T0H} / T1H ${cert.T1H} ns)`
                      : p.protocol === 'manchester_tx'
                        ? `H=${cert.half_bit_clks} clks · ${cert.achieved_mbps} Mbit/s · 0-clk skew`
                        : `P=${cert.bit_clks} clks · ${cert.actual_baud} baud (${cert.baud_error_pct}% err)`;
                  const presetId = `z3_${p.id}`;
                  const hasPreset = data.presets.some((x) => x.id === presetId);
                  return (
                    <tr key={p.id}>
                      <td className="mono">{p.id}</td>
                      <td className="mono">{p.protocol}</td>
                      <td className="num">{p.clock_mhz.toFixed(2)} MHz</td>
                      <td className="num">{p.words}w</td>
                      <td className="mono" style={{ fontSize: 11.5 }}>{desc}</td>
                      <td className="num"><span className="badge badge-ok">EXACT</span></td>
                      <td>
                        {hasPreset ? (
                          <button type="button" className="btn btn-sm" onClick={() => onOpenPresetInLab(presetId)}>
                            Open in Lab
                          </button>
                        ) : (
                          '—'
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}

function drawFmax(canvas: HTMLCanvasElement | null, data: StudioData) {
  if (!canvas) return;
  const { ctx, w, h } = setupCanvasHiDPI(canvas);
  ctx.fillStyle = cssVar('--bg');
  ctx.fillRect(0, 0, w, h);

  const items = Object.entries(data.routed_summaries);
  const corners: [string, string, string][] = [
    ['nom_slow_1p08V_125C', 'Slow 1.08V 125°C', cssVar('--crit')],
    ['nom_typ_1p20V_25C', 'Typ 1.20V 25°C', cssVar('--accent')],
    ['nom_fast_1p32V_m40C', 'Fast 1.32V −40°C', cssVar('--ok')],
  ];
  const padL = 52, padR = 20, padT = 28, padB = 46;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const maxY = 180;
  const dark = isDarkTheme();

  ctx.font = '10.5px ' + cssVar('--mono');
  for (let yv = 0; yv <= maxY; yv += 30) {
    const y = padT + plotH * (1 - yv / maxY);
    ctx.strokeStyle = dark ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)';
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
    ctx.fillStyle = cssVar('--muted');
    ctx.fillText(`${yv}`, 10, y + 3);
  }
  const y50 = padT + plotH * (1 - 50 / maxY);
  ctx.strokeStyle = cssVar('--warn');
  ctx.setLineDash([4, 4]);
  ctx.beginPath(); ctx.moveTo(padL, y50); ctx.lineTo(w - padR, y50); ctx.stroke();
  ctx.setLineDash([]);
  ctx.fillStyle = cssVar('--warn');
  ctx.fillText('50 MHz TT Target', padL + 6, y50 - 5);

  const grpW = plotW / items.length;
  const barW = Math.min(28, (grpW - 28) / 6);
  items.forEach(([key, s], gi) => {
    const gx = padL + gi * grpW + grpW / 2;
    corners.forEach(([ck, , col], ci) => {
      const fullMhz = s.corners[ck].fmax_full_chip.fmax_mhz;
      const r2rMhz = s.corners[ck].fmax_reg_to_reg.fmax_mhz;
      const bx = gx + (ci - 1.5) * (barW * 2 + 4);
      const hR2R = (r2rMhz / maxY) * plotH;
      const hFull = (fullMhz / maxY) * plotH;
      ctx.fillStyle = col;
      ctx.globalAlpha = 0.28;
      ctx.fillRect(bx, padT + plotH - hR2R, barW * 1.7, hR2R);
      ctx.globalAlpha = 0.92;
      ctx.fillRect(bx, padT + plotH - hFull, barW * 1.7, hFull);
      ctx.globalAlpha = 1.0;
      ctx.fillStyle = cssVar('--ink');
      ctx.font = '9.5px ' + cssVar('--mono');
      ctx.fillText(fullMhz.toFixed(0), bx, padT + plotH - hFull - 3);
    });
    ctx.fillStyle = cssVar('--ink');
    ctx.font = 'bold 11px ' + cssVar('--sans');
    const lbl = data.dies[key]?.shortLabel || key;
    ctx.fillText(lbl, gx - ctx.measureText(lbl).width / 2, h - 14);
  });

  corners.forEach(([, lbl, col], idx) => {
    const lx = padL + idx * 135;
    ctx.fillStyle = col;
    ctx.fillRect(lx, 8, 10, 10);
    ctx.fillStyle = cssVar('--muted');
    ctx.font = '10.5px ' + cssVar('--sans');
    ctx.fillText(lbl, lx + 14, 17);
  });
  ctx.fillStyle = cssVar('--muted');
  ctx.font = '10px ' + cssVar('--mono');
  const note = 'solid=Full-Chip · pale=Core R2R';
  ctx.fillText(note, w - padR - ctx.measureText(note).width, 17);
}

function drawPower(canvas: HTMLCanvasElement | null, data: StudioData) {
  if (!canvas) return;
  const v0 = data.routed_summaries['v0.1.0-submitted'];
  if (!v0) return;
  const { ctx, w, h } = setupCanvasHiDPI(canvas);
  ctx.fillStyle = cssVar('--bg');
  ctx.fillRect(0, 0, w, h);

  const padL = 52, padR = 20, padT = 28, padB = 38;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const maxX = 185;
  const maxY = 8.0;
  const dark = isDarkTheme();

  ctx.font = '10.5px ' + cssVar('--mono');
  for (let yv = 0; yv <= 8; yv += 2) {
    const y = padT + plotH * (1 - yv / maxY);
    ctx.strokeStyle = dark ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)';
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
    ctx.fillStyle = cssVar('--muted');
    ctx.fillText(`${yv}mW`, 6, y + 3);
  }
  for (let xv = 0; xv <= maxX; xv += 30) {
    const x = padL + (xv / maxX) * plotW;
    ctx.fillStyle = cssVar('--muted');
    ctx.fillText(`${xv}MHz`, x - 12, h - 12);
  }

  const series: [string, string, string][] = [
    ['nom_fast_1p32V_m40C', 'Fast 1.32V', cssVar('--ok')],
    ['nom_typ_1p20V_25C', 'Typ 1.20V', cssVar('--accent')],
    ['nom_slow_1p08V_125C', 'Slow 1.08V', cssVar('--crit')],
  ];
  series.forEach(([ck, lbl, col], idx) => {
    const pts = [...v0.corners[ck].power_sweep].sort((a, b) => a.freq_mhz - b.freq_mhz);
    ctx.strokeStyle = col;
    ctx.lineWidth = 2.2;
    ctx.beginPath();
    pts.forEach((p, i) => {
      const x = padL + (p.freq_mhz / maxX) * plotW;
      const y = padT + plotH * (1 - p.total_mw / maxY);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();
    pts.forEach((p) => {
      const x = padL + (p.freq_mhz / maxX) * plotW;
      const y = padT + plotH * (1 - p.total_mw / maxY);
      ctx.fillStyle = col;
      ctx.beginPath(); ctx.arc(x, y, 3.2, 0, Math.PI * 2); ctx.fill();
    });
    const lx = padL + idx * 125;
    ctx.fillStyle = col; ctx.fillRect(lx, 8, 10, 10);
    ctx.fillStyle = cssVar('--muted'); ctx.font = '10.5px ' + cssVar('--sans');
    ctx.fillText(lbl, lx + 14, 17);
  });
}
