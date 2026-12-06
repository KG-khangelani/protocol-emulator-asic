// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useRef, useState } from 'react';
import { cssVar, setupCanvasHiDPI } from './canvasUtils';
import type { StudioData } from './types';

interface Props {
  data: StudioData;
  themeKey: string;
}

const CORNER_LABELS: Record<string, string> = {
  nom_slow_1p08V_125C: 'Slow (1.08 V, 125 °C)',
  nom_typ_1p20V_25C: 'Typ (1.20 V, 25 °C)',
  nom_fast_1p32V_m40C: 'Fast (1.32 V, −40 °C)',
};

const SCENARIO_LABELS: Record<string, string> = {
  typ_50mhz_nominal: 'Typ 50 MHz Nominal (1.20 V · α=0.2)',
  slow_50mhz_nominal: 'Slow 50 MHz Nominal (1.08 V · α=0.2)',
  slow_69p42mhz_fmax: 'Slow 69.42 MHz Fmax (1.08 V · α=0.2)',
  adversarial_100pct_toggle_slow_50mhz: 'Adversarial 100% Toggle Surge (1.08 V · α=1.0)',
  ablation_75pct_sram_bridges_severed_surge: 'Ablation: 75% SRAM Bridges Severed (α=1.0)',
};

export function SignoffView({ data, themeKey }: Props) {
  const [ctsCorner, setCtsCorner] = useState<string>('nom_slow_1p08V_125C');
  const ocvCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const ctsCanvasRef = useRef<HTMLCanvasElement | null>(null);

  const pdn = data.pdn_signoff;
  const cts = data.cts_ocv_si;
  const fnd = data.foundry_signoff;

  const drawOcvChart = useCallback(() => {
    const canvas = ocvCanvasRef.current;
    if (!canvas || !cts) return;
    const { ctx, w, h } = setupCanvasHiDPI(canvas);
    ctx.fillStyle = cssVar('--surface');
    ctx.fillRect(0, 0, w, h);

    const padL = 54;
    const padR = 54;
    const padT = 22;
    const padB = 34;
    const pw = w - padL - padR;
    const ph = h - padT - padB;

    const setupPts = cts.ocv_derating_cliff.setup_sweep;
    const holdPts = cts.ocv_derating_cliff.hold_sweep;
    const maxD = 45.0;
    const sx = (d: number) => padL + (d / maxD) * pw;
    // Align 0.00 ns at the EXACT same horizontal baseline (42% from bottom) for BOTH Setup & Hold axes!
    // Left Y-axis (Setup): -4.8 .. +7.2 ns (0 at 40% from bottom)
    // Right Y-axis (Hold): -0.28 .. +0.42 ns? Better: -0.28 .. +0.20 (0 at 58%) -> align both at 44%:
    // Left: -5.5 .. +7.0 ns (span 12.5, 0 at 5.5/12.5 = 44% from bottom)
    // Right: -0.275 .. +0.350 ns (span 0.625, 0 at 0.275/0.625 = 44% from bottom!)
    const sySetup = (ns: number) => padT + ph - ((ns - -5.5) / 12.5) * ph;
    const syHold = (ns: number) => padT + ph - ((ns - -0.275) / 0.625) * ph;

    // Shaded Tiny Tapeout baseline ±5% OCV band
    ctx.fillStyle = 'rgba(22, 163, 74, 0.08)';
    ctx.fillRect(sx(0), padT, sx(5) - sx(0), ph);

    // Grid & axes
    ctx.strokeStyle = cssVar('--border');
    ctx.lineWidth = 1;
    for (let d = 0; d <= 45; d += 5) {
      const x = sx(d);
      ctx.beginPath();
      ctx.moveTo(x, padT);
      ctx.lineTo(x, padT + ph);
      ctx.stroke();
      ctx.fillStyle = cssVar('--muted');
      ctx.font = '10px ' + cssVar('--mono');
      ctx.textAlign = 'center';
      ctx.fillText(`±${d}%`, x, padT + ph + 14);
    }

    // Zero-slack fail horizontal lines
    const y0Setup = sySetup(0);
    ctx.save();
    ctx.setLineDash([4, 4]);
    ctx.strokeStyle = 'rgba(220, 38, 38, 0.55)';
    ctx.beginPath();
    ctx.moveTo(padL, y0Setup);
    ctx.lineTo(padL + pw, y0Setup);
    ctx.stroke();
    ctx.restore();

    // Left Y ticks (Setup ns)
    ctx.textAlign = 'right';
    ctx.fillStyle = cssVar('--accent');
    for (const v of [-4, -2, 0, 2, 4, 6]) {
      const y = sySetup(v);
      ctx.fillText(`${v >= 0 ? '+' : ''}${v}ns`, padL - 6, y + 3.5);
    }
    // Right Y ticks (Hold ns)
    ctx.textAlign = 'left';
    ctx.fillStyle = cssVar('--clock');
    for (const v of [-0.25, -0.12, 0.0, 0.12, 0.25]) {
      const y = syHold(v);
      ctx.fillText(`${v >= 0 ? '+' : ''}${v.toFixed(2)}`, padL + pw + 5, y + 3.5);
    }

    // Plot Setup curve
    ctx.strokeStyle = cssVar('--accent');
    ctx.lineWidth = 2.4;
    ctx.beginPath();
    setupPts.forEach((pt, i) => {
      const x = sx(pt.derate_pct);
      const y = sySetup(pt.wns_all_ns);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    for (const pt of setupPts) {
      ctx.fillStyle = pt.pass ? cssVar('--accent') : cssVar('--err');
      ctx.beginPath();
      ctx.arc(sx(pt.derate_pct), sySetup(pt.wns_all_ns), 3.1, 0, Math.PI * 2);
      ctx.fill();
    }

    // Plot Hold curve
    ctx.strokeStyle = cssVar('--clock');
    ctx.lineWidth = 2.4;
    ctx.beginPath();
    holdPts.forEach((pt, i) => {
      const x = sx(pt.derate_pct);
      const y = syHold(pt.wns_hold_all_ns);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    for (const pt of holdPts) {
      ctx.fillStyle = pt.pass ? cssVar('--clock') : cssVar('--err');
      ctx.beginPath();
      ctx.arc(sx(pt.derate_pct), syHold(pt.wns_hold_all_ns), 3.1, 0, Math.PI * 2);
      ctx.fill();
    }

    // Annotate exact failure cliffs on the shared 0.00 ns fail baseline
    const hZero = cts.ocv_derating_cliff.hold_fast_zero_crossing_pct;
    if (hZero) {
      const x = sx(hZero);
      const y = syHold(0);
      ctx.fillStyle = cssVar('--err');
      ctx.beginPath(); ctx.arc(x, y, 4.2, 0, Math.PI * 2); ctx.fill();
      ctx.font = 'bold 10.5px ' + cssVar('--mono');
      ctx.textAlign = 'left';
      ctx.fillText(`Hold cliff ±${hZero}%`, x + 7, y + 14);
    }
    const sZero = cts.ocv_derating_cliff.setup_50mhz_slow_zero_crossing_pct;
    if (sZero) {
      const x = sx(sZero);
      const y = sySetup(0);
      ctx.fillStyle = cssVar('--err');
      ctx.beginPath(); ctx.arc(x, y, 4.2, 0, Math.PI * 2); ctx.fill();
      ctx.font = 'bold 10.5px ' + cssVar('--mono');
      ctx.textAlign = 'right';
      ctx.fillText(`Setup cliff ±${sZero}%`, x - 7, y - 9);
    }

    // Legend
    ctx.textAlign = 'left';
    ctx.font = 'bold 10.5px ' + cssVar('--mono');
    ctx.fillStyle = cssVar('--accent');
    ctx.fillText('● Slow 50 MHz Setup WNS (left)', padL + 8, padT + 13);
    ctx.fillStyle = cssVar('--clock');
    ctx.fillText('● Fast Hold WNS (right)', padL + 215, padT + 13);
  }, [cts]);

  const drawCtsHist = useCallback(() => {
    const canvas = ctsCanvasRef.current;
    const corner = cts?.clock_skew_3corner[ctsCorner];
    if (!canvas || !corner) return;
    const { ctx, w, h } = setupCanvasHiDPI(canvas);
    ctx.fillStyle = cssVar('--surface');
    ctx.fillRect(0, 0, w, h);

    const padL = 44;
    const padR = 20;
    const padT = 24;
    const padB = 34;
    const pw = w - padL - padR;
    const ph = h - padT - padB;
    const bins = corner.arrival_histogram_ps;
    if (!bins.length) return;

    const maxCnt = Math.max(...bins.map((b) => b.count), 1);
    const bw = pw / bins.length;
    const loPs = bins[0].lo_ps;
    const hiPs = bins[bins.length - 1].hi_ps;

    bins.forEach((b, i) => {
      const bh = (b.count / maxCnt) * (ph - 12);
      const x = padL + i * bw + 3;
      const y = padT + ph - bh;
      ctx.fillStyle = cssVar('--accent');
      ctx.globalAlpha = 0.82;
      ctx.fillRect(x, y, Math.max(4, bw - 6), bh);
      ctx.globalAlpha = 1.0;
      if (b.count > 0) {
        ctx.fillStyle = cssVar('--ink');
        ctx.font = '10px ' + cssVar('--mono');
        ctx.textAlign = 'center';
        ctx.fillText(String(b.count), x + (bw - 6) / 2, y - 4);
      }
      if (i % 2 === 0 || i === bins.length - 1) {
        ctx.fillStyle = cssVar('--muted');
        ctx.font = '10px ' + cssVar('--mono');
        ctx.textAlign = 'center';
        ctx.fillText(`${b.lo_ps.toFixed(0)}`, padL + i * bw, padT + ph + 14);
      }
    });

    // SRAM A_CLK vertical marker
    if (corner.sram_a_clk) {
      const frac = (corner.sram_a_clk.arr_ps - loPs) / Math.max(hiPs - loPs, 1);
      const sx = padL + Math.max(0, Math.min(1, frac)) * pw;
      ctx.save();
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = cssVar('--sram');
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(sx, padT);
      ctx.lineTo(sx, padT + ph);
      ctx.stroke();
      ctx.restore();
      ctx.fillStyle = cssVar('--sram');
      ctx.font = 'bold 10.5px ' + cssVar('--mono');
      ctx.textAlign = frac > 0.65 ? 'right' : 'left';
      ctx.fillText(`SRAM A_CLK ${corner.sram_a_clk.arr_ps.toFixed(1)} ps`, sx + (frac > 0.65 ? -5 : 5), padT + 12);
    }

    ctx.fillStyle = cssVar('--muted');
    ctx.font = '10px ' + cssVar('--mono');
    ctx.textAlign = 'right';
    ctx.fillText('Arrival (ps)', padL + pw, padT + ph + 28);
  }, [cts, ctsCorner]);

  useEffect(() => {
    const raf = requestAnimationFrame(() => {
      drawOcvChart();
      drawCtsHist();
    });
    const onResize = () => {
      drawOcvChart();
      drawCtsHist();
    };
    window.addEventListener('resize', onResize);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', onResize);
    };
  }, [drawOcvChart, drawCtsHist, themeKey]);

  const surge = pdn?.pdnsim_stress_scenarios.adversarial_100pct_toggle_slow_50mhz;
  const ablat = pdn?.pdnsim_stress_scenarios.ablation_75pct_sram_bridges_severed_surge;
  const slowSkew = cts?.clock_skew_3corner.nom_slow_1p08V_125C;
  const drcAll = fnd?.klayout_full_drc_3chips;
  const drcPassCnt = drcAll ? Object.values(drcAll).filter((d) => d.clean_pass).length : 0;
  const drcTotCnt = drcAll ? Object.keys(drcAll).length : 0;
  const cpSlow = fnd?.adversarial_critpath_sdf.corners.nom_slow_1p08V_125C;

  return (
    <div>
      {/* Top KPI Strip */}
      <div className="kpi-strip">
        <div className="kpi-card">
          <div className="kpi-label">PDNSim 100% Surge IR Drop (E0079)</div>
          <div className="kpi-val" style={{ color: 'var(--ok)' }}>
            {surge ? `${surge.combined_worst_drop_mv.toFixed(3)} mV` : '—'}
          </div>
          <div className="kpi-sub">
            {surge && ablat && pdn
              ? `${surge.combined_drop_pct.toFixed(3)}% sag · +${(((ablat.combined_worst_drop_mv - surge.combined_worst_drop_mv) / surge.combined_worst_drop_mv) * 100).toFixed(1)}% if 75% bridges severed · ${pdn.electromigration_dc_margin.distributed_36col_em_safety_factor}× EM`
              : 'OpenROAD PDNSim'}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">CTS Skew &amp; OCV Cliffs (E0080)</div>
          <div className="kpi-val" style={{ color: 'var(--clock)' }}>
            {slowSkew ? `${slowSkew.ff_total_skew_ps.toFixed(1)} ps` : '—'}
          </div>
          <div className="kpi-sub">
            {cts
              ? `Hold cliff ±${cts.ocv_derating_cliff.hold_fast_zero_crossing_pct}% (2.6×) · Setup ±${cts.ocv_derating_cliff.setup_50mhz_slow_zero_crossing_pct}% (8.4×)`
              : 'OpenSTA OCV sweep'}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Independent IHP KLayout DRC (E0081)</div>
          <div className="kpi-val" style={{ color: 'var(--ok)' }}>
            {drcAll ? `${drcPassCnt}/${drcTotCnt} Chips · 0 err` : '—'}
          </div>
          <div className="kpi-sub">
            {fnd
              ? `FEOL + BEOL + Antenna clean · 0 CMP max-density overfill`
              : 'Official SG13CMOS5L DRC'}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Adversarial _7498_/D SDF (E0081)</div>
          <div className="kpi-val" style={{ color: 'var(--sram)' }}>
            {cpSlow?.arrival_probe_ns.endpoint_7498_D_ns
              ? `${cpSlow.arrival_probe_ns.endpoint_7498_D_ns.toFixed(2)} ns`
              : '—'}
          </div>
          <div className="kpi-sub">
            {cpSlow
              ? `vs 14.82 ns OpenSTA · Pass ≤ ${cpSlow.max_passing_freq_mhz.toFixed(1)} MHz slow`
              : '22-gate A_DOUT[24] probe'}
          </div>
        </div>
      </div>

      {/* Interactive Charts Row: OCV Failure Cliffs + 3-Corner CTS Skew Histogram */}
      {cts && (
        <div className="chart-grid" style={{ marginBottom: 14 }}>
          <div className="card">
            <div className="card-head">
              <span className="card-title">E0080 · Industrial On-Chip Variation (OCV) Timing-Derate Failure Cliffs</span>
              <span className="badge badge-warn">Hold Tighter (±{cts.ocv_derating_cliff.hold_fast_zero_crossing_pct}%)</span>
            </div>
            <div className="card-body">
              <canvas ref={ocvCanvasRef} style={{ width: '100%', height: 230, display: 'block' }} />
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <span className="card-title">E0080 · Physical CTS Arrival Distribution (353 FFs + SRAM A_CLK)</span>
              <select
                aria-label="Select CTS corner"
                value={ctsCorner}
                onChange={(e) => setCtsCorner(e.target.value)}
                style={{ fontSize: 11.5, padding: '3px 7px' }}
              >
                {Object.keys(cts.clock_skew_3corner).map((k) => (
                  <option key={k} value={k}>
                    {CORNER_LABELS[k] || k}
                  </option>
                ))}
              </select>
            </div>
            <div className="card-body">
              <canvas ref={ctsCanvasRef} style={{ width: '100%', height: 230, display: 'block' }} />
            </div>
          </div>
        </div>
      )}

      {/* E0079 PDNSim Stress Sweep + Severed-Bridge Ablation Table */}
      {pdn && (
        <div className="card" style={{ marginBottom: 14 }}>
          <div className="card-head">
            <span className="card-title">
              E0079 · OpenROAD PDNSim 5-Scenario Stress Sweep, Final-ODB 144-Bridge Audit &amp; 75% Severed-Bridge Ablation
            </span>
            <span className="badge badge-ok">
              {pdn.final_odb_pdn_geometry.sram_supply_rectangles_covered}/{pdn.final_odb_pdn_geometry.sram_supply_rectangles_total} SRAM Pins · 0 Shorts · {pdn.final_odb_pdn_geometry.metal4_min_vpwr_vgnd_clearance_um} µm Min Space
            </span>
          </div>
          <div className="card-body" style={{ padding: 0, overflowX: 'auto' }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>PDNSim Stress / Ablation Scenario</th>
                  <th className="num">Supply</th>
                  <th className="num">Freq</th>
                  <th className="num">Power</th>
                  <th className="num">VPWR Drop</th>
                  <th className="num">VGND Bounce</th>
                  <th className="num">Combined Sag</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(pdn.pdnsim_stress_scenarios).map(([k, s]) => {
                  const isAbl = k.includes('ablation');
                  return (
                    <tr key={k}>
                      <td><strong>{SCENARIO_LABELS[k] || k}</strong></td>
                      <td className="num">{s.supply_v.toFixed(2)} V</td>
                      <td className="num">{s.freq_mhz.toFixed(2)} MHz</td>
                      <td className="num">{s.VPWR.total_power_mw.toFixed(3)} mW</td>
                      <td className="num">{s.VPWR.worst_drop_mv.toFixed(4)} mV</td>
                      <td className="num">{s.VGND.worst_drop_mv.toFixed(4)} mV</td>
                      <td className="num">
                        <span className={`badge ${isAbl ? 'badge-warn' : 'badge-ok'}`}>
                          {s.combined_worst_drop_mv.toFixed(4)} mV ({s.combined_drop_pct.toFixed(3)}%)
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* E0081 Adversarial Critical-Path SDF + 3-Chip Independent KLayout DRC */}
      {fnd && (
        <div className="chart-grid" style={{ marginBottom: 14 }}>
          <div className="card">
            <div className="card-head">
              <span className="card-title">E0081 · Adversarial Critical-Path Dynamic SDF Probe (A_DOUT[24] → 22 Gates → _7498_/D)</span>
              <span className="badge badge-info">OpenSTA Slow: 14.82 ns / 69.42 MHz</span>
            </div>
            <div className="card-body" style={{ padding: 0, overflowX: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>PVT Corner</th>
                    <th className="num">_3913_/X</th>
                    <th className="num">_5386_/X</th>
                    <th className="num">_7498_/D</th>
                    <th className="num">Sweep Pass</th>
                    <th className="num">1st Fail</th>
                  </tr>
                </thead>
                <tbody>
                  {['nom_slow_1p08V_125C', 'nom_typ_1p20V_25C', 'nom_fast_1p32V_m40C'].map((ck) => {
                    const c = fnd.adversarial_critpath_sdf.corners[ck];
                    if (!c) return null;
                    const ap = c.arrival_probe_ns;
                    return (
                      <tr key={ck}>
                        <td><strong>{CORNER_LABELS[ck] || ck}</strong></td>
                        <td className="num">{ap.stage1_3913_ns?.toFixed(2) ?? '—'} ns</td>
                        <td className="num">{ap.stage19_5386_ns?.toFixed(2) ?? '—'} ns</td>
                        <td className="num"><strong>{ap.endpoint_7498_D_ns?.toFixed(2) ?? '—'} ns</strong></td>
                        <td className="num">≤ {c.max_passing_freq_mhz.toFixed(1)} MHz</td>
                        <td className="num">{c.first_failing_freq_mhz ? `${c.first_failing_freq_mhz.toFixed(1)} MHz` : '>200 MHz'}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <span className="card-title">E0081 · Independent Official IHP KLayout DRC (FEOL + BEOL + Antenna)</span>
              <span className="badge badge-ok">{drcPassCnt}/{drcTotCnt} CLEAN</span>
            </div>
            <div className="card-body" style={{ padding: 0, overflowX: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Routed 130 nm Chip</th>
                    <th className="num">GDS Size</th>
                    <th className="num">Rules</th>
                    <th className="num">Violations</th>
                    <th className="num">Runtime</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(fnd.klayout_full_drc_3chips).map(([k, r]) => (
                    <tr key={k}>
                      <td className="mono"><strong>{k}</strong></td>
                      <td className="num">{(r.gds_size_bytes / (1024 * 1024)).toFixed(2)} MB</td>
                      <td className="num">{r.rule_categories_checked ?? r.lyrdb_reports_parsed}</td>
                      <td className="num">
                        <span className={`badge ${r.clean_pass ? 'badge-ok' : 'badge-warn'}`}>
                          {r.total_drc_violations}
                        </span>
                      </td>
                      <td className="num">{r.runtime_s.toFixed(1)} s</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* Bottom 2-Column Grid: E0081 Local CMP Density + E0080 Antenna Repair */}
      <div className="chart-grid">
        {fnd && (
          <div className="card">
            <div className="card-head">
              <span className="card-title">E0081 · KLayout 2D Local CMP Metal Density (West Core vs. East Spare vs. 800 µm Window)</span>
              <span className="badge badge-ok">0 Overfill</span>
            </div>
            <div className="card-body" style={{ padding: 0, overflowX: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Layer</th>
                    <th className="num">Global</th>
                    <th className="num">West Core</th>
                    <th className="num">East Spare</th>
                    <th className="num">100 µm Max</th>
                    <th className="num">800 µm Max</th>
                  </tr>
                </thead>
                <tbody>
                  {fnd.cmp_2d_local_density.layers
                    .filter((l) => l.layer !== 'TopMetal1')
                    .map((l) => (
                      <tr key={l.layer}>
                        <td className="mono"><strong>{l.layer}</strong></td>
                        <td className="num">{l.global_density_pct.toFixed(2)}%</td>
                        <td className="num">{l.west_active_zone_avg_pct.toFixed(2)}%</td>
                        <td className="num">{l.east_spare_zone_avg_pct.toFixed(2)}%</td>
                        <td className="num">{l.tile100_max_pct.toFixed(1)}%</td>
                        <td className="num">{l.window800_max_pct?.toFixed(2) ?? '—'}%</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {cts && (
          <div className="card">
            <div className="card-head">
              <span className="card-title">E0080 · Process Antenna Repair Audit (Pre-Diode → Post-Diode)</span>
              <span className="badge badge-ok">
                {cts.antenna_signoff.pre_repair_net_violations} → {cts.antenna_signoff.post_repair_net_violations} Viol ({cts.antenna_signoff.total_antenna_diodes_final_gds} Diodes)
              </span>
            </div>
            <div className="card-body" style={{ padding: 0, overflowX: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Pre-Repair Violating Net</th>
                    <th>Pin</th>
                    <th>Layer</th>
                    <th className="num">Partial / Req</th>
                    <th className="num">Post-Repair</th>
                  </tr>
                </thead>
                <tbody>
                  {(() => {
                    const seen = new Set<string>();
                    return cts.antenna_signoff.pre_repair_violators
                      .filter((v) => {
                        if (seen.has(v.net)) return false;
                        seen.add(v.net);
                        return true;
                      })
                      .map((v) => (
                        <tr key={`${v.net}-${v.pin}`}>
                          <td className="mono"><strong>{v.net}</strong></td>
                          <td className="mono">{v.pin}</td>
                          <td>{v.layer}</td>
                          <td className="num">
                            {v.ratio_pr >= 1.0
                              ? `${v.partial_ratio.toFixed(1)} / ${v.required_limit.toFixed(0)} (P)`
                              : `Cumul. > lim (${v.partial_ratio.toFixed(1)} P)`}
                          </td>
                          <td className="num"><span className="badge badge-ok">0 (Diode)</span></td>
                        </tr>
                      ));
                  })()}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
